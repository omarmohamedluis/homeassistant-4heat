"""The 4Heat integration."""

import logging

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import CONF_MONITORED_CONDITIONS, EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    AIR_RECIPE,
    ATTR_MARKER,
    ATTR_NUM_VAL,
    ATTR_READING_ID,
    ATTR_STOVE_ID,
    COMBUSTION_TYPE,
    DATA_COORDINATOR,
    DOMAIN,
    ERROR_NAMES,
    ERROR_TYPE,
    EXTRACTOR_TYPE,
    HEATING_FAN_OUTPUT_TYPE,
    MODE_NAMES,
    MODE_TYPE,
    PELLET_RECIPE,
    POWER_NAMES,
    POWER_TYPE,
    RECIPES,
    ROOM_FAN_SETTING_TYPE,
    SENSOR_TYPES,
    UNIDENTIFIED_REDPOD_REGISTERS,
)
from .coordinator import FourHeatDataUpdateCoordinator
from .entity import FourHeatEntity
from .redpod import (
    FAN_LEVELS,
    FAN_OUTPUT_STATES,
    PHASE_OPTIONS,
    combustion_phase,
    decode_recipe,
)

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, entry, async_add_entities):
    """Add an FourHeat entry."""
    coordinator: FourHeatDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id][
        DATA_COORDINATOR
    ]
    sensor_ids = dict.fromkeys(
        item[1:6] for item in entry.data[CONF_MONITORED_CONDITIONS] if len(item) > 5
    )
    if coordinator.redpod or ROOM_FAN_SETTING_TYPE in coordinator.data or HEATING_FAN_OUTPUT_TYPE in coordinator.data:
        sensor_ids[HEATING_FAN_OUTPUT_TYPE] = None

    entities = [
        FourHeatDevice(coordinator, sensor_id, entry.title) for sensor_id in sensor_ids
    ]
    if coordinator.redpod:
        entities.extend(
            FourHeatPanelSensor(coordinator, entry.title, register)
            for register in PANEL_SENSORS
            if register != EXTRACTOR_TYPE or register not in sensor_ids
        )
    async_add_entities(entities)


PANEL_SENSORS = {
    COMBUSTION_TYPE: ("combustion_phase", "mdi:fire"),
    HEATING_FAN_OUTPUT_TYPE: ("room_fan_level", "mdi:fan"),
    EXTRACTOR_TYPE: ("extractor_speed", "mdi:fan"),
    PELLET_RECIPE: (RECIPES[PELLET_RECIPE], "mdi:grain"),
    AIR_RECIPE: (RECIPES[AIR_RECIPE], "mdi:weather-windy"),
}


class FourHeatPanelSensor(FourHeatEntity, SensorEntity):
    """Provide the additional panel readings and their original register values."""

    def __init__(self, coordinator, name, register):
        key, icon = PANEL_SENSORS[register]
        super().__init__(coordinator, name, key)
        self.register = register
        self._attr_icon = icon
        if register == COMBUSTION_TYPE:
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = PHASE_OPTIONS

    @property
    def native_value(self):
        data = self.coordinator.data or {}
        reading = data.get(self.register)
        if not reading:
            return None
        raw, marker = reading
        if self.register in RECIPES:
            return decode_recipe(raw) if marker == "B" else None
        if marker != "J":
            return None
        if self.register == COMBUSTION_TYPE:
            return combustion_phase(data)
        if self.register == HEATING_FAN_OUTPUT_TYPE:
            return FAN_LEVELS.get(raw)
        return raw

    @property
    def available(self):
        return super().available and self.native_value is not None

    @property
    def extra_state_attributes(self):
        reading = (self.coordinator.data or {}).get(self.register)
        if reading:
            return {ATTR_READING_ID: self.register, ATTR_NUM_VAL: reading[0]}
        return None


class FourHeatDevice(CoordinatorEntity, SensorEntity):
    """Representation of a 4Heat device."""

    def __init__(self, coordinator, sensor_type, name):
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._sensor, self._unit_of_measurement, self._icon = SENSOR_TYPES.get(
            sensor_type, (f"UN {sensor_type}", None, "mdi:help-circle-outline")
        )
        if coordinator.redpod and sensor_type in UNIDENTIFIED_REDPOD_REGISTERS:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        # Keep the original entity IDs and names. Reuse the panel translations
        # for the same operating phases on the existing combustion sensor.
        if coordinator.redpod and sensor_type == COMBUSTION_TYPE:
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_translation_key = "combustion_phase"
            self._attr_options = PHASE_OPTIONS
        if coordinator.redpod and sensor_type == HEATING_FAN_OUTPUT_TYPE:
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_translation_key = "heating_fan_output"
            self._attr_options = list(FAN_OUTPUT_STATES.values())
        self._name = name
        self.type = sensor_type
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
    def native_value(self):
        """Return the state of the device."""
        if self.type not in self.coordinator.data:
            return None  # Evita di inviare valori non validi

        try:
            raw_value, marker = self.coordinator.data[self.type]

            if self.coordinator.redpod:
                if self.type == ROOM_FAN_SETTING_TYPE and raw_value == 6:
                    return "Auto"
                if self.type == COMBUSTION_TYPE:
                    return combustion_phase(self.coordinator.data) if marker == "J" else None
                if self.type == HEATING_FAN_OUTPUT_TYPE:
                    return FAN_OUTPUT_STATES.get(raw_value) if marker == "J" else None

            # Controlla se il valore è None o non valido
            if raw_value is None:
                _LOGGER.warning(f"Valore nullo per il sensore {self.name}, non inviato.")
                return self._last_value  # Mantiene l'ultimo valore valido

            if isinstance(raw_value, (int, float)) and raw_value < 0 and self.type != COMBUSTION_TYPE:
                _LOGGER.warning(f"Valore negativo per {self.name}: {raw_value}, non inviato.")
                return self._last_value

            # Mappa il valore grezzo nei nomi, se necessario
            if self.type == MODE_TYPE:
                state = MODE_NAMES.get(raw_value, "Unknown_Mode_Name: " + str(raw_value))
            elif self.type == ERROR_TYPE:
                state = ERROR_NAMES.get(raw_value, "Unknown_Error_Name: " + str(raw_value))
            elif self.type == POWER_TYPE:
                state = POWER_NAMES.get(raw_value, "Unknown_Power_Name: " + str(raw_value))
            else:
                state = raw_value

            self._last_value = state  # Aggiorna solo se valido
            return state

        except (KeyError, TypeError, IndexError) as ex:
            _LOGGER.error(f"Errore durante la lettura dello stato di {self.name}: {ex}")
            return self._last_value  # Evita di inviare dati errati

    @property
    def available(self):
        """Show when a live fan output reading is missing."""
        return super().available and (
            self.type != HEATING_FAN_OUTPUT_TYPE or self.type in (self.coordinator.data or {})
        )



    @property
    def maker(self):
        """Maker information"""
        return self.coordinator.data[self.type][1]

    @property
    def native_unit_of_measurement(self):
        """Return the unit of measurement this sensor expresses itself in."""
        return self._unit_of_measurement

    @property
    def icon(self):
        """Return icon."""
        return self._icon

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
    def extra_state_attributes(self):
        reading = (self.coordinator.data or {}).get(self.type)
        if reading is None:
            return None
        attrs = {
            ATTR_MARKER: reading[1],
            ATTR_READING_ID: self.type,
            ATTR_STOVE_ID: self.coordinator.stove_id,
            ATTR_NUM_VAL: reading[0],
        }
        if self.type == ERROR_TYPE and reading[0]:
            attrs["display_code"] = f"Er{reading[0]:02d}"
        return attrs
