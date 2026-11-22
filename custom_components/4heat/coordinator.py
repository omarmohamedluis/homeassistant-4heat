"""Provides the MYPV DataUpdateCoordinator."""
from datetime import timedelta
import logging
import asyncio
import threading
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    DOMAIN, DATA_QUERY, ERROR_QUERY,
    RESULT_ERROR, CONF_MODE, MODES, MODE_TYPE, ERROR_TYPE
)
from .protocol import FourHeatProtocolError, exchange, write_value

_LOGGER = logging.getLogger(__name__)


class FourHeatDataUpdateCoordinator(DataUpdateCoordinator):
    """Class to manage fetching 4heat data."""

    def __init__(self, hass: HomeAssistant, *, config: dict, options: dict, id: str):
        """Initialize global 4heat data updater."""
        self._host = config[CONF_HOST]
        self._io_lock = threading.Lock()
        self._mode = False
        self.swiches = [MODE_TYPE]
        self.stove_id = id

        if CONF_MODE in config:
            self._mode = config[CONF_MODE]

        if self._mode == False:
            self._on_cmd = MODES[0][0]
            self._off_cmd = MODES[0][1]
            self._unblock_cmd = MODES[0][2]
            self.swiches.append(ERROR_TYPE)
        else:
            self._on_cmd = MODES[1][0]
            self._off_cmd = MODES[1][1]
            self._unblock_cmd = MODES[1][2]

        self._next_update = 0
        self.model = "Basic"
        self.serial_number = "1"
        update_interval = timedelta(seconds=60)

        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=update_interval,
        )

    async def _async_update_data(self) -> dict:
        """Fetch data from 4heat."""
        def _update_data() -> dict:
            """Read one snapshot without modifying the live coordinator data."""
            with self._io_lock:
                items = exchange(self._host, DATA_QUERY)
                if items and items[0] == RESULT_ERROR:
                    items = exchange(self._host, ERROR_QUERY)
            if len(items) < 3 or items[0] not in ("SEL", "SEC"):
                raise FourHeatProtocolError("No readings returned by 4Heat")
            readings = dict(self.data or {})
            parsed = 0
            for item in items[2:]:
                if len(item) != 18 or not item[1:6].isascii() or not item[1:6].isdigit():
                    continue
                try:
                    value = int(item[6:])
                except ValueError:
                    _LOGGER.debug("Ignoring invalid 4Heat reading: %s", item)
                    continue
                readings[item[1:6]] = [value, item[0]]
                parsed += 1
            if not parsed:
                raise FourHeatProtocolError("No valid readings returned by 4Heat")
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
        return await self._async_send_command(self._on_cmd)

    async def async_turn_off(self) -> bool:
        return await self._async_send_command(self._off_cmd)

    async def async_unblock(self) -> bool:
        return await self._async_send_command(self._unblock_cmd)

    async def async_read_diagnostic_frame(self, query: bytes) -> list[str]:
        """Read one diagnostic frame without overlapping other stove requests."""
        def read_frame():
            with self._io_lock:
                # Some modules need time to accept data after opening the socket.
                return exchange(self._host, query, timeout=4, connect_delay=0.5)

        return await self.hass.async_add_executor_job(read_frame)

    async def _async_send_command(self, command) -> bool:
        """Run socket I/O outside the event loop and serialize module access."""
        if command is None:
            raise HomeAssistantError("This command is unavailable in limited mode")

        def send_command():
            with self._io_lock:
                response = exchange(self._host, command)
            if not response or response[0] == RESULT_ERROR:
                raise FourHeatProtocolError("4Heat rejected the command")

        try:
            await self.hass.async_add_executor_job(send_command)
        except (OSError, FourHeatProtocolError) as err:
            raise HomeAssistantError(f"4Heat command failed: {err}") from err
        return True


    async def async_set_value(self, id, value) -> bool:
        """Write a value without blocking HA or hiding rejected commands."""
        def set_value():
            with self._io_lock:
                write_value(self._host, id, value)

        try:
            await self.hass.async_add_executor_job(set_value)
        except (OSError, ValueError, FourHeatProtocolError) as err:
            raise HomeAssistantError(f"Could not set 4Heat reading {id}: {err}") from err
        return True

