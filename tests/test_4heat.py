"""Exercise thermostat controls against HA entities and a local TCP module."""

import asyncio
import importlib
import json
import threading
import unittest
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


def entity_coordinator(data):
    """Only the coordinator boundary is mocked; entity classes come from HA."""
    return SimpleNamespace(
        data=data,
        last_update_success=True,
        serial_number="1",
        model="Basic",
        stove_id="entry-1",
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
            with self.subTest(value=value):
                with self.assertRaises(HomeAssistantError):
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
        with self.assertLogs(sensor._LOGGER, level="ERROR"):
            entity = sensor.FourHeatDevice(coordinator, "30142", "Pellets")
        self.assertEqual(entity.name, "Pellets UN 30142")
        self.assertEqual(entity.native_value, 10)
        self.assertIsNone(entity.native_unit_of_measurement)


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
                for chunk in self.replies_by_query.get(command, self.reply):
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

        # Bypass HA's scheduling constructor to exercise I/O methods in isolation.
        self.coordinator = coordinator_module.FourHeatDataUpdateCoordinator.__new__(
            coordinator_module.FourHeatDataUpdateCoordinator
        )
        self.coordinator._host = "127.0.0.1"
        self.coordinator._io_lock = threading.Lock()
        self.coordinator.hass = SimpleNamespace(async_add_executor_job=asyncio.to_thread)
        self.coordinator.data = {"30138": [28, "J"]}

    async def asyncTearDown(self):
        self.server.close()
        await self.server.wait_closed()

    async def test_real_write_frame_and_fragmented_acknowledgement(self):
        self.reply = [b'["SEC","1",', b'"A20493', b'000000000022"]\r\n']
        await self.coordinator.async_set_value("20493", 22.0)
        self.assertEqual(self.commands, [b'["SEC","1","B20493000000000022"]'])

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
            with self.subTest(reading_id=reading_id, value=value):
                with self.assertRaises(HomeAssistantError):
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
        with patch.object(coordinator_module, "asyncio", SimpleNamespace(sleep=AsyncMock())):
            with self.assertRaises(UpdateFailed):
                await self.coordinator._async_update_data()
        self.assertEqual(self.coordinator.data, {"30138": [28, "J"]})

    async def test_stove_commands_also_run_outside_the_event_loop(self):
        self.reply = [b'["SEC","1","A30253000000000001"]']
        self.coordinator._on_cmd = const.ON_CMD
        self.assertTrue(await self.coordinator.async_turn_on())
        self.assertEqual(self.commands, [const.ON_CMD])

    async def test_read_retries_are_bounded_and_do_not_overlap_executor_jobs(self):
        with patch.object(coordinator_module, "exchange", side_effect=OSError("Offline")) as send:
            with patch.object(coordinator_module, "asyncio", SimpleNamespace(sleep=AsyncMock())):
                with self.assertRaises(UpdateFailed):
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
