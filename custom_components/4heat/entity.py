"""Shared identity for controls and translated 4Heat sensors."""

from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


class FourHeatEntity(CoordinatorEntity):
    """Attach a named entity to the existing device, independently of its title."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, name, key):
        super().__init__(coordinator)
        self._attr_translation_key = key
        self._attr_unique_id = f"{coordinator.stove_id}_{key}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, coordinator.serial_number)},
            "name": name,
            "manufacturer": "4Heat",
            "model": coordinator.model,
        }
