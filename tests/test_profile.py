"""Exercise an in-place profile change in Home Assistant with simulated stove I/O."""

import importlib
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType
from unittest.mock import patch

import yaml
from homeassistant import bootstrap, config_entries, core, loader
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.template.states import StateTranslated

coordinator = importlib.import_module("custom_components.4heat.coordinator")

SNAPSHOT = [
    "SEL", "19", "J30001000000000000", "J30002000000000000", "J30006000000000023",
    "B20364000000000006", "B20575000000000005", "J30011000000000110",
    "J30005000000000024", "J30026000000000000", "B20614000000000001",
    "B20118000000000000", "B20119000000001905", "B20570000000000001",
    "J30046000000000000", "J30139000000000000", "J30143000000000040",
    "B20369000000000005",  # The module can repeat a reading.
    "J30138000000000025", "B20369000000000005", "J30142000000000010",
]


def read_module(host, command, **kwargs):
    """Only permit polling during setup and options changes."""
    if command == b'["SEL","0"]':
        return SNAPSHOT
    if command == b'["SEC","1","I30009000000000000"]':
        return ["SEC", "1", "J30009000000000000"]
    if command == coordinator._REDPOD_QUERY:
        return [
            "SEC", "5", "J30008000000000000", "J30009000000000000", "J30025000000000000",
            "B20189000000065530", "B20185000000000003",
        ]
    raise AssertionError(f"Unexpected request {command!r}")


class ProfileReloadTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(coordinator, "exchange", read_module))
        self.write = self.enterContext(patch.object(coordinator, "write_value"))
        self.hass = hass = core.HomeAssistant(root)
        self.addAsyncCleanup(hass.async_stop, force=True)
        loader.async_setup(hass)
        hass.config.skip_pip = True
        hass.config.language = "es"
        hass.config_entries = config_entries.ConfigEntries(hass, {})
        self.assertTrue(await bootstrap.async_load_base_functionality(hass))
        self.entry = config_entries.ConfigEntry(
            version=1, minor_version=1, domain="4heat", title="Pellets",
            data={"host": "127.0.0.1", "monitored_conditions": SNAPSHOT[2:]},
            options={"edit_recipes": False}, subentries_data=(), source="user", unique_id=None,
            discovery_keys=MappingProxyType({}),
        )
        await hass.config_entries.async_add(self.entry)
        await hass.async_block_till_done()
        self.assertEqual(self.entry.state, config_entries.ConfigEntryState.LOADED)

    async def set_profile(self, enabled):
        options = self.hass.config_entries.options
        form = await options.async_init(self.entry.entry_id)
        await options.async_configure(
            form["flow_id"], user_input={"redpod_four_button": enabled}
        )
        await self.hass.async_block_till_done()
        self.assertEqual(self.entry.state, config_entries.ConfigEntryState.LOADED)

    def registered(self):
        return er.async_entries_for_config_entry(er.async_get(self.hass), self.entry.entry_id)

    def layout(self):
        def category(item):
            if item.entity_category:
                return item.entity_category.value
            return "sensors" if item.domain == "sensor" else "controls"

        return Counter(category(item) for item in self.registered() if not item.hidden)

    async def test_redpod_power_and_polling_follow_panel_state(self):
        """A start reads immediately. An explicit refresh always includes controls."""
        await self.set_profile(True)
        module = self.hass.data["4heat"][self.entry.entry_id]["corrdinator"]
        actions = []
        snapshot = SNAPSHOT.copy()

        def board(host, command, **kwargs):
            actions.append(command)
            if command == module._on_cmd:
                return ["SEC", "1", "A30253000000000001"]
            if command == coordinator.DATA_QUERY:
                return snapshot
            return read_module(host, command, **kwargs)

        with (
            patch.object(coordinator, "exchange", board),
            patch.object(coordinator, "monotonic", return_value=100) as clock,
        ):
            # A settings refresh right before On starts HA's debounce timer.
            await module.async_request_refresh()
            actions.clear()
            await self.hass.services.async_call(
                "switch", "turn_on", {"entity_id": "switch.pellets_encendido"}, blocking=True
            )
            self.assertEqual(actions, [module._on_cmd, coordinator.DATA_QUERY, coordinator._REDPOD_QUERY])
            self.assertEqual(module.update_interval.total_seconds(), 10)
            self.assertEqual(self.hass.states.get("sensor.pellets_estado").state, "off")

            clock.return_value = 110
            snapshot[2] = "J30001000000000005"
            snapshot[8] = "J30005000000000211"
            await module.async_refresh()
            self.assertEqual(module.update_interval.total_seconds(), 2)

            clock.return_value = 111
            snapshot[18] = "J30138000000000026"
            await module.async_request_refresh()
            self.assertEqual(actions[-2:], [coordinator.DATA_QUERY, coordinator._REDPOD_QUERY])
            self.assertEqual(
                float(self.hass.states.get("number.pellets_temperatura_de_demanda").state), 26
            )

            clock.return_value = 121
            snapshot[2] = "J30001000000000007"
            snapshot[8] = "J30005000000000210"
            await module.async_refresh()
            self.assertEqual(self.hass.states.get("switch.pellets_encendido").state, "off")
            self.assertEqual(module.update_interval.total_seconds(), 10)
            snapshot[2] = "J30001000000000000"
            clock.return_value = 131
            await module.async_refresh()
            self.assertEqual(module.update_interval.total_seconds(), 60)
        self.write.assert_not_called()
        await self.hass.config_entries.async_unload(self.entry.entry_id)

    async def test_native_history_graphs_and_timelines(self):
        """Check the card against the entity IDs and metadata generated by HA."""
        await self.set_profile(True)
        states = self.hass.states
        measurements = {
            "sensor.pellets_temperatura_ambiente": "°C",
            "sensor.pellets_temperatura_de_humos": "°C",
            "sensor.pellets_potencia_actual": None,
            "sensor.pellets_ventilador_ambiente_estimado": None,
            "sensor.pellets_referencia_del_extractor": None,
            "sensor.pellets_extractor_de_humos": None,
            "sensor.pellets_flujo_de_aire": None,
        }
        self.assertEqual(
            {s.entity_id for s in states.async_all("sensor") if "state_class" in s.attributes},
            set(measurements),
        )
        for entity_id, unit in measurements.items():
            state = states.get(entity_id)
            self.assertEqual(state.attributes["state_class"], "measurement")
            self.assertEqual(state.attributes.get("unit_of_measurement"), unit)
            self.assertNotIn("options", state.attributes)
            float(state.state)
        for entity_id in ("sensor.pellets_estado", "sensor.pellets_error"):
            self.assertEqual(states.get(entity_id).attributes["device_class"], "enum")

        path = Path(__file__).parents[1] / "examples" / "panel_diagnostico.yaml"
        card = yaml.safe_load(path.read_text(encoding="utf-8"))
        self.assertEqual(card["type"], "vertical-stack")
        self.assertEqual({chart["hours_to_show"] for chart in card["cards"]}, {6})
        included = set()
        for chart in card["cards"]:
            self.assertEqual(chart["type"], "history-graph")
            for item in chart["entities"]:
                entity_id = item["entity"].replace(".salon_pellets_", ".pellets_")
                self.assertIsNotNone(states.get(entity_id), entity_id)
                self.assertNotIn(entity_id, included)
                included.add(entity_id)
        expected = set(measurements) | {"sensor.pellets_estado", "sensor.pellets_error"}
        for domain in ("select", "number", "binary_sensor", "switch"):
            expected.update(states.async_entity_ids(domain))
        self.assertEqual(included, expected)
        extractor = next(c for c in card["cards"] if c["title"] == "Extractor de humos")
        self.assertEqual(
            [item["entity"] for item in extractor["entities"]],
            ["sensor.salon_pellets_referencia_del_extractor", "sensor.salon_pellets_extractor_de_humos"],
        )
        self.assertEqual(len({item["color"] for item in extractor["entities"]}), 2)
        self.write.assert_not_called()
        await self.hass.config_entries.async_unload(self.entry.entry_id)

    async def test_extractor_pair_handles_missing_and_zero_readings_independently(self):
        reference = "sensor.pellets_referencia_del_extractor"
        feedback = "sensor.pellets_extractor_de_humos"
        states = self.hass.states
        self.assertIsNone(states.get(reference))

        def partial(host, command, **kwargs):
            if command == coordinator._REDPOD_QUERY:
                return ["SEC", "1", "J30025000000001500"]
            return read_module(host, command, **kwargs)

        with patch.object(coordinator, "exchange", partial):
            await self.set_profile(True)
        self.assertEqual(states.get(reference).state, "unavailable")
        self.assertEqual(states.get(feedback).state, "1500")
        module = self.hass.data["4heat"][self.entry.entry_id]["corrdinator"]
        module.async_set_updated_data({"30008": [2200, "J"], "30025": [2560, "J"]})
        state = states.get(reference)
        self.assertEqual(state.state, "2200")
        self.assertEqual(state.attributes["reading_id"], "30008")
        self.assertEqual(state.attributes["num_val"], 2200)
        self.assertEqual(state.attributes["marker"], "J")
        self.assertEqual(state.attributes["data_source"], "direct")
        self.assertEqual(states.get(feedback).state, "2560")
        module.async_set_updated_data({"30008": [0, "J"]})
        self.assertEqual(states.get(reference).state, "0")
        self.assertEqual(states.get(feedback).state, "unavailable")
        module.async_set_updated_data({"30008": [2200, "B"], "30025": [0, "J"]})
        self.assertEqual(states.get(reference).state, "unknown")
        self.assertEqual(states.get(feedback).state, "0")
        self.write.assert_not_called()
        await self.hass.config_entries.async_unload(self.entry.entry_id)

    async def test_one_button_press_through_home_assistant(self):
        await self.set_profile(True)
        hass = self.hass
        module = hass.data["4heat"][self.entry.entry_id]["corrdinator"]
        (button,) = hass.states.async_entity_ids("button")
        self.assertEqual(button, "button.pellets_restablecer_error")
        self.assertEqual(hass.states.get(button).state, "unavailable")
        module.async_set_updated_data({**module.data, "30002": [44, "J"]})
        with (
            patch.object(module, "async_unblock") as reset,
            patch.object(module, "async_request_refresh") as refresh,
        ):
            await hass.services.async_call(
                "button", "press", {"entity_id": button}, blocking=True
            )
            reset.assert_awaited_once_with(expected_error=44)
            refresh.assert_awaited_once()
        self.assertEqual(hass.states.get("sensor.pellets_error").state, "er44")
        await hass.config_entries.async_unload(self.entry.entry_id)

    async def test_settings_during_alarms_never_send_a_reset(self):
        await self.set_profile(True)
        hass = self.hass
        module = hass.data["4heat"][self.entry.entry_id]["corrdinator"]
        module.async_set_updated_data({**module.data, "30001": [9, "J"], "30002": [1, "J"]})
        with (
            patch.object(module, "async_unblock") as reset,
            patch.object(module, "async_set_recipe") as recipe,
            patch.object(module, "async_set_value") as level,
            patch.object(module, "async_request_refresh"),
        ):
            await hass.services.async_call(
                "number", "set_value",
                {"entity_id": "number.pellets_receta_de_aire_uent", "value": 0},
                blocking=True,
            )
            await hass.services.async_call(
                "select", "select_option",
                {"entity_id": "select.pellets_ventilador_ambiente_air", "option": "auto"},
                blocking=True,
            )
            recipe.assert_awaited_once_with("20185", 0)
            level.assert_awaited_once_with("20575", 6)
            reset.assert_not_awaited()
        self.assertEqual(hass.states.get("sensor.pellets_error").state, "er01")
        await hass.config_entries.async_unload(self.entry.entry_id)

    async def test_four_button_layout_and_profile_reload(self):
        states = self.hass.states
        self.assertNotIn("edit_recipes", self.entry.options)
        initial = set(states.async_entity_ids())
        self.assertIn("switch.pellets_error", initial)
        self.assertIn("number.pellets_temperatura_de_demanda", initial)
        self.assertEqual(states.get("sensor.pellets_combustion_power").state, "110")
        self.assertFalse(states.async_entity_ids("select"))

        # Simulate the old four-button profile alongside its generic sensors.
        registry = er.async_get(self.hass)
        for domain, key in (("sensor", "combustion_phase"), ("sensor", "pellet_recipe"),
                            ("select", "room_fan"), ("number", "set_air_recipe")):
            registry.async_get_or_create(
                domain, "4heat", f"{self.entry.entry_id}_{key}",
                config_entry=self.entry, suggested_object_id=f"old_{key}",
            )
        await self.set_profile(True)
        self.assertEqual(self.layout(), {"controls": 4, "sensors": 8, "config": 3, "diagnostic": 5})
        self.assertEqual(len(self.registered()), 26)
        hidden = {item.entity_id for item in self.registered() if item.hidden}
        self.assertEqual(hidden, {
            f"sensor.pellets_un_{code}" for code in (20369, 20570, 30046, 30139, 30142, 30143)
        })
        self.assertTrue(all(states.get(e).attributes["data_source"] == "unknown" for e in hidden))
        self.assertEqual(len(states.async_entity_ids("switch")), 1)
        self.assertEqual(len(states.async_entity_ids("button")), 1)
        self.assertEqual(len(states.async_entity_ids("select")), 2)
        self.assertEqual(len(states.async_entity_ids("number")), 3)
        self.assertFalse(states.async_entity_ids("climate"))
        self.assertIsNone(states.get("switch.pellets_error"))
        self.assertIsNone(states.get("sensor.pellets_room_fan_setting"))
        self.assertIsNone(states.get("sensor.pellets_room_target_temperature"))
        self.assertIsNone(states.get("sensor.pellets_heating_fan_output"))
        self.assertIsNone(states.get("sensor.pellets_fase_de_combustion"))
        self.assertEqual(states.get("number.pellets_receta_de_pellets_pell").state, "-6")
        self.assertEqual(states.get("number.pellets_receta_de_aire_uent").state, "3")
        self.assertEqual(states.get("sensor.pellets_horas_hasta_mantenimiento").state, "1905")
        self.assertNotIn("unit_of_measurement", states.get("sensor.pellets_flujo_de_aire").attributes)
        combustion = "sensor.pellets_potencia_actual"
        output = "sensor.pellets_ventilador_ambiente_estimado"
        setting = "select.pellets_ventilador_ambiente_air"
        translated = StateTranslated(self.hass)
        self.assertEqual(states.get(combustion).state, "0")
        self.assertEqual(states.get(combustion).attributes["num_val"], 110)
        self.assertEqual(translated("sensor.pellets_estado"), "Apagada")
        self.assertEqual(translated("sensor.pellets_error"), "Ninguno")
        self.assertEqual(states.get(output).state, "0")
        self.assertEqual(states.get(setting).state, "5")
        module = self.hass.data["4heat"][self.entry.entry_id]["corrdinator"]
        module.async_set_updated_data({
            **module.data, "30001": [1, "J"], "30011": [120, "J"], "20575": [6, "B"],
        })
        self.assertEqual(translated("sensor.pellets_estado"), "Comprobación")
        self.assertEqual(states.get(combustion).state, "unknown")
        self.assertEqual(states.get(combustion).attributes["num_val"], 120)
        module.async_set_updated_data({
            **module.data, "30001": [5, "J"], "30011": [2, "J"], "30009": [132, "J"],
        })
        self.assertEqual(translated("sensor.pellets_estado"), "En funcionamiento")
        self.assertEqual(states.get(setting).state, "auto")
        self.assertEqual(states.get(setting).attributes["num_val"], 6)
        self.assertEqual(states.get(combustion).state, "2")
        self.assertEqual(states.get(output).state, "2")
        self.assertEqual(states.get(output).attributes["num_val"], 132)
        self.assertEqual(states.get("number.pellets_receta_de_pellets_pell").state, "-6")
        status = states.get("sensor.pellets_estado").attributes
        self.assertEqual(status["pellet_recipe"], -6)
        self.assertEqual(status["air_recipe"], 3)
        module.async_set_updated_data({**module.data, "30002": [1, "J"]})
        self.assertIn("Er01", translated("sensor.pellets_error"))
        self.assertEqual(states.get("binary_sensor.pellets_proteccion_termica_de_la_cuba_er01").state, "on")
        self.assertEqual(states.get(setting).state, "auto")
        self.assertEqual(states.get("sensor.pellets_estado").attributes["room_fan"], "auto")
        for entity in ("sensor.pellets_un_20369", "number.pellets_receta_de_pellets_pell"):
            with self.assertRaises(HomeAssistantError):
                await self.hass.services.async_call(
                    "4heat", "set_value", {"entity_id": entity, "value": "3"}, blocking=True
                )
        # 110 also occurs in Block. It must not be plotted as OFF or as 110.
        module.async_set_updated_data({
            **module.data, "30001": [9, "J"], "30011": [110, "J"],
            "30009": [110, "J"], "30026": [0, "B"],
        })
        self.assertEqual(translated("sensor.pellets_estado"), "Bloqueada")
        for entity in (combustion, output):
            self.assertEqual(states.get(entity).state, "unknown")
            self.assertEqual(states.get(entity).attributes["num_val"], 110)
        self.assertEqual(states.get("sensor.pellets_flujo_de_aire").state, "unknown")
        module.async_set_updated_data({"30001": [9, "J"], "30002": [1, "J"]})
        for entity in (combustion, output, "sensor.pellets_flujo_de_aire"):
            self.assertEqual(states.get(entity).state, "unavailable")
        self.assertIsNone(states.get("sensor.pellets_estado").attributes["room_fan"])
        self.assertIsNone(states.get("sensor.pellets_estado").attributes["pellet_recipe"])

        self.assertEqual(states.get(setting).state, "unavailable")
        self.assertEqual(states.get("number.pellets_receta_de_pellets_pell").state, "unavailable")
        await self.hass.config_entries.async_reload(self.entry.entry_id)
        await self.hass.async_block_till_done()
        self.assertEqual(self.layout(), {"controls": 4, "sensors": 8, "config": 3, "diagnostic": 5})
        self.assertEqual(len(self.registered()), 26)
        await self.set_profile(False)
        self.assertEqual(set(states.async_entity_ids()), initial)
        self.assertEqual(states.get("sensor.pellets_heating_fan_output").state, "0")
        self.assertEqual(states.get("sensor.pellets_combustion_power").state, "110")
        self.write.assert_not_called()
        await self.hass.config_entries.async_unload(self.entry.entry_id)
