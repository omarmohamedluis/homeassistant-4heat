"""The 4Heat integration."""

import logging

from homeassistant.components.switch import SwitchEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DATA_COORDINATOR,
    DOMAIN,
    ERROR_TYPE,
    MODE_NAMES,
    MODE_TYPE,
    SENSOR_TYPES,
)
from .coordinator import FourHeatDataUpdateCoordinator
from .entity import FourHeatEntity

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, entry, async_add_entities):
    """Add an FourHeat entry."""
    coordinator: FourHeatDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id][
        DATA_COORDINATOR
    ]
    if coordinator.redpod:
        async_add_entities([RedPodPowerSwitch(coordinator, entry.title, "power")])
        return
    registers = [MODE_TYPE, ERROR_TYPE] if coordinator.supports_reset else [MODE_TYPE]
    async_add_entities(FourHeatSwitch(coordinator, reg, entry.title) for reg in registers)


class RedPodPowerSwitch(FourHeatEntity, SwitchEntity):
    """Keep the power command independent of fault acknowledgement."""

    _attr_icon = "mdi:power"

    @property
    def available(self):
        return super().available and self.is_on is not None

    @property
    def is_on(self):
        reading = (self.coordinator.data or {}).get(MODE_TYPE)
        if not reading or reading[1] != "J":
            return None
        return reading[0] not in (0, 7, 8, 9)

    @property
    def extra_state_attributes(self):
        return self.reading_attributes(MODE_TYPE, "calculated")

    async def async_turn_on(self, **kwargs):
        await self.coordinator.async_turn_on()
        # A recent settings change may have started HA's refresh cooldown.
        await self.coordinator.async_refresh()

    async def async_turn_off(self, **kwargs):
        await self.coordinator.async_turn_off()
        await self.coordinator.async_request_refresh()


class FourHeatSwitch(CoordinatorEntity, SwitchEntity):
    """Representation of a 4Heat device."""

    def __init__(self, coordinator, sensor_type, name):
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._sensor = SENSOR_TYPES[sensor_type][0]
        self._name = name
        self.type = sensor_type
        self._attr_icon = "mdi:power" if sensor_type == MODE_TYPE else "mdi:alert-remove-outline"
        self.coordinator = coordinator
        self._last_value = None
        self.serial_number = coordinator.serial_number
        self.model = coordinator.model
        _LOGGER.debug(self.coordinator)

    @property
    def name(self):
        """Return the name of the sensor."""
        return f"{self._name} {self._sensor}"

    @property
    def is_on(self):
        """Return true if switch is on."""
        if self.type not in self.coordinator.data: 
            return False
        if self.type == MODE_TYPE:
            return self.coordinator.data[self.type][0] not in [0,7,8,9]
        elif self.type == ERROR_TYPE:
            return self.coordinator.data[self.type][0] != 0

    async def async_turn_on(self, **kwargs):
        """Turn the switch on."""
        if self.type == MODE_TYPE:
            await self.coordinator.async_turn_on()
        await self.coordinator.async_request_refresh()
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        """Turn the switch off."""
        if self.type == MODE_TYPE:
            await self.coordinator.async_turn_off()
        elif self.type == ERROR_TYPE:
            await self.coordinator.async_unblock()
        await self.coordinator.async_request_refresh()
        self.async_write_ha_state()


    @property
    def unique_id(self):
        """Return unique id based on device serial and variable."""
        return f"{self._name}_{self.type}"

    @property
    def device_info(self):
        """Return information about the device."""
        return {
            "identifiers": {(DOMAIN, self.serial_number)},
            "name": self._name,
            "manufacturer": "4Heat",
            "model": self.model,
        }

    @property
    def state_attributes(self):
        try:
            if self.type == MODE_TYPE:
                return {
                    "Num Val": self.coordinator.data[self.type][0],
                    "Val text": MODE_NAMES[self.coordinator.data[self.type][0]]
                }
            elif self.type == ERROR_TYPE:
                return {"Num Val": self.coordinator.data[self.type][0]}
            else:
                return None

        except (KeyError, TypeError, IndexError) as ex:
            _LOGGER.error(ex)
            return None
