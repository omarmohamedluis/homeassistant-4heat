"""Room thermostat set point control for 4Heat."""

import math

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import UnitOfTemperature
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DATA_COORDINATOR,
    DOMAIN,
    MAX_ROOM_TARGET_TEMPERATURE,
    MIN_ROOM_TARGET_TEMPERATURE,
    ROOM_TARGET_READ_TYPE,
    ROOM_TARGET_WRITE_TYPE,
)


async def async_setup_entry(hass, entry, async_add_entities):
    """Expose the control only when a room set point is reported."""
    coordinator = hass.data[DOMAIN][entry.entry_id][DATA_COORDINATOR]
    if (
        ROOM_TARGET_READ_TYPE in coordinator.data
        or ROOM_TARGET_WRITE_TYPE in coordinator.data
    ):
        async_add_entities([FourHeatRoomTargetTemperature(coordinator, entry.title)])


class FourHeatRoomTargetTemperature(CoordinatorEntity, NumberEntity):
    """Read the room set point and write its separate command register."""

    _attr_has_entity_name = True
    _attr_translation_key = "room_target_temperature"
    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_min_value = MIN_ROOM_TARGET_TEMPERATURE
    _attr_native_max_value = MAX_ROOM_TARGET_TEMPERATURE
    _attr_native_step = 1
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator, name):
        """Attach the control to the existing stove device."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.stove_id}_room_target_temperature"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, coordinator.serial_number)},
            "name": name,
            "manufacturer": "4Heat",
            "model": coordinator.model,
        }

    @property
    def native_value(self):
        """Prefer the thermostat readback over the writable setting."""
        for reading_id in (ROOM_TARGET_READ_TYPE, ROOM_TARGET_WRITE_TYPE):
            reading = (self.coordinator.data or {}).get(reading_id)
            if reading is not None and reading[0] is not None:
                return reading[0]
        return None

    @property
    def available(self):
        """Require a current reading and a successful coordinator update."""
        return super().available and self.native_value is not None

    async def async_set_native_value(self, value):
        """Set the thermostat without sending a stove on/off command."""
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or not self.native_min_value <= value <= self.native_max_value
            or value != int(value)
        ):
            raise HomeAssistantError(
                f"Temperature must be a whole number between "
                f"{self.native_min_value} and {self.native_max_value} °C"
            )
        if not self.available:
            raise HomeAssistantError("The room thermostat is unavailable")

        await self.coordinator.async_set_value(ROOM_TARGET_WRITE_TYPE, int(value))
        await self.coordinator.async_request_refresh()
