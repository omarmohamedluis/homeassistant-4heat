"""Interpret the user menu and operating data of the four-button RedPod."""

from .const import (
    COMBUSTION_TYPE,
    ERROR_TYPE,
    LEVEL_SETTINGS,
    MODE_TYPE,
    RECIPES,
)

# Output plateaus observed on the P0147. This is not a tachometer.
FAN_LEVELS = {0: 0, 112: 1, 132: 2, 153: 3, 171: 4, 190: 5}
FAN_OUTPUT_STATES = {
    raw: f"level_{level}" if level else "off" for raw, level in FAN_LEVELS.items()
}
PHASES = {
    0: "off", 1: "check_up", 2: "ignition", 3: "stabilization",
    4: "ignition", 6: "modulation", 7: "extinguishing", 8: "safety",
    9: "blocked", 10: "recover_ignition", 11: "standby",
    **dict.fromkeys(range(30, 35), "ignition"),
}
PHASE_OPTIONS = list(dict.fromkeys(PHASES.values())) + [f"p{i}" for i in range(1, 6)]


def combustion_phase(data):
    """Only treat 30011 as a level in Run. 110 can also occur in Block."""
    mode = data.get(MODE_TYPE, [None])[0]
    if mode in (5, 13):
        power = data.get(COMBUSTION_TYPE, [None])[0]
        return f"p{power}" if power in range(1, 6) else None
    return PHASES.get(mode)


def decode_recipe(raw):
    """The P0147 reports negative menu steps as unsigned 16-bit integers."""
    if raw in range(8):
        return raw
    if raw in range(65529, 65536):
        return raw - 65536
    return None


def encode_recipe(value):
    """Encode only signed whole steps within the four-button menu limits."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value not in range(-7, 8):
        raise ValueError("Recipes require a whole number between -7 and 7")
    return int(value) % 65536


def can_change_setting(data, register):
    """Require a complete, fault-free snapshot and a recognized writable value."""
    reading = data.get(register)
    if not reading or reading[1] != "B" or data.get(ERROR_TYPE) != [0, "J"]:
        return False
    if register in RECIPES:
        return data.get(MODE_TYPE) == [0, "J"] and decode_recipe(reading[0]) is not None
    if register in LEVEL_SETTINGS:
        mode = data.get(MODE_TYPE)
        return bool(
            mode and mode[1] == "J" and mode[0] in (0, 5, 6, 11, 13)
            and reading[0] in range(1, 7)
        )
    return False
