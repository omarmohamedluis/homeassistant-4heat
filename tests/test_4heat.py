"""Exercise thermostat controls against HA entities and a local TCP module."""

import asyncio
import importlib
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.components.number import NumberEntity
from homeassistant.components.sensor import SensorEntity
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import UpdateFailed

integration = importlib.import_module("custom_components.4heat")
const = importlib.import_module("custom_components.4heat.const")
coordinator_module = importlib.import_module("custom_components.4heat.coordinator")
diagnostics = importlib.import_module("custom_components.4heat.diagnostics")
number = importlib.import_module("custom_components.4heat.number")
protocol = importlib.import_module("custom_components.4heat.protocol")
sensor = importlib.import_module("custom_components.4heat.sensor")
switch = importlib.import_module("custom_components.4heat.switch")
button = importlib.import_module("custom_components.4heat.button")
binary_sensor = importlib.import_module("custom_components.4heat.binary_sensor")
config_flow = importlib.import_module("custom_components.4heat.config_flow")
select = importlib.import_module("custom_components.4heat.select")
redpod = importlib.import_module("custom_components.4heat.redpod")


def entity_coordinator(data):
    """Only the coordinator boundary is mocked; entity classes come from HA."""
    return SimpleNamespace(
        data=data,
        last_update_success=True,
        serial_number="1",
        model="Basic",
        stove_id="entry-1",
        redpod=False,
        supports_reset=True,
        async_unblock=AsyncMock(),
        async_set_recipe=AsyncMock(),
        async_set_value=AsyncMock(),
        async_request_refresh=AsyncMock(),
    )


class ThermostatTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.coordinator = entity_coordinator(
            {"30138": [28, "J"], "20493": [27, "B"]}
        )
        self.entity = number.FourHeatRoomTargetTemperature(self.coordinator, "Pellets")

    def test_readback_and_temperature_metadata(self):
        self.assertIsInstance(self.entity, NumberEntity)
        self.assertEqual(self.entity.native_value, 28)
        self.assertEqual(self.entity.native_min_value, 5)
        self.assertEqual(self.entity.native_max_value, 40)
        self.assertEqual(self.entity.native_step, 1)
        self.assertEqual(self.entity.native_unit_of_measurement, "°C")
        self.assertEqual(self.entity.device_info["identifiers"], {("4heat", "1")})

    def test_write_register_readback_fallback(self):
        self.coordinator.data.pop("30138")
        self.assertEqual(self.entity.native_value, 27)
        self.coordinator.data["30138"] = [None, "J"]
        self.assertEqual(self.entity.native_value, 27)

    def test_unknown_registers_do_not_define_temperature_limits(self):
        self.coordinator.data.update({"30142": [10, "J"], "30143": [99, "J"]})
        self.assertEqual(self.entity.native_min_value, 5)
        self.assertEqual(self.entity.native_max_value, 40)

    async def test_setpoint_uses_write_register_then_refreshes(self):
        calls = []
        self.coordinator.async_set_value.side_effect = lambda *args: calls.append(args)
        self.coordinator.async_request_refresh.side_effect = lambda: calls.append("refresh")
        await self.entity.async_set_native_value(22.0)
        self.assertEqual(calls, [("20493", 22), "refresh"])
        self.assertEqual(self.entity.native_value, 28)  # Wait for actual readback.

    async def test_temperature_boundaries_are_accepted(self):
        for value in (5, 40):
            await self.entity.async_set_native_value(value)
        self.assertEqual(self.coordinator.async_set_value.await_count, 2)

    async def test_invalid_temperatures_never_write(self):
        for value in (4, 41, 22.5, float("nan"), float("inf"), True, "22", None):
            with self.subTest(value=value), self.assertRaises(HomeAssistantError):
                await self.entity.async_set_native_value(value)
        self.coordinator.async_set_value.assert_not_awaited()

    async def test_unavailable_thermostat_never_writes(self):
        self.coordinator.last_update_success = False
        self.assertFalse(self.entity.available)
        with self.assertRaises(HomeAssistantError):
            await self.entity.async_set_native_value(22)
        self.coordinator.last_update_success = True
        self.coordinator.data.clear()
        self.assertFalse(self.entity.available)
        with self.assertRaises(HomeAssistantError):
            await self.entity.async_set_native_value(22)
        self.coordinator.async_set_value.assert_not_awaited()

    async def test_rejected_write_does_not_report_a_changed_temperature(self):
        self.coordinator.async_set_value.side_effect = HomeAssistantError("Rejected")
        with self.assertRaises(HomeAssistantError):
            await self.entity.async_set_native_value(22)
        self.coordinator.async_request_refresh.assert_not_awaited()
        self.assertEqual(self.entity.native_value, 28)

    async def test_discovery_requires_a_reported_setpoint(self):
        entry = SimpleNamespace(entry_id="entry-1", title="Pellets")
        hass = SimpleNamespace(data={"4heat": {"entry-1": {"corrdinator": self.coordinator}}})
        for data, expected in (({"30138": [28, "J"]}, 1),
                               ({"20493": [28, "B"]}, 1),
                               ({"30006": [21, "J"]}, 0)):
            with self.subTest(data=data):
                self.coordinator.data = data
                add_entities = Mock()
                await number.async_setup_entry(hass, entry, add_entities)
                self.assertEqual(add_entities.call_count, expected)

    def test_unique_id_does_not_change_with_device_name(self):
        renamed = number.FourHeatRoomTargetTemperature(self.coordinator, "New name")
        self.assertEqual(renamed.unique_id, self.entity.unique_id)


class SensorTests(unittest.TestCase):
    def test_redpod_automatic_power_keeps_its_raw_code(self):
        coordinator = entity_coordinator({"20364": [6, "B"]})
        entity = sensor.FourHeatDevice(coordinator, "20364", "Pellets")
        self.assertEqual(entity.native_value, "Auto")
        self.assertEqual(entity.extra_state_attributes["num_val"], 6)
        for power in range(1, 6):
            coordinator.data["20364"][0] = power
            self.assertEqual(entity.native_value, f"P{power}")

    def test_identified_sensors_keep_ids_and_expose_raw_values(self):
        values = {"30138": [28, "J"], "20575": [6, "B"], "20118": [0, "J"],
                  "20119": [2034, "J"], "20614": [1, "B"]}
        coordinator = entity_coordinator(values)
        for reading_id, (value, marker) in values.items():
            with self.subTest(reading_id=reading_id):
                entity = sensor.FourHeatDevice(coordinator, reading_id, "Pellets")
                self.assertIsInstance(entity, SensorEntity)
                self.assertEqual(entity.unique_id, f"Pellets_{reading_id}")
                self.assertEqual(entity.native_value, value)
                self.assertNotIn("UN ", entity.name)
                self.assertEqual(entity.extra_state_attributes,
                                 {"reading_id": reading_id, "marker": marker,
                                  "num_val": value, "stove_id": "entry-1"})
        service = sensor.FourHeatDevice(coordinator, "20119", "Pellets")
        self.assertEqual(service.native_unit_of_measurement, "h")

    def test_unknown_sensor_retains_raw_value_without_invented_units(self):
        coordinator = entity_coordinator({"30142": [10, "J"]})
        with self.assertNoLogs(sensor._LOGGER, level="ERROR"):
            entity = sensor.FourHeatDevice(coordinator, "30142", "Pellets")
        self.assertEqual(entity.name, "Pellets UN 30142")
        self.assertEqual(entity.native_value, 10)
        self.assertIsNone(entity.native_unit_of_measurement)
        self.assertNotIn("30142", const.SENSOR_TYPES)

    def test_temperature_icons_distinguish_measurement_readback_and_editor(self):
        coordinator = entity_coordinator({})
        measured = sensor.FourHeatDevice(coordinator, "30006", "Pellets")
        target = sensor.FourHeatDevice(coordinator, "30138", "Pellets")
        control = number.FourHeatRoomTargetTemperature(coordinator, "Pellets")
        self.assertEqual(measured.icon, "mdi:thermometer")
        self.assertEqual(target.icon, "mdi:thermostat")
        self.assertEqual(control.icon, "mdi:thermostat-cog")
        self.assertEqual(control.unique_id, "entry-1_room_target_temperature")


class PanelTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.coordinator = entity_coordinator({
            "30001": [0, "J"], "30002": [0, "J"], "30011": [110, "J"],
            "20575": [6, "B"], "20364": [5, "B"], "30009": [0, "J"],
            "20189": [65530, "B"], "20185": [3, "B"], "30025": [0, "J"],
        })
        self.data = self.coordinator.data
        self.entry = SimpleNamespace(
            entry_id="entry-1", title="Pellets", options={},
            data={"monitored_conditions": ["J30011000000000110", "B20575000000000006"]},
        )
        self.hass = SimpleNamespace(
            data={"4heat": {"entry-1": {const.DATA_COORDINATOR: self.coordinator}}},
        )

    async def entities(self, module):
        added = []
        await module.async_setup_entry(self.hass, self.entry, added.extend)
        return {entity.translation_key: entity for entity in added if entity.translation_key}

    async def test_options_only_offer_the_stove_profile(self):
        flow = config_flow.FourHeatConfigFlow.async_get_options_flow(self.entry)
        flow.handler = self.entry.entry_id
        flow.hass = SimpleNamespace(
            config_entries=SimpleNamespace(async_get_known_entry=Mock(return_value=self.entry))
        )
        form = await flow.async_step_init()
        defaults = form["data_schema"]({})
        self.assertEqual(defaults, {"redpod_four_button": False})
        enabled = {"redpod_four_button": True}
        result = await flow.async_step_init(enabled)
        self.assertEqual(result["data"], enabled)

    async def test_panel_is_opt_in_and_has_translations(self):
        modules = (select, number, binary_sensor, sensor, button)
        for module in modules:
            self.assertFalse(await self.entities(module))
        self.coordinator.redpod = True
        modules = (*modules, switch)
        base = Path(const.__file__).parent
        for lang in ("strings.json", "translations/en.json", "translations/es.json"):
            translations = json.loads((base / lang).read_text(encoding="utf-8"))["entity"]
            for module in modules:
                entities = await self.entities(module)
                self.assertTrue(entities)
                for key, entity in entities.items():
                    translation = translations[module.__name__.split(".")[-1]][key]
                    self.assertTrue(translation["name"])
                    if "state" in translation:
                        self.assertEqual(set(entity.options), set(translation["state"]))

    async def test_power_plots_only_known_levels_and_keeps_raw_codes(self):
        self.coordinator.redpod = True
        power = (await self.entities(sensor))["combustion_power"]
        for mode, value, expected in (
            (0, 110, 0), (9, 110, None), (11, 110, None),
            (7, 7, None), (1, 120, None), (2, -1, None), (3, 0, None),
            (6, 9, None), (5, 110, None), (5, 0, None), (13, 6, None),
            (99, 2, None), (30, 2, None),
            *((mode, level, level) for mode in (5, 13) for level in range(1, 6)),
        ):
            with self.subTest(mode=mode, raw=value):
                self.data["30001"][0] = mode
                self.data["30011"][0] = value
                self.assertEqual(power.native_value, expected)
                self.assertEqual(power.extra_state_attributes["num_val"], value)
                self.assertEqual(power.extra_state_attributes["data_source"], "calculated")
                self.assertEqual(power.extra_state_attributes["mode_code"], mode)
        self.data["30001"] = [5, "B"]
        self.assertIsNone(power.native_value)
        self.data.pop("30001")
        self.assertIsNone(power.native_value)
        self.data.pop("30011")
        self.assertFalse(power.available)

    def test_generic_sensors_keep_the_board_values(self):
        for key in ("20575", "30011", "30009"):
            entity = sensor.FourHeatDevice(self.coordinator, key, "Pellets")
            self.assertEqual(entity.native_value, self.data[key][0])
            self.assertIsNone(entity.device_class)
            self.assertIsNone(entity.state_class)

    async def test_setting_readbacks_are_on_the_selectors(self):
        self.coordinator.redpod = True
        setting = (await self.entities(select))["room_fan"]
        for value in (1, 2, 3, 4, 5, 6, 5):
            self.data["20575"][0] = value
            self.assertEqual(setting.current_option, "auto" if value == 6 else str(value))
            self.assertEqual(setting.extra_state_attributes["num_val"], value)
            self.assertEqual(setting.extra_state_attributes["marker"], "B")
            self.assertEqual(setting.extra_state_attributes["data_source"], "decoded")

    async def test_fan_estimate_does_not_invent_new_plateaus(self):
        self.coordinator.redpod = True
        fan = (await self.entities(sensor))["room_fan_level"]
        for level, output in enumerate((0, 112, 132, 153, 171, 190)):
            self.data["30009"][0] = output
            self.assertEqual(fan.native_value, level)
            self.assertEqual(fan.extra_state_attributes["num_val"], output)
            self.assertEqual(fan.extra_state_attributes["data_source"], "estimated")
        self.data["30009"][0] = 110
        self.assertIsNone(fan.native_value)
        self.assertTrue(fan.available)
        self.assertEqual(fan.extra_state_attributes["num_val"], 110)
        self.data.pop("30009")
        self.assertFalse(fan.available)

    async def test_hopper_alarm_uses_error_not_combustion_power(self):
        self.coordinator.redpod = True
        alarm = (await self.entities(binary_sensor))["hopper_alarm"]
        self.assertFalse(alarm.is_on)
        self.data["30002"][0] = 1
        self.assertTrue(alarm.is_on)
        error = (await self.entities(sensor))["error"]
        self.assertEqual(error.native_value, "er01")
        self.assertEqual(error.extra_state_attributes["display_code"], "Er01")
        self.data.pop("30002")
        self.assertFalse(alarm.available)

    async def test_select_manual_auto_and_unavailable(self):
        self.coordinator.redpod = True
        levels = await self.entities(select)
        air, power = levels["room_fan"], levels["combustion_setting"]
        self.assertEqual(air.current_option, "auto")
        self.assertEqual(power.current_option, "5")
        await air.async_select_option("2")
        self.coordinator.async_set_value.assert_awaited_once_with("20575", 2)
        await power.async_select_option("auto")
        self.coordinator.async_set_value.assert_awaited_with("20364", 6)
        self.assertEqual(self.coordinator.async_request_refresh.await_count, 2)
        with self.assertRaises(HomeAssistantError):
            await air.async_select_option("7")
        for reading in ([6, "J"], [7, "B"], [0, "B"]):
            self.data["20575"] = reading
            with self.assertRaises(HomeAssistantError):
                await air.async_select_option("1")
        self.assertEqual(self.coordinator.async_set_value.await_count, 2)

    async def test_controls_use_the_register_in_every_phase_and_during_alarms(self):
        self.coordinator.redpod = True
        sensors = await self.entities(sensor)
        self.assertNotIn("pellet_recipe", sensors)
        self.assertNotIn("air_recipe", sensors)
        recipes = await self.entities(number)
        levels = await self.entities(select)
        pell = recipes["set_pellet_recipe"]
        air = recipes["set_air_recipe"]
        self.assertEqual(pell.native_value, -6)
        self.assertEqual(air.native_value, 3)
        self.assertEqual(pell.extra_state_attributes["num_val"], 65530)
        for mode in [*redpod.OPERATING_STATES, 99]:
            for error in (0, 1, 44):
                with self.subTest(mode=mode, error=error):
                    self.data["30001"] = [mode, "J"]
                    self.data["30002"] = [error, "J"]
                    for control in (*recipes.values(), *levels.values()):
                        self.assertTrue(control.available)
        self.data.pop("30001")
        self.data.pop("30002")
        await pell.async_set_native_value(-4)
        self.coordinator.async_set_recipe.assert_awaited_once_with("20189", -4)
        await levels["room_fan"].async_select_option("auto")
        self.coordinator.async_set_value.assert_awaited_once_with("20575", 6)
        self.coordinator.async_unblock.assert_not_awaited()
        self.assertEqual(self.coordinator.async_request_refresh.await_count, 2)

    async def test_missing_or_unrecognized_recipe_stays_unavailable(self):
        self.coordinator.redpod = True
        control = (await self.entities(number))["set_pellet_recipe"]
        self.data["20189"] = [0, "B"]
        self.assertTrue(control.available)
        for reading in ([65530, "J"], [35, "B"], None):
            self.data["20189"] = reading
            self.assertFalse(control.available)
            with self.assertRaises(HomeAssistantError):
                await control.async_set_native_value(0)
        self.coordinator.async_set_recipe.assert_not_awaited()

    async def test_single_press_requests_only_the_displayed_alarm(self):
        self.coordinator.redpod = True
        reset = (await self.entities(button))["reset_error"]
        self.assertFalse(reset.available)
        with self.assertRaises(HomeAssistantError):
            await reset.async_press()
        self.coordinator.async_unblock.assert_not_awaited()
        self.data["30002"] = [44, "J"]
        await reset.async_press()
        self.coordinator.async_unblock.assert_awaited_once_with(expected_error=44)
        self.coordinator.async_request_refresh.assert_awaited_once()
        self.coordinator.supports_reset = False
        self.assertFalse(await self.entities(button))

    def test_steps_are_signed_16_bit_and_only_within_the_menu_range(self):
        for value in range(-7, 8):
            self.assertEqual(redpod.decode_recipe(redpod.encode_recipe(value)), value)
        for raw in (-7, 8, 29, 35, 65528, 65536, None):
            self.assertIsNone(redpod.decode_recipe(raw))
        for step in (True, -8, 8, 1.5, 65530, "5", float("nan")):
            with self.assertRaises(ValueError):
                redpod.encode_recipe(step)


class ErrorSwitchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.coordinator = entity_coordinator({"30002": [44, "J"]})
        self.coordinator.async_unblock = AsyncMock()
        self.entity = switch.FourHeatSwitch(self.coordinator, "30002", "Pellets")
        self.entity.async_write_ha_state = Mock()

    async def test_reset_waits_for_the_stove_to_clear_the_fault(self):
        self.assertTrue(self.entity.is_on)
        await self.entity.async_turn_off()
        self.coordinator.async_unblock.assert_awaited_once()
        self.coordinator.async_request_refresh.assert_awaited_once()
        self.assertTrue(self.entity.is_on)  # Door is still open.
        self.coordinator.data["30002"][0] = 0
        self.assertFalse(self.entity.is_on)

    async def test_turning_on_does_not_send_a_reset_or_create_a_fault(self):
        self.coordinator.data["30002"][0] = 0
        await self.entity.async_turn_on()
        self.coordinator.async_unblock.assert_not_awaited()
        self.assertFalse(self.entity.is_on)

    async def test_failed_reset_does_not_clear_the_visible_error(self):
        self.coordinator.async_unblock.side_effect = HomeAssistantError("Offline")
        with self.assertRaises(HomeAssistantError):
            await self.entity.async_turn_off()
        self.assertTrue(self.entity.is_on)


class PollingTests(unittest.TestCase):
    def test_only_a_confirmed_stop_is_idle(self):
        policy = redpod.RedPodPolling()
        for mode in redpod.OPERATING_STATES:
            with self.subTest(mode=mode):
                data = {"30001": [mode, "J"], "30005": [210, "J"]}
                self.assertEqual(policy.interval(data, 100), 60 if mode == 0 else 10)
        self.assertEqual(policy.interval({}, 100), 10)
        self.assertEqual(policy.interval({"30001": [0, "B"]}, 100), 10)
        blocked = {"30001": [9, "J"], "30002": [1, "J"], "30009": [0, "J"]}
        self.assertEqual(policy.interval({**blocked, "30025": [2200, "J"]}, 100), 10)
        self.assertEqual(policy.interval({**blocked, "30025": [0, "J"]}, 100), 60)

    def test_threshold_uses_exhaust_even_while_cooling(self):
        policy = redpod.RedPodPolling()
        for mode in (5, 6, 7, 8, 9):
            data = {"30001": [mode, "J"], "30006": [220, "J"], "30002": [1, "J"]}
            for temp, seconds in ((210, 10), (211, 2), (242, 2), (210, 10), (209, 10)):
                self.assertEqual(policy.interval({**data, "30005": [temp, "J"]}, 0), seconds)
            self.assertEqual(policy.interval({**data, "30005": [250, "B"]}, 0), 10)
            self.assertEqual(policy.interval(data, 0), 10)

    def test_scheduling_accounts_for_io_time_and_never_queues_catch_up(self):
        policy = redpod.RedPodPolling()
        running = {"30001": [5, "J"], "30005": [205, "J"]}
        hot = {**running, "30005": [211, "J"]}
        self.assertAlmostEqual(policy.schedule(running, 0, 2.2, fast=False), 7.8)
        self.assertEqual(policy.schedule(hot, 10, 12.2, fast=False), 0.25)
        self.assertEqual(policy.full_due, 20)
        self.assertAlmostEqual(policy.schedule(hot, 12.45, 14.05, fast=True), 0.4)
        self.assertEqual(policy.schedule(hot, 14.45, 17.45, fast=True), 0.25)
        self.assertEqual(policy.full_due, 20)
        self.assertAlmostEqual(policy.schedule(running, 17.7, 19.3, fast=True), 0.7)
        self.assertEqual(policy.full_due, 0)


class ModuleCommunicationTests(unittest.IsolatedAsyncioTestCase):
    """Use actual TCP connections to a fake module, never a physical stove."""

    async def asyncSetUp(self):
        self.commands = []
        self.reply = [b'["SEC","1","A20493000000000022"]']
        self.replies_by_query = {}

        async def handle(reader, writer):
            try:
                command = await reader.readuntil(b"]")
                self.commands.append(command)
                chunks = self.replies_by_query.get(command, self.reply)
                if callable(chunks):
                    chunks = chunks()
                for chunk in chunks:
                    writer.write(chunk)
                    await writer.drain()
                    await asyncio.sleep(0)
            finally:
                writer.close()
                await writer.wait_closed()

        self.server = await asyncio.start_server(handle, "127.0.0.1", 0)
        port = self.server.sockets[0].getsockname()[1]
        self.port_patch = patch.object(protocol, "TCP_PORT", port)
        self.port_patch.start()
        self.addCleanup(self.port_patch.stop)

        self.coordinator = coordinator_module.FourHeatDataUpdateCoordinator(
            SimpleNamespace(async_add_executor_job=asyncio.to_thread),
            SimpleNamespace(
                data={"host": "127.0.0.1"}, options={}, entry_id="one", async_on_unload=Mock()
            ),
        )
        self.coordinator.data = {"30138": [28, "J"]}

    async def asyncTearDown(self):
        self.server.close()
        await self.server.wait_closed()

    async def test_real_write_frame_and_fragmented_acknowledgement(self):
        self.reply = [b'["SEC","1",', b'"A20493', b'000000000022"]\r\n']
        await self.coordinator.async_set_value("20493", 22.0)
        self.assertEqual(self.commands, [b'["SEC","1","B20493000000000022"]'])

    async def test_startup_waits_for_panel_and_expires_if_it_stays_off(self):
        module = self.coordinator
        module.redpod = True
        self.reply = [b'["SEC","1","I30253000000000001"]']
        with patch.object(coordinator_module, "monotonic", return_value=100):
            await module.async_turn_on()
        self.assertEqual(module.update_interval.total_seconds(), 10)
        off = {"30001": [0, "J"]}
        self.assertEqual(module._polling.interval(off, 103), 10)
        self.assertEqual(module._polling.interval(off, 160), 60)
        await module.async_turn_on()
        self.assertEqual(module._polling.interval({"30001": [1, "J"]}, 102), 10)
        self.assertEqual(module._polling.interval(off, 103), 60)
        await module.async_turn_on()
        await module.async_turn_off()
        self.assertEqual(module._polling.interval({"30001": [7, "J"]}, 104), 10)
        self.assertEqual(module._polling.interval(off, 105), 60)
        self.assertEqual(self.commands, [const.ON_CMD] * 3 + [const.OFF_CMD])

    async def test_rejected_start_does_not_change_idle_polling(self):
        self.coordinator.redpod = True
        self.reply = [b'["ERR","0"]']
        with self.assertRaises(HomeAssistantError):
            await self.coordinator.async_turn_on()
        self.assertEqual(self.coordinator.update_interval.total_seconds(), 60)
        self.assertEqual(self.coordinator._polling.starting_until, 0)

    async def test_fast_reads_preserve_other_sensors_and_refresh_full_snapshot(self):
        module = self.coordinator
        module.redpod = True
        fast = protocol.read_query("I30008", "I30009", "I30025", "I30005", "I30001", "I30002")
        self.replies_by_query = {
            const.DATA_QUERY: [
                b'["SEL","6","J30001000000000005","J30002000000000000","J30005000000000211",'
                b'"B20575000000000006","B20364000000000006","J30138000000000025"]'
            ],
            coordinator_module._REDPOD_QUERY: [
                b'["SEC","5","J30008000000001700","J30009000000000132","J30025000000001690",'
                b'"B20189000000065530","B20185000000000003"]'
            ],
            fast: [
                b'["SEC","6","J30008000000002200","J30009000000000190","J30025000000000000",'
                b'"J30005000000000242","J30001000000000007","J30002000000000001"]'
            ],
        }
        with patch.object(coordinator_module, "monotonic") as clock:
            clock.return_value = 100
            module.data = await module._async_update_data()
            self.assertEqual(module.update_interval.total_seconds(), 2)
            clock.return_value = 102
            quick = await module._async_update_data()
            self.assertEqual(module.data["30025"], [1690, "J"])
            self.assertEqual(quick["30025"], [0, "J"])
            self.assertEqual(quick["30001"], [7, "J"])
            self.assertEqual(quick["30002"], [1, "J"])
            self.assertEqual(quick["30005"], [242, "J"])
            self.assertEqual(quick["30138"], [25, "J"])
            self.assertEqual(quick["20189"], [65530, "B"])
            module.data = quick
            clock.return_value = 110
            await module._async_update_data()
        full = [const.DATA_QUERY, coordinator_module._REDPOD_QUERY]
        self.assertEqual(self.commands, [*full, fast, *full])

    async def test_failed_fast_read_falls_back_to_full_without_replaying_data(self):
        module = self.coordinator
        module.redpod = True
        module.data = {"30025": [1900, "J"]}
        snapshot = {"30001": [7, "J"], "30005": [230, "J"]}
        with (
            patch.object(module, "_async_full_update", return_value=snapshot) as full,
            patch.object(coordinator_module, "monotonic", return_value=100),
        ):
            for frame in (
                b'["ERR","0"]',
                b'["SEC","1","J30025000000001500"]',
                b'["SEC","6","B30008000000002200","J30009000000000190","J30025000000002400",'
                b'"J30005000000000230","J30001000000000007","J30002000000000001"]',
            ):
                module._polling.full_due = 110
                self.reply = [frame]
                self.assertEqual(await module._async_update_data(), snapshot)
                self.assertEqual(module.update_interval.total_seconds(), 10)
                self.assertEqual(module._polling.full_due, 0)
                self.assertEqual(module._polling.interval(snapshot, 160), 2)
            self.assertEqual(full.await_count, 3)

    async def test_redpod_poll_batches_reads_and_drops_stale_data(self):
        self.coordinator.redpod = True
        query = protocol.read_query("I30008", "I30009", "I30025", "A20189", "A20185")
        self.replies_by_query = {
            const.DATA_QUERY: [
                b'["SEL","6","J30001000000000000","J30002000000000000","J30025000000001600",',
                b'"B20575000000000006","B20364000000000006","J30138000000000025"]'
            ],
            query: [b'["SEC","5","J30008000000001918","J30009000000000132","J30025000000001910",',
                    b'"B20189000000065530","B20185000000000003"]'],
        }
        self.coordinator.data = await self.coordinator._async_update_data()
        self.assertEqual(self.commands, [const.DATA_QUERY, query])
        self.assertEqual(self.coordinator.data["20189"], [65530, "B"])
        self.assertEqual(self.coordinator.data["20185"], [3, "B"])
        self.assertEqual(self.coordinator.data["30008"], [1918, "J"])
        self.assertEqual(self.coordinator.data["30009"], [132, "J"])
        self.assertEqual(self.coordinator.data["30025"], [1910, "J"])
        self.replies_by_query[query] = [b'["SEC","2","J20189000000000002","J30001000000000005"]']
        self.replies_by_query[const.DATA_QUERY] = [b'["SEL","1","J30001000000000000"]']
        self.reply = [b'["ERR","0"]']
        self.assertEqual(await self.coordinator._async_update_data(), {"30001": [0, "J"]})

    async def test_unsupported_reference_preserves_other_fan_and_recipe_readings(self):
        self.coordinator.redpod = True
        self.coordinator.data = {"30008": [2200, "J"]}
        query = coordinator_module._REDPOD_QUERY
        legacy = protocol.read_query("I30009", "I30025", "A20189", "A20185")
        self.replies_by_query = {
            const.DATA_QUERY: [
                b'["SEL","3","B20575000000000005","B20364000000000006","J30138000000000025"]'
            ],
            query: [b'["ERR","0"]'],
            legacy: [
                # Ignore an unsolicited reference in the fallback response.
                b'["SEC","5","J30008000000002200","J30009000000000190","J30025000000001500",'
                b'"B20189000000065529","B20185000000000002"]'
            ],
        }
        data = await self.coordinator._async_update_data()
        self.assertEqual(self.commands, [const.DATA_QUERY, query, legacy])
        self.assertNotIn("30008", data)
        self.assertEqual(data["30025"], [1500, "J"])
        self.assertEqual(data["30009"], [190, "J"])
        self.assertEqual(data["20189"], [65529, "B"])
        self.assertEqual(data["20185"], [2, "B"])

        # A partial response still contains usable readings. Never replay a
        # previous reference or treat a writable marker as a fan measurement.
        self.commands.clear()
        self.replies_by_query[query] = [b'["SEC","2","B30008000000002200","J30025000000002560"]']
        data = await self.coordinator._async_update_data()
        self.assertEqual(self.commands, [const.DATA_QUERY, query])
        self.assertNotIn("30008", data)
        self.assertEqual(data["30025"], [2560, "J"])

    async def test_short_error_reply_uses_fresh_controls_and_preserves_alarm(self):
        self.coordinator.redpod = True
        self.coordinator.data = {"20575": [6, "B"], "30138": [28, "J"]}
        missing = protocol.read_query("A20364", "A20575", "I30138")
        self.replies_by_query = {
            const.DATA_QUERY: [b'["ERR","0"]'],
            const.ERROR_QUERY: [b'["SEC","2","J30001000000000009","J30002000000000001"]'],
            coordinator_module._REDPOD_QUERY: [
                b'["SEC","4","J30008000000002200","J30025000000001500",'
                b'"B20189000000065530","B20185000000000004"]'
            ],
            missing: [
                b'["SEC","4","B20364000000000006","B20575000000000005",',
                b'"J30138000000000024","J30002000000000000"]'
            ],
        }
        data = await self.coordinator._async_update_data()
        self.assertEqual(self.commands, [
            const.DATA_QUERY, const.ERROR_QUERY, coordinator_module._REDPOD_QUERY, missing,
        ])
        self.assertEqual(data["30002"], [1, "J"])
        self.assertEqual(data["30008"], [2200, "J"])
        self.assertEqual(data["30025"], [1500, "J"])
        self.assertEqual(data["20575"], [5, "B"])
        self.assertEqual(data["20364"], [6, "B"])
        self.assertEqual(data["30138"], [24, "J"])
        self.assertEqual(data["20189"], [65530, "B"])
        self.assertEqual(data["20185"], [4, "B"])

    async def test_reset_rechecks_current_fault_and_never_retries(self):
        self.coordinator.redpod = True
        self.coordinator._unblock_cmd = const.UNBLOCK_CMD
        with self.assertRaises(HomeAssistantError):
            await self.coordinator.async_unblock()
        self.assertEqual(self.commands, [])
        query = protocol.read_query("I30002")
        for code in (0, 1, 44):
            self.commands.clear()
            self.replies_by_query = {
                query: [json.dumps(["SEC", "1", f"J30002{code:012d}"]).encode()],
                const.UNBLOCK_CMD: [b'["SEC","1","A30255000000000001"]'],
            }
            if code == 44:
                await self.coordinator.async_unblock(expected_error=44)
                self.assertEqual(self.commands, [query, const.UNBLOCK_CMD])
            else:
                with self.assertRaises(HomeAssistantError):
                    await self.coordinator.async_unblock(expected_error=44)
                self.assertEqual(self.commands, [query])

    async def test_recipe_write_uses_the_register_and_verifies_the_signed_result(self):
        self.coordinator.redpod = True
        self.coordinator.data = {"30001": [9, "J"], "30002": [44, "J"]}
        query = protocol.read_query("A20189")
        write = b'["SEC","1","B20189000000065530"]'
        self.replies_by_query = {
            query: Mock(side_effect=[
                [b'["SEC","1","B20189000000000000"]'],
                [b'["SEC","1","B20189000000065530"]'],
            ]),
            write: [b'["SEC","1","A20189000000065530"]'],
        }
        await self.coordinator.async_set_recipe("20189", -6)
        self.assertEqual(self.commands, [query, write, query])

    async def test_wrong_profile_raw_or_invalid_recipe_edit_never_connects(self):
        with self.assertRaises(HomeAssistantError):
            await self.coordinator.async_set_recipe("20185", 1)
        self.coordinator.redpod = True
        for register, value in (("20185", 8), ("20189", -8), ("20908", 2), ("20189", 65535)):
            with self.assertRaises(HomeAssistantError):
                await self.coordinator.async_set_recipe(register, value)
        for register, value in (("20189", 1), ("20185", 0), ("20575", 7), ("20364", 0)):
            with self.assertRaises(HomeAssistantError):
                await self.coordinator.async_set_value(register, value)
        for register in ("30008", "30009", "30025"):
            with self.assertRaises(HomeAssistantError):
                await self.coordinator.async_set_value(register, 1)
        self.assertEqual(self.commands, [])

    async def test_unidentified_panel_registers_are_diagnostics_only(self):
        self.coordinator.redpod = True
        self.coordinator.serial_number = "1"
        self.coordinator.model = "Basic"
        for key in ("20369", "20570", "30139", "30046", "30142", "30143"):
            self.coordinator.stove_id = "one"
            self.coordinator.data[key] = [5, "B"]
            entity = sensor.FourHeatPanelSensor(self.coordinator, "Pellets", key)
            self.assertEqual(entity.entity_category, "diagnostic")
            self.assertFalse(entity.entity_registry_visible_default)
            self.assertEqual(entity.native_value, 5)
            self.assertEqual(entity.extra_state_attributes["data_source"], "unknown")
            with self.assertRaises(HomeAssistantError):
                await self.coordinator.async_set_value(key, 1)
        self.assertEqual(self.commands, [])

    async def test_recipe_rechecks_writable_register_and_encoding(self):
        self.coordinator.redpod = True
        self.coordinator.data = {"20185": [3, "B"]}
        for item in ("B20185000000000035", "J20185000000000003", "B20189000000000003"):
            self.reply = [json.dumps(["SEC", "1", item]).encode()]
            with self.assertRaises(HomeAssistantError):
                await self.coordinator.async_set_recipe("20185", 2)
        self.assertEqual(self.commands, [protocol.read_query("A20185")] * 3)

    async def test_stove_rejection_does_not_retry_or_reset_the_alarm(self):
        self.coordinator.redpod = True
        self.coordinator.data = {"30001": [5, "J"], "30002": [1, "J"]}
        query = protocol.read_query("A20364")
        write = b'["SEC","1","B20364000000000002"]'
        self.replies_by_query = {
            query: [b'["SEC","1","B20364000000000006"]'],
            write: [b'["ERR","0"]'],
        }
        with self.assertRaises(HomeAssistantError):
            await self.coordinator.async_set_value("20364", 2)
        self.assertEqual(self.commands, [query, write])

    async def test_unconfirmed_panel_write_is_not_repeated(self):
        self.coordinator.redpod = True
        query = protocol.read_query("A20575")
        write = b'["SEC","1","B20575000000000006"]'
        self.replies_by_query = {
            query: [b'["SEC","1","B20575000000000001"]'],
            write: [b'["SEC","1","A20575000000000006"]'],
        }
        with self.assertRaisesRegex(HomeAssistantError, "unconfirmed"):
            await self.coordinator.async_set_value("20575", 6)
        self.assertEqual(self.commands, [query, write, query])

    async def test_missing_wrong_or_unaccepted_acknowledgements_raise(self):
        for reply in (["ERR", "0"], ["SEC", "1", "A30138000000000022"],
                      ["SEC", "1", "A20493000000000021"],
                      ["SEC", "1", "B20493000000000022"], []):
            with self.subTest(reply=reply):
                self.reply = [json.dumps(reply).encode()]
                with self.assertRaises(HomeAssistantError):
                    await self.coordinator.async_set_value("20493", 22)

    async def test_invalid_write_values_and_ids_never_connect(self):
        for reading_id, value in (("30138\"", 22), ("２０４９３", 22), (20493, 22),
                                  ("20493", -1), ("20493", 10**12), ("20493", 22.5),
                                  ("20493", float("nan")), ("20493", True)):
            with self.subTest(reading_id=reading_id, value=value), self.assertRaises(HomeAssistantError):
                await self.coordinator.async_set_value(reading_id, value)
        self.assertEqual(self.commands, [])

    async def test_empty_and_truncated_replies_raise(self):
        for reply in ([], [b'["SEC","1"'], [b'not-json'], [b'{"result": 1}']):
            with self.subTest(reply=reply):
                self.reply = reply
                with self.assertRaises(HomeAssistantError):
                    await self.coordinator.async_set_value("20493", 22)

    async def test_connection_failure_is_reported(self):
        self.server.close()
        await self.server.wait_closed()
        with self.assertRaises(HomeAssistantError):
            await self.coordinator.async_set_value("20493", 22)

    async def test_poll_reads_long_snapshot_and_keeps_previous_missing_values(self):
        items = [f"J{reading_id:05d}{reading_id:012d}" for reading_id in range(30000, 30100)]
        self.reply = [json.dumps(["SEL", str(len(items)), *items]).encode()]
        before = self.coordinator.data.copy()
        result = await self.coordinator._async_update_data()
        self.assertEqual(result["30099"], [30099, "J"])
        self.assertEqual(result["30138"], [28, "J"])
        self.assertEqual(self.coordinator.data, before)
        self.assertEqual(self.commands, [b'["SEL","0"]'])

    async def test_fan_output_is_discovered_and_does_not_hold_a_stale_reading(self):
        fan_query = b'["SEC","1","I30009000000000000"]'
        self.replies_by_query = {
            const.DATA_QUERY: [b'["SEL","2","B20575000000000006","J30011000000000005"]'],
            fan_query: [b'["SEC","1","J30009000000000190"]'],
        }
        self.coordinator.data = await self.coordinator._async_update_data()
        self.assertEqual(self.coordinator.data["20575"], [6, "B"])
        self.assertEqual(self.coordinator.data["30009"], [190, "J"])
        self.assertEqual(self.commands, [const.DATA_QUERY, fan_query])

        # Existing entries saved their original snapshot, where 30009 was absent.
        hass = SimpleNamespace(data={"4heat": {"one": {const.DATA_COORDINATOR: self.coordinator}}})
        entry = SimpleNamespace(
            entry_id="one", title="Pellets",
            data={"monitored_conditions": ["B20575000000000006"]},
        )
        self.coordinator.last_update_success = True
        self.coordinator.serial_number = "1"
        self.coordinator.model = "Basic"
        entities = []
        await sensor.async_setup_entry(hass, entry, entities.extend)
        setting, output = entities
        self.assertEqual(setting.native_value, 6)
        self.assertEqual(output.unique_id, "Pellets_30009")
        self.assertEqual(output.native_value, 190)
        self.assertTrue(output.available)

        self.replies_by_query[fan_query] = [b'["ERR","1","5"]']
        self.coordinator.data = await self.coordinator._async_update_data()
        self.assertEqual(setting.native_value, 6)
        self.assertFalse(output.available)

    async def test_failed_poll_raises_instead_of_treating_stale_data_as_success(self):
        self.reply = [b'["ERR","0"]']
        with (
            patch.object(coordinator_module, "asyncio", SimpleNamespace(sleep=AsyncMock())),
            self.assertRaises(UpdateFailed),
        ):
            await self.coordinator._async_update_data()
        self.assertEqual(self.coordinator.data, {"30138": [28, "J"]})

    async def test_stove_commands_also_run_outside_the_event_loop(self):
        self.reply = [b'["SEC","1","A30253000000000001"]']
        self.coordinator._on_cmd = const.ON_CMD
        self.assertTrue(await self.coordinator.async_turn_on())
        self.assertEqual(self.commands, [const.ON_CMD])

    async def test_read_retries_are_bounded_and_do_not_overlap_executor_jobs(self):
        with (
            patch.object(coordinator_module, "exchange", side_effect=OSError("Offline")) as send,
            patch.object(coordinator_module, "asyncio", SimpleNamespace(sleep=AsyncMock())),
            self.assertRaises(UpdateFailed),
        ):
            await self.coordinator._async_update_data()
        self.assertEqual(send.call_count, 3)

    async def test_diagnostics_keep_repeated_readings_and_hide_schedule_times(self):
        schedule = ["CCG", "71", "1"]
        for day in range(1, 8):
            schedule.extend([str(day), *(["06:37", "08:00", "0"] * 3)])
        frames = {
            const.DATA_QUERY: ["SEL", "2", "B20369000000000005", "B20369000000000006"],
            diagnostics._DIAGNOSTIC_QUERY: [
                "SEC", "3", "D10000SYEVO0000562", "B20493000000000028",
                "J30025000000001930",
            ],
            b'["CCG","0"]': schedule,
        }
        self.replies_by_query = {
            query: [json.dumps(response).encode()] for query, response in frames.items()
        }
        self.coordinator.hass.data = {"4heat": {"one": {const.DATA_COORDINATOR: self.coordinator}}}
        entry = SimpleNamespace(entry_id="one", data={"host": "192.0.2.1"})

        report = await diagnostics.async_get_config_entry_diagnostics(self.coordinator.hass, entry)

        self.assertEqual([row["value"] for row in report["snapshot"]], [5, 6])
        self.assertEqual(report["board_product_code"], "SYEVO0000562")
        self.assertEqual(report["additional_registers"][1]["value"], 1930)
        self.assertEqual(report["schedule"], {"format": "CCG", "mode": 1})
        self.assertEqual(report["errors"], {})
        self.assertNotIn("06:37", json.dumps(report))
        self.assertNotIn("192.0.2.1", json.dumps(report))
        self.assertEqual(self.commands, list(frames))
        extra_query = json.loads(self.commands[1])
        self.assertEqual(int(extra_query[1]), len(extra_query[2:]))
        self.assertTrue(all(item[0] in "ACI" for item in extra_query[2:]))

    async def test_diagnostics_report_unsupported_reads_without_losing_snapshot(self):
        coordinator = SimpleNamespace(async_read_diagnostic_frame=AsyncMock(side_effect=[
            ["SEL", "1", "J30138000000000028"],
            TimeoutError("timeout at private host"),
            ["ERR", "1", "5"],
        ]))
        hass = SimpleNamespace(data={"4heat": {"one": {const.DATA_COORDINATOR: coordinator}}})
        with patch.object(diagnostics, "asyncio", SimpleNamespace(sleep=AsyncMock())):
            report = await diagnostics.async_get_config_entry_diagnostics(
                hass, SimpleNamespace(entry_id="one")
            )

        self.assertEqual(report["snapshot"], [{"register": "30138", "marker": "J", "value": 28}])
        self.assertEqual(
            report["errors"], {"additional_registers": "timeout", "schedule": "unexpected_reply"}
        )


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_unload_includes_number_and_preserves_other_entries(self):
        hass = SimpleNamespace(
            data={"4heat": {"one": {}, "two": {}}},
            config_entries=SimpleNamespace(async_unload_platforms=AsyncMock(return_value=True)),
            services=SimpleNamespace(async_remove=Mock()),
        )
        entry = SimpleNamespace(entry_id="one")
        self.assertTrue(await integration.async_unload_entry(hass, entry))
        self.assertIn("number", hass.config_entries.async_unload_platforms.call_args.args[1])
        self.assertEqual(hass.data["4heat"], {"two": {}})
        hass.services.async_remove.assert_not_called()


if __name__ == "__main__":
    unittest.main()
