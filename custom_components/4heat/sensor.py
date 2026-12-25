"""Generic 4Heat readings and the four-button RedPod profile."""

import logging

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import (
    CONF_MONITORED_CONDITIONS,
    EntityCategory,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    ATTR_MARKER,
    ATTR_NUM_VAL,
    ATTR_READING_ID,
    ATTR_STOVE_ID,
    COMBUSTION_TYPE,
    DATA_COORDINATOR,
    DOMAIN,
    ERROR_NAMES,
    ERROR_TYPE,
    EXHAUST_TEMPERATURE_TYPE,
    EXTRACTOR_REFERENCE_TYPE,
    EXTRACTOR_TYPE,
    HEATING_FAN_OUTPUT_TYPE,
    LEVEL_SETTINGS,
    MODE_NAMES,
    MODE_TYPE,
    POWER_NAMES,
    POWER_TYPE,
    RECIPES,
    REDPOD_FAN_READINGS,
    ROOM_FAN_SETTING_TYPE,
    ROOM_TARGET_READ_TYPE,
    ROOM_TARGET_WRITE_TYPE,
    SENSOR_TYPES,
)
from .coordinator import FourHeatDataUpdateCoordinator
from .entity import FourHeatEntity
from .redpod import (
    ERROR_STATES,
    FAN_LEVELS,
    OPERATING_STATES,
    combustion_level,
    setting_value,
)

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, entry, async_add_entities):
    """Set up the requested profile without duplicate register sensors."""
    coordinator: FourHeatDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id][
        DATA_COORDINATOR
    ]
    sensor_ids = dict.fromkeys(
        item[1:6] for item in entry.data[CONF_MONITORED_CONDITIONS] if len(item) > 5
    )
    if coordinator.redpod:
        # Keep a single source per setting. The number and select platforms
        # report the corresponding readbacks, including the signed recipes.
        registers = set(sensor_ids) | set(coordinator.data or {})
        registers.update(REDPOD_FAN_READINGS)
        registers.difference_update(LEVEL_SETTINGS)
        registers.difference_update((ROOM_TARGET_READ_TYPE, ROOM_TARGET_WRITE_TYPE))
        registers.difference_update(RECIPES)
        async_add_entities(
            FourHeatPanelSensor(coordinator, entry.title, register)
            for register in sorted(registers)
        )
        return

    if ROOM_FAN_SETTING_TYPE in coordinator.data or HEATING_FAN_OUTPUT_TYPE in coordinator.data:
        sensor_ids[HEATING_FAN_OUTPUT_TYPE] = None
    async_add_entities(
        FourHeatDevice(coordinator, sensor_id, entry.title) for sensor_id in sensor_ids
    )


# Register, translation key and origin of the displayed value. On this board
# neither the air flow unit nor the scale of the extractor is confirmed.
PANEL_SENSORS = {
    MODE_TYPE: ("operating_state", "decoded"),
    ERROR_TYPE: ("error", "decoded"),
    EXHAUST_TEMPERATURE_TYPE: ("exhaust_temperature", "direct"),
    "30006": ("room_temperature", "direct"),
    COMBUSTION_TYPE: ("combustion_power", "calculated"),
    HEATING_FAN_OUTPUT_TYPE: ("room_fan_level", "estimated"),
    EXTRACTOR_REFERENCE_TYPE: ("extractor_reference", "direct"),
    EXTRACTOR_TYPE: ("extractor_speed", "direct"),
}
PANEL_DIAGNOSTICS = {
    "20118": ("service_counter", "direct"),
    "20119": ("service_remaining", "direct"),
    "30026": ("airflow", "direct"),
    "20614": ("ducted_fan", "direct"),
}
PANEL_ENUMS = {
    MODE_TYPE: [*dict.fromkeys(OPERATING_STATES.values()), "other"],
    ERROR_TYPE: [*ERROR_STATES.values(), "other"],
}
# The frontend can graph unitless measurements without inventing units.
PANEL_MEASUREMENTS = {
    EXHAUST_TEMPERATURE_TYPE, "30006", COMBUSTION_TYPE, *REDPOD_FAN_READINGS, "30026",
}


class FourHeatPanelSensor(FourHeatEntity, SensorEntity):
    """Report one value per register on a four-button RedPod."""

    def __init__(self, coordinator, name, register):
        description = PANEL_SENSORS.get(register) or PANEL_DIAGNOSTICS.get(register)
        key, self.source = description or (f"raw_{register}", "unknown")
        super().__init__(coordinator, name, key)
        self.register = register
        if register not in PANEL_SENSORS:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        if not description:
            self._attr_name = f"UN {register}"
            self._attr_translation_key = None
            self._attr_entity_registry_visible_default = False
            self._attr_icon = "mdi:help-circle-outline"
        else:
            self._attr_icon = SENSOR_TYPES[register][2]
        if register in PANEL_MEASUREMENTS:
            self._attr_state_class = SensorStateClass.MEASUREMENT
        if register in PANEL_ENUMS:
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = PANEL_ENUMS[register]
        elif register in (EXHAUST_TEMPERATURE_TYPE, "30006"):
            self._attr_device_class = SensorDeviceClass.TEMPERATURE
            self._attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
        elif register == "20119":
            self._attr_native_unit_of_measurement = UnitOfTime.HOURS

    @property
    def native_value(self):
        data = self.coordinator.data or {}
        reading = data.get(self.register)
        if not reading:
            return None
        raw, marker = reading
        if marker != "J" and (
            self.register in PANEL_ENUMS or self.register in PANEL_MEASUREMENTS
        ):
            return None
        if self.register == MODE_TYPE:
            return OPERATING_STATES.get(raw, "other")
        if self.register == ERROR_TYPE:
            return ERROR_STATES.get(raw, "other")
        if self.register == COMBUSTION_TYPE:
            return combustion_level(data.get(MODE_TYPE), raw)
        if self.register == HEATING_FAN_OUTPUT_TYPE:
            return FAN_LEVELS.get(raw)
        return raw

    @property
    def available(self):
        return super().available and self.register in (self.coordinator.data or {})

    @property
    def extra_state_attributes(self):
        attrs = self.reading_attributes(self.register, self.source)
        if not attrs:
            return None
        if self.register == MODE_TYPE:
            # Keep the panel's four settings together on the state sensor.
            for register, key in (LEVEL_SETTINGS | RECIPES).items():
                attrs[key] = setting_value(self.coordinator.data, register)
        if self.register == ERROR_TYPE and attrs[ATTR_NUM_VAL]:
            attrs["display_code"] = f"Er{attrs[ATTR_NUM_VAL]:02d}"
        if self.register == COMBUSTION_TYPE:
            attrs["mode_code"] = self.coordinator.data.get(MODE_TYPE, [None])[0]
        return attrs


class FourHeatDevice(CoordinatorEntity, SensorEntity):
    """Representation of a 4Heat device."""

    def __init__(self, coordinator, sensor_type, name):
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._sensor, self._unit_of_measurement, self._icon = SENSOR_TYPES.get(
            sensor_type, (f"UN {sensor_type}", None, "mdi:help-circle-outline")
        )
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
            raw_value = self.coordinator.data[self.type][0]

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
