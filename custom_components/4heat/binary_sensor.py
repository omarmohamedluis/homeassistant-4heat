"""Read-only safety indications from the RedPod display."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory

from .const import DATA_COORDINATOR, DOMAIN, ERROR_TYPE
from .entity import FourHeatEntity


async def async_setup_entry(hass, entry, async_add_entities):
    """Make Er01 visible independently of the error reset switch."""
    coordinator = hass.data[DOMAIN][entry.entry_id][DATA_COORDINATOR]
    if coordinator.redpod:
        async_add_entities([FourHeatHopperAlarm(coordinator, entry.title, "hopper_alarm")])


class FourHeatHopperAlarm(FourHeatEntity, BinarySensorEntity):
    """Report the current thermostat alarm, without estimating hopper temperature."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:thermometer-alert"

    @property
    def available(self):
        reading = (self.coordinator.data or {}).get(ERROR_TYPE)
        return super().available and reading is not None and reading[1] == "J"

    @property
    def is_on(self):
        return (self.coordinator.data or {}).get(ERROR_TYPE) == [1, "J"]

    @property
    def extra_state_attributes(self):
        return self.reading_attributes(ERROR_TYPE, "calculated")
