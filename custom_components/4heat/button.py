"""Manual error acknowledgement for the RedPod."""

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.exceptions import HomeAssistantError

from .const import DATA_COORDINATOR, DOMAIN, ERROR_TYPE
from .entity import FourHeatEntity


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id][DATA_COORDINATOR]
    if coordinator.redpod and coordinator.supports_reset:
        async_add_entities([FourHeatResetButton(coordinator, entry.title, "reset_error")])


class FourHeatResetButton(FourHeatEntity, ButtonEntity):
    """Request a reset of the displayed fault with a single press."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:alert-remove-outline"

    @property
    def _active_error(self):
        reading = (self.coordinator.data or {}).get(ERROR_TYPE)
        if reading and reading[1] == "J" and reading[0] > 0:
            return reading[0]
        return None

    @property
    def available(self):
        return super().available and self._active_error is not None

    async def async_press(self):
        if not self.available:
            raise HomeAssistantError("No current alarm to reset")
        try:
            await self.coordinator.async_unblock(expected_error=self._active_error)
        finally:
            await self.coordinator.async_request_refresh()
