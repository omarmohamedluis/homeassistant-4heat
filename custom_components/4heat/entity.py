"""Shared identity for controls and translated 4Heat sensors."""

from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import ATTR_MARKER, ATTR_NUM_VAL, ATTR_READING_ID, DOMAIN


class FourHeatEntity(CoordinatorEntity):
    """Attach a named entity to the existing device, independently of its title."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, name, key):
        super().__init__(coordinator)
        self._attr_translation_key = key
        prefix = coordinator.stove_id
        if coordinator.redpod and key != "room_target_temperature":
            prefix += "_redpod"
        self._attr_unique_id = f"{prefix}_{key}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, coordinator.serial_number)},
            "name": name,
            "manufacturer": "4Heat",
            "model": coordinator.model,
        }

    def reading_attributes(self, register, source):
        """Keep the original panel reading alongside its displayed interpretation."""
        reading = (self.coordinator.data or {}).get(register)
        if not reading:
            return None
        return {
            ATTR_READING_ID: register,
            ATTR_NUM_VAL: reading[0],
            ATTR_MARKER: reading[1],
            "data_source": source,
        }
