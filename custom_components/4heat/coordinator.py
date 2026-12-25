"""Coordinate reads and writes to a single 4Heat module."""
import asyncio
import logging
import threading
from datetime import timedelta
from time import monotonic

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_MODE,
    CONF_REDPOD,
    DATA_QUERY,
    DOMAIN,
    ERROR_QUERY,
    ERROR_TYPE,
    EXHAUST_TEMPERATURE_TYPE,
    EXTRACTOR_REFERENCE_TYPE,
    HEATING_FAN_OUTPUT_QUERY,
    HEATING_FAN_OUTPUT_TYPE,
    LEVEL_SETTINGS,
    MODE_TYPE,
    MODES,
    RECIPES,
    REDPOD_FAN_READINGS,
    RESULT_ERROR,
    ROOM_FAN_SETTING_TYPE,
    ROOM_TARGET_READ_TYPE,
    ROOM_TARGET_WRITE_TYPE,
    UNIDENTIFIED_REDPOD_REGISTERS,
)
from .protocol import FourHeatProtocolError, exchange, read_query, write_value
from .redpod import ACTIVE_SECONDS, IDLE_SECONDS, RedPodPolling, encode_recipe, setting_value

_LOGGER = logging.getLogger(__name__)


def _read_batch(expected: dict[str, str]) -> bytes:
    """Request the registers whose reply markers are listed in expected."""
    return read_query(*(
        f"A{key}" if marker == "B" else f"I{key}"
        for key, marker in expected.items()
    ))


_REDPOD_READS = {
    **dict.fromkeys(REDPOD_FAN_READINGS, "J"),
    **dict.fromkeys(RECIPES, "B"),
}
_REDPOD_QUERY = _read_batch(_REDPOD_READS)
_FAST_REGISTERS = (*REDPOD_FAN_READINGS, EXHAUST_TEMPERATURE_TYPE, MODE_TYPE, ERROR_TYPE)
_FAST_QUERY = read_query(*(f"I{key}" for key in _FAST_REGISTERS))
_REDPOD_LEGACY_READS = {
    key: marker for key, marker in _REDPOD_READS.items() if key != EXTRACTOR_REFERENCE_TYPE
}


def _parse_readings(items: list[str]) -> dict:
    """Extract numeric readings from a 4Heat response."""
    readings = {}
    for item in items[2:]:
        if len(item) != 18 or not item[1:6].isascii() or not item[1:6].isdigit():
            continue
        digits = item[6:].removeprefix("-")
        if not digits.isascii() or not digits.isdigit():
            _LOGGER.debug("Ignoring invalid 4Heat reading: %s", item)
            continue
        readings[item[1:6]] = [int(item[6:]), item[0]]
    return readings


class FourHeatDataUpdateCoordinator(DataUpdateCoordinator):
    """Class to manage fetching 4heat data."""

    redpod = False

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry):
        """Initialize global 4heat data updater."""
        config, options = entry.data, entry.options
        self._host = config[CONF_HOST]
        self._io_lock = threading.Lock()
        self.redpod = options.get(CONF_REDPOD, False)
        self._mode = False
        self.stove_id = entry.entry_id

        if CONF_MODE in config:
            self._mode = config[CONF_MODE]

        if self._mode == False:
            self._on_cmd = MODES[0][0]
            self._off_cmd = MODES[0][1]
            self._unblock_cmd = MODES[0][2]
        else:
            self._on_cmd = MODES[1][0]
            self._off_cmd = MODES[1][1]
            self._unblock_cmd = MODES[1][2]

        self._polling = RedPodPolling()
        self._force_full = False
        self.model = "Basic"
        self.serial_number = "1"

        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=IDLE_SECONDS),
        )

    async def async_request_refresh(self) -> None:
        """Include settings on explicit refreshes, especially after writes."""
        if self.redpod:
            self._force_full = True
        await super().async_request_refresh()

    def _read_fast(self) -> dict:
        """Read all six time-sensitive registers in one read-only frame."""
        with self._io_lock:
            frame = exchange(self._host, _FAST_QUERY, timeout=4, connect_delay=0.5)
        readings = _parse_readings(frame)
        if (
            frame[:2] != ["SEC", str(len(_FAST_REGISTERS))]
            or len(frame) != len(_FAST_REGISTERS) + 2
            or readings.keys() != set(_FAST_REGISTERS)
            or any(marker != "J" for _, marker in readings.values())
        ):
            raise FourHeatProtocolError("Incomplete or invalid fast 4Heat response")
        return readings

    async def _async_update_data(self) -> dict:
        """Use the same HA coordinator and I/O lock for full and fast polls."""
        if not self.redpod:
            return await self._async_full_update()

        polling = self._polling
        # HA rounds scheduled refreshes to a second boundary. Wait out any
        # fractional remainder so short intervals don't flood the module.
        wait = polling.next_start - monotonic()
        if not self._force_full and 0 < wait < 1:
            await asyncio.sleep(wait)

        started = monotonic()
        fast = not self._force_full and started < polling.full_due
        self._force_full = False
        if fast:
            try:
                readings = await self.hass.async_add_executor_job(self._read_fast)
            except (OSError, FourHeatProtocolError) as err:
                _LOGGER.debug("Fast poll failed, using a full snapshot: %s", err)
                polling.fast_retry_at = monotonic() + IDLE_SECONDS
                fast = False
            else:
                data = {**self.data, **readings}

        if not fast:
            polling.full_due = 0
            try:
                data = await self._async_full_update()
            except UpdateFailed:
                # Never keep a sub-second retry delay after a failed poll.
                self.update_interval = max(self.update_interval, timedelta(seconds=ACTIVE_SECONDS))
                raise

        delay = polling.schedule(data, started, monotonic(), fast=fast)
        self.update_interval = timedelta(seconds=delay)
        return data

    async def _async_full_update(self) -> dict:
        """Fetch a complete snapshot, retrying only failed reads."""
        def _update_data() -> dict:
            """Read one snapshot without modifying the live coordinator data."""
            with self._io_lock:
                items = exchange(self._host, DATA_QUERY)
                if items and items[0] == RESULT_ERROR:
                    items = exchange(self._host, ERROR_QUERY)
            if len(items) < 3 or items[0] not in ("SEL", "SEC"):
                raise FourHeatProtocolError("No readings returned by 4Heat")
            current = _parse_readings(items)
            if not current:
                raise FourHeatProtocolError("No valid readings returned by 4Heat")

            def supplement(query, expected, *, fallback_reads=None):
                """Merge only requested registers returned by the module."""
                try:
                    with self._io_lock:
                        reply = exchange(self._host, query, timeout=4, connect_delay=0.5)
                        # Some boards reject a whole batch for one unsupported ID.
                        if fallback_reads and reply and reply[0] == RESULT_ERROR:
                            expected = fallback_reads
                            reply = exchange(
                                self._host, _read_batch(expected), timeout=4, connect_delay=0.5
                            )
                except (OSError, FourHeatProtocolError) as err:
                    _LOGGER.debug("Could not read additional registers: %s", err)
                else:
                    if reply and reply[0] == "SEC":
                        for key, reading in _parse_readings(reply).items():
                            if expected.get(key) != reading[1]:
                                continue
                            # Prefer the fan readings sampled together in this frame.
                            if key in REDPOD_FAN_READINGS or key not in current:
                                current[key] = reading

            if self.redpod:
                supplement(_REDPOD_QUERY, _REDPOD_READS, fallback_reads=_REDPOD_LEGACY_READS)
                # The short error response omits the selectors and thermostat.
                # Ask for missing settings directly, never reuse stale values.
                missing = {key: "B" for key in LEVEL_SETTINGS if key not in current}
                if ROOM_TARGET_READ_TYPE not in current and ROOM_TARGET_WRITE_TYPE not in current:
                    missing[ROOM_TARGET_READ_TYPE] = "J"
                if missing:
                    supplement(_read_batch(missing), missing)
                return current
            if ROOM_FAN_SETTING_TYPE in current and HEATING_FAN_OUTPUT_TYPE not in current:
                supplement(HEATING_FAN_OUTPUT_QUERY, {HEATING_FAN_OUTPUT_TYPE: "J"})
            readings = dict(self.data or {})
            # A previous output reading cannot represent the current fan output.
            readings.pop(HEATING_FAN_OUTPUT_TYPE, None)
            readings.update(current)
            return readings

        for attempt in range(3):
            try:
                return await self.hass.async_add_executor_job(_update_data)
            except (OSError, FourHeatProtocolError) as err:
                if attempt == 2:
                    raise UpdateFailed(f"Unable to read 4Heat: {err}") from err
                _LOGGER.debug("4Heat read attempt %s failed: %s", attempt + 1, err)
                await asyncio.sleep(2 ** attempt)


    async def async_turn_on(self) -> bool:
        result = await self._async_send_command(self._on_cmd)
        if self.redpod:
            # The first read after a successful ON can still report OFF.
            self._polling.starting_until = monotonic() + IDLE_SECONDS
            self._force_full = True
            self.update_interval = timedelta(seconds=ACTIVE_SECONDS)
        return result

    async def async_turn_off(self) -> bool:
        result = await self._async_send_command(self._off_cmd)
        if self.redpod:
            self._polling.starting_until = 0
        return result

    @property
    def supports_reset(self) -> bool:
        return self._unblock_cmd is not None

    async def async_unblock(self, expected_error=None) -> bool:
        if self.redpod and expected_error is None:
            raise HomeAssistantError("An active error is required for reset")
        return await self._async_send_command(self._unblock_cmd, expected_error)

    async def async_read_diagnostic_frame(self, query: bytes) -> list[str]:
        """Read one diagnostic frame without overlapping other stove requests."""
        def read_frame():
            with self._io_lock:
                # Some modules need time to accept data after opening the socket.
                return exchange(self._host, query, timeout=4, connect_delay=0.5)

        return await self.hass.async_add_executor_job(read_frame)

    async def _async_send_command(self, command, expected_error=None) -> bool:
        """Run socket I/O outside the event loop and serialize module access."""
        if command is None:
            raise HomeAssistantError("This command is unavailable in limited mode")

        def send_command():
            with self._io_lock:
                if expected_error is not None:
                    reply = exchange(
                        self._host, read_query(f"I{ERROR_TYPE}"), timeout=4, connect_delay=0.5
                    )
                    if (
                        expected_error <= 0
                        or reply[:2] != ["SEC", "1"]
                        or len(reply) != 3
                        or _parse_readings(reply).get(ERROR_TYPE) != [expected_error, "J"]
                    ):
                        raise FourHeatProtocolError("The active error could not be confirmed")
                response = exchange(self._host, command)
            if not response or response[0] == RESULT_ERROR:
                raise FourHeatProtocolError("4Heat rejected the command")

        try:
            await self.hass.async_add_executor_job(send_command)
        except (OSError, FourHeatProtocolError) as err:
            raise HomeAssistantError(f"4Heat command failed: {err}") from err
        return True


    async def async_set_recipe(self, register, value):
        """Only accept signed menu steps on the four-button profile."""
        if not self.redpod or register not in RECIPES:
            raise HomeAssistantError("Unknown recipe for this stove profile")
        try:
            raw = encode_recipe(value)
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err
        await self._async_write(register, raw, check_panel=True)

    async def async_set_value(self, id, value) -> bool:
        """Keep raw recipe writes out of the generic set_value action."""
        if self.redpod and id in REDPOD_FAN_READINGS:
            raise HomeAssistantError("RedPod fan readings are read-only")
        if self.redpod and id in UNIDENTIFIED_REDPOD_REGISTERS:
            raise HomeAssistantError("Unidentified RedPod registers are read-only")
        if id in RECIPES:
            raise HomeAssistantError("Use the four-button recipe controls")
        panel = self.redpod and id in LEVEL_SETTINGS
        if panel and (isinstance(value, bool) or value not in range(1, 7)):
            raise HomeAssistantError("Expected a level between 1 and 6")
        return await self._async_write(id, value, check_panel=panel)

    async def _async_write(self, id, value, *, check_panel) -> bool:
        """Write a value without blocking HA or hiding rejected commands."""
        def set_value():
            with self._io_lock:
                if check_panel:
                    # Check the register itself. The board decides whether to
                    # accept the change in its current operating state.
                    query = read_query(f"A{id}")
                    reply = exchange(self._host, query, timeout=4, connect_delay=0.5)
                    if (
                        reply[:2] != ["SEC", "1"]
                        or len(reply) != 3
                        or setting_value(_parse_readings(reply), id) is None
                    ):
                        raise FourHeatProtocolError("No valid writable setting returned by 4Heat")
                write_value(self._host, id, value, connect_delay=0.5 if check_panel else 0)
                if check_panel:
                    reply = exchange(self._host, query, timeout=4, connect_delay=0.5)
                    if (
                        reply[:2] != ["SEC", "1"]
                        or len(reply) != 3
                        or _parse_readings(reply).get(id) != [value, "B"]
                    ):
                        raise FourHeatProtocolError(
                            "Write acknowledged but unconfirmed. Verify the panel before retrying"
                        )

        try:
            await self.hass.async_add_executor_job(set_value)
        except (OSError, ValueError, FourHeatProtocolError) as err:
            raise HomeAssistantError(f"Could not set 4Heat reading {id}: {err}") from err
        return True

