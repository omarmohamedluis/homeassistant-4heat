"""Room thermostat and four-button user recipe controls for 4Heat."""

import math

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.exceptions import HomeAssistantError

from .const import (
    DATA_COORDINATOR,
    DOMAIN,
    MAX_ROOM_TARGET_TEMPERATURE,
    MIN_ROOM_TARGET_TEMPERATURE,
    PELLET_RECIPE,
    RECIPES,
    ROOM_TARGET_READ_TYPE,
    ROOM_TARGET_WRITE_TYPE,
)
from .entity import FourHeatEntity
from .redpod import setting_value


async def async_setup_entry(hass, entry, async_add_entities):
    """Expose a reported thermostat and the four-button profile's recipes."""
    coordinator = hass.data[DOMAIN][entry.entry_id][DATA_COORDINATOR]
    entities = []
    if (
        ROOM_TARGET_READ_TYPE in coordinator.data
        or ROOM_TARGET_WRITE_TYPE in coordinator.data
    ):
        entities.append(FourHeatRoomTargetTemperature(coordinator, entry.title))
    if coordinator.redpod:
        entities.extend(FourHeatRecipe(coordinator, entry.title, key) for key in RECIPES)
    if entities:
        async_add_entities(entities)


class FourHeatRoomTargetTemperature(FourHeatEntity, NumberEntity):
    """Read the room set point and write its separate command register."""

    _attr_icon = "mdi:thermostat-cog"
    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_min_value = MIN_ROOM_TARGET_TEMPERATURE
    _attr_native_max_value = MAX_ROOM_TARGET_TEMPERATURE
    _attr_native_step = 1
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator, name):
        """Attach the control to the existing stove device."""
        super().__init__(coordinator, name, "room_target_temperature")

    @property
    def _active_register(self):
        """Prefer the thermostat readback over the writable setting."""
        for reading_id in (ROOM_TARGET_READ_TYPE, ROOM_TARGET_WRITE_TYPE):
            reading = (self.coordinator.data or {}).get(reading_id)
            if reading is not None and reading[0] is not None:
                return reading_id
        return None

    @property
    def native_value(self):
        register = self._active_register
        return self.coordinator.data[register][0] if register else None

    @property
    def extra_state_attributes(self):
        return self.reading_attributes(self._active_register, "direct")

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


class FourHeatRecipe(FourHeatEntity, NumberEntity):
    """Adjust a signed recipe step reported by the four-button panel."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_min_value = -7
    _attr_native_max_value = 7
    _attr_native_step = 1
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator, name, register):
        super().__init__(coordinator, name, f"set_{RECIPES[register]}")
        self.register = register
        self._attr_icon = "mdi:fire-circle" if register == PELLET_RECIPE else "mdi:fan-plus"

    @property
    def native_value(self):
        return setting_value(self.coordinator.data or {}, self.register)

    @property
    def extra_state_attributes(self):
        return self.reading_attributes(self.register, "decoded")

    @property
    def available(self):
        return super().available and self.native_value is not None

    async def async_set_native_value(self, value):
        if not self.available:
            raise HomeAssistantError("The recipe setting is unavailable")
        await self.coordinator.async_set_recipe(self.register, value)
        await self.coordinator.async_request_refresh()
