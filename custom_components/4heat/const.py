"""Constants for the 4Heat integration."""
from datetime import timedelta

from homeassistant.const import (
    UnitOfPressure,
    UnitOfTemperature,
    UnitOfTime,
    UnitOfVolumeFlowRate,
)

DOMAIN = "4heat"

ATTR_STOVE_ID = "stove_id"
ATTR_READING_ID = "reading_id"
ATTR_MARKER = "marker"
ATTR_NUM_VAL = "num_val"

DATA_QUERY = b'["SEL","0"]'
ERROR_QUERY = b'["SEC","3","I30001000000000000","I30002000000000000","I30017000000000000"]'
UNBLOCK_CMD = b'["SEC","1","J30255000000000001"]' # Unblock
OFF_CMD = b'["SEC","1","J30254000000000001"]' # OFF
ON_CMD = b'["SEC","1","J30253000000000001"]' # ON

OFF_CMD_OLD = b'["SEC","1","1"]' # OFF
ON_CMD_OLD = b'["SEC","1","0"]' # ON

MODES = [[ON_CMD, OFF_CMD, UNBLOCK_CMD], [ON_CMD_OLD, OFF_CMD_OLD, None]]
CONF_MODE = 'mode'
CONF_REDPOD = "redpod_four_button"
CMD_MODE_OPTIONS = ['Full set (default)', 'Limited set']

RESULT_VALS = 'SEC'
RESULT_ERROR = 'ERR'

TCP_PORT = 80

SOCKET_BUFFER = 1024
SOCKET_TIMEOUT = 10

DATA_COORDINATOR = "corrdinator"

MIN_TIME_BETWEEN_UPDATES = timedelta(seconds=50)

MODE_TYPE = "30001"
ERROR_TYPE = "30002"
POWER_TYPE = "20364"
COMBUSTION_TYPE = "30011"
ROOM_FAN_SETTING_TYPE = "20575"
EXTRACTOR_REFERENCE_TYPE = "30008"
HEATING_FAN_OUTPUT_TYPE = "30009"
EXTRACTOR_TYPE = "30025"
REDPOD_FAN_READINGS = (EXTRACTOR_REFERENCE_TYPE, HEATING_FAN_OUTPUT_TYPE, EXTRACTOR_TYPE)
PELLET_RECIPE = "20189"
AIR_RECIPE = "20185"
RECIPES = {PELLET_RECIPE: "pellet_recipe", AIR_RECIPE: "air_recipe"}
LEVEL_SETTINGS = {POWER_TYPE: "combustion_setting", ROOM_FAN_SETTING_TYPE: "room_fan"}
LEVEL_OPTIONS = ("1", "2", "3", "4", "5", "auto")
UNIDENTIFIED_REDPOD_REGISTERS = {"20369", "20570", "30046", "30139", "30142", "30143"}
HEATING_FAN_OUTPUT_QUERY = b'["SEC","1","I30009000000000000"]'
ROOM_TARGET_READ_TYPE = "30138"
ROOM_TARGET_WRITE_TYPE = "20493"

# UI limits, not inferred from the still-unknown 30142/30143 registers.
MIN_ROOM_TARGET_TEMPERATURE = 5
MAX_ROOM_TARGET_TEMPERATURE = 40

SENSOR_TYPES = {
    MODE_TYPE: ["State", None, "mdi:stove"],
    ERROR_TYPE: ["Error", None, "mdi:alert-circle-outline"],
    "30003": ["Timer", None, ""],
    "30004": ["Ignition", None, ""],
    "30005": ["Exhaust temperature", UnitOfTemperature.CELSIUS, "mdi:thermometer-high"],
    "30006": ["Room temperature", UnitOfTemperature.CELSIUS, "mdi:thermometer"],
    "30007": ["Inputs", None, ""],
    EXTRACTOR_REFERENCE_TYPE: ["Combustion fan", None, "mdi:fan-chevron-up"],
    HEATING_FAN_OUTPUT_TYPE: ["Heating fan output", None, "mdi:fan"],
    COMBUSTION_TYPE: ["Combustion power", None, "mdi:fire"],
    "30012": ["Puffer temperature", UnitOfTemperature.CELSIUS, ""],
    "30015": ["UN 30015", None, ""],
    "30017": ["Boiler water", UnitOfTemperature.CELSIUS, ""],
    "30020": ["Water pressure", UnitOfPressure.MBAR, ""],
    EXTRACTOR_TYPE: ["Comb.FanRealSpeed", None, "mdi:fan"],
    "30026": ["Airstream", UnitOfVolumeFlowRate.CUBIC_METERS_PER_HOUR, "mdi:weather-windy"],
    "30033": ["Exhaust depression", UnitOfPressure.PA, ""],
    "30040": ["UN 30040", None, ""],
    "30044": ["UN 30044", None, ""],
    "30084": ["Water pump", None, ""],
    "40007": ["UN 40007", None, ""],
    "20005": ["Min Range of Boiler Thermostat", None, ""],
    "20006": ["Max Range of Boiler Thermostat", None, ""],
    "20180": ["Boiler target", UnitOfTemperature.CELSIUS, ""],
    "20199": ["Boiler target", UnitOfTemperature.CELSIUS, ""],
    "20205": ["Minimum Range of Boiler", UnitOfTemperature.CELSIUS, ""],
    "20206": ["Maximum Range of Boiler", UnitOfTemperature.CELSIUS, ""],
    "20211": ["UN 20211", None, ""],
    "20225": ["UN 20225", None, ""],
    POWER_TYPE: ["Power Setting", None, "mdi:fire-circle"],
    "20381": ["UN 20381", None, ""],
    "20365": ["UN 20365", None, ""],
    "20366": ["UN 20366", None, ""],
    "20369": ["UN 20369", None, "mdi:help-circle-outline"],
    "20374": ["UN 20374", None, ""],
    "20385": ["UN 20385", None, ""],
    "20375": ["UN 20375", None, ""],
    ROOM_FAN_SETTING_TYPE: ["Room fan setting", None, "mdi:fan"],
    "20614": ["Ducted fan setting", None, "mdi:fan"],

    "20363": ["UN 20363", None, ""],
    # St is a service counter; do not interpret zero as an active service alarm.
    "20118": ["Service counter", None, "mdi:wrench-clock"],
    # Confirmed as hours remaining on the RedPod P0147, not exhaust fan RPM.
    "20119": ["Service time remaining", UnitOfTime.HOURS, "mdi:wrench-clock"],
    "30022": ["UN 30022", None, ""],
    "30059": ["UN 30059", None, ""],
    "30039": ["UN 30039", None, ""],
    "20384": ["UN 20384", None, ""],
    "20131": ["UN 20131", None, ""],
    "20290": ["UN 20290", None, ""],
    "20230": ["UN 20230", None, ""],
    "20178": ["UN 20178", None, ""],
    "20179": ["UN 20179", None, ""],

    ROOM_TARGET_WRITE_TYPE: ["Room temperature set point", UnitOfTemperature.CELSIUS, "mdi:thermostat"],
    ROOM_TARGET_READ_TYPE: ["Room target temperature", UnitOfTemperature.CELSIUS, "mdi:thermostat"],
    "20570": ["UN 20570", None, "mdi:help-circle-outline"],
    "20801": ["Heating power", None, ""],
    "20803": ["UN 20803", None, ""],
    "20813": ["UN 20813", None, ""],
    "21700": ["Room termostat", UnitOfTemperature.CELSIUS, ""],
    "40016": ["Outputs", None, ""],
    "50001": ["Auger on", None, ""],
}

MODE_NAMES = {
    0: "OFF",
    1: "Check Up",
    2: "Ignition",
    3: "Stabilization",
    4: "Ignition",
    5: "Run",
    6: "Modulation",
    7: "Extinguishing",
    8: "Safety",
    9: "Block",
    10: "RecoverIgnition",
    11: "Standby",
    13: "Run M",
    30: "Ignition",
    31: "Ignition",
    32: "Ignition",
    33: "Ignition",
    34: "Ignition",
}

ERROR_NAMES = {
    0: "No",
    1: "Safety Thermostat HV1: signalled also in case of Stove OFF",
    2: "Safety PressureSwitch HV2: signalled with Combustion Fan ON",
    3: "Extinguishing for Exhausting Temperature lowering",
    4: "Extinguishing for water over Temperature",
    5: "Extinguishing for Exhausting over Temperature",
    6: "unknown",
    7: "Encoder Error: No Encoder Signal (in case of P25=1 or 2)",
    8: "Encoder Error: Combustion Fan regulation failed (in case of P25=1 or 2)",
    9: "Low pressure in to the Boiler",
    10: "High pressure in to the Boiler Error",
    11: "DAY and TIME not correct due to prolonged absence of Power Supply",
    12: "Failed Ignition",
    13: "Ignition",
    14: "Ignition",
    15: "Lack of Voltage Supply",
    16: "Ignition",
    17: "Ignition",
    18: "Lack of Voltage Supply",
    44: "Error door",
}

POWER_NAMES = {
    1: "P1",
    2: "P2",
    3: "P3",
    4: "P4",
    5: "P5",
    6: "Auto",  # RedPod P0147: five manual power levels, then automatic.
    7: "Auto",  # Retain the automatic label reported by legacy controllers.
}
