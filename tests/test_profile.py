"""Exercise an in-place profile change in Home Assistant with simulated stove I/O."""

import importlib
import unittest
from tempfile import TemporaryDirectory
from types import MappingProxyType
from unittest.mock import patch

from homeassistant import bootstrap, config_entries, core, loader
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.template.states import StateTranslated

coordinator = importlib.import_module("custom_components.4heat.coordinator")

SNAPSHOT = [
    "SEL", "9", "J30001000000000000", "J30002000000000000", "J30006000000000023",
    "B20364000000000006", "B20575000000000005", "J30011000000000110",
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
            "SEC", "4", "J30009000000000000", "J30025000000000000",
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
            options={}, subentries_data=(), source="user", unique_id=None,
            discovery_keys=MappingProxyType({}),
        )
        await hass.config_entries.async_add(self.entry)
        await hass.async_block_till_done()
        self.assertEqual(self.entry.state, config_entries.ConfigEntryState.LOADED)

    async def set_profile(self, enabled, edit):
        options = self.hass.config_entries.options
        form = await options.async_init(self.entry.entry_id)
        await options.async_configure(
            form["flow_id"], user_input={"redpod_four_button": enabled, "edit_recipes": edit}
        )
        await self.hass.async_block_till_done()
        self.assertEqual(self.entry.state, config_entries.ConfigEntryState.LOADED)

    async def test_preserve_existing_entities_and_isolate_recipe_controls(self):
        states = self.hass.states
        initial = set(states.async_entity_ids())
        self.assertIn("number.pellets_temperatura_de_demanda", initial)
        combustion = "sensor.pellets_combustion_power"
        output = "sensor.pellets_heating_fan_output"
        setting = "sensor.pellets_room_fan_setting"
        self.assertEqual(states.get(combustion).state, "110")
        self.assertEqual(states.get(output).state, "0")
        self.assertFalse(states.async_entity_ids("select"))
        await self.set_profile(True, False)
        self.assertTrue(initial.issubset(states.async_entity_ids()))
        self.assertEqual(len(states.async_entity_ids("select")), 2)
        self.assertEqual(len(states.async_entity_ids("number")), 1)
        self.assertEqual(states.get("sensor.pellets_receta_de_pellets_pell").state, "-6")
        self.assertEqual(states.get("sensor.pellets_receta_de_aire_de_combustion_uent").state, "3")
        self.assertEqual(states.get("sensor.pellets_fase_de_combustion").state, "off")
        self.assertEqual(states.get(combustion).state, "off")
        self.assertEqual(states.get(combustion).attributes["num_val"], 110)
        translated = StateTranslated(self.hass)
        self.assertEqual(translated(combustion), "Apagada")
        self.assertEqual(translated(output), "Apagado")
        self.assertEqual(states.get("select.pellets_ajustar_ventilador_ambiente_air").state, "5")
        for entity in ("sensor.pellets_un_20369", "sensor.pellets_receta_de_pellets_pell"):
            with self.assertRaises(HomeAssistantError):
                await self.hass.services.async_call(
                    "4heat", "set_value", {"entity_id": entity, "value": "3"}, blocking=True
                )
        await self.set_profile(True, True)
        self.assertEqual(len(states.async_entity_ids("number")), 3)
        profile_ids = set(states.async_entity_ids()) - initial
        await self.set_profile(False, False)
        self.assertEqual(states.get(combustion).state, "110")
        self.assertEqual(states.get(output).state, "0")
        # HA retains registry entries as unavailable placeholders after unloading.
        self.assertEqual(
            {state.entity_id for state in states.async_all() if state.state != "unavailable"},
            initial,
        )
        for entity_id in profile_ids:
            restored = states.get(entity_id)
            if restored:
                self.assertTrue(restored.attributes.get("restored"))
                self.assertEqual(restored.state, "unavailable")
        await self.set_profile(True, True)
        self.assertEqual(set(states.async_entity_ids()), initial | profile_ids)
        self.assertEqual(states.get("number.pellets_ajustar_pellets_pell").state, "-6")
        module = self.hass.data["4heat"][self.entry.entry_id]["corrdinator"]
        module.async_set_updated_data({
            **module.data, "30001": [1, "J"], "30011": [120, "J"], "20575": [6, "B"],
        })
        self.assertEqual(translated(combustion), "Comprobación")
        self.assertEqual(states.get(setting).state, "Auto")
        self.assertEqual(states.get(setting).attributes["num_val"], 6)
        module.async_set_updated_data({
            **module.data, "30001": [5, "J"], "30011": [2, "J"], "30009": [132, "J"],
        })
        self.assertEqual(translated(combustion), "P2")
        self.assertEqual(translated(output), "Nivel estimado 2")
        self.assertEqual(states.get(output).attributes["num_val"], 132)
        self.write.assert_not_called()
        await self.hass.config_entries.async_unload(self.entry.entry_id)
