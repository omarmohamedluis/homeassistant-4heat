"""Four-button RedPod power and room fan selectors."""

from homeassistant.components.select import SelectEntity
from homeassistant.exceptions import HomeAssistantError

from .const import DATA_COORDINATOR, DOMAIN, LEVEL_OPTIONS, LEVEL_SETTINGS, POWER_TYPE
from .entity import FourHeatEntity
from .redpod import can_change_setting


async def async_setup_entry(hass, entry, async_add_entities):
    """Keep 1–5 and Auto specific to the four-button profile."""
    coordinator = hass.data[DOMAIN][entry.entry_id][DATA_COORDINATOR]
    if coordinator.redpod:
        async_add_entities(
            FourHeatLevel(coordinator, entry.title, register) for register in LEVEL_SETTINGS
        )


class FourHeatLevel(FourHeatEntity, SelectEntity):
    """Select the requested level independently of the current output."""

    def __init__(self, coordinator, name, register):
        super().__init__(coordinator, name, LEVEL_SETTINGS[register])
        self._attr_options = list(LEVEL_OPTIONS)
        self.register = register

    @property
    def icon(self):
        if self.register == POWER_TYPE:
            return "mdi:fire-circle"
        return "mdi:fan-auto" if self.current_option == "auto" else "mdi:fan-chevron-up"

    @property
    def current_option(self):
        reading = (self.coordinator.data or {}).get(self.register)
        if not reading or reading[0] not in range(1, 7):
            return None
        return LEVEL_OPTIONS[reading[0] - 1]

    @property
    def available(self):
        return super().available and can_change_setting(self.coordinator.data or {}, self.register)

    async def async_select_option(self, option):
        if not self.available or option not in LEVEL_OPTIONS:
            raise HomeAssistantError("This level is unavailable")
        await self.coordinator.async_set_value(self.register, LEVEL_OPTIONS.index(option) + 1)
        await self.coordinator.async_request_refresh()
