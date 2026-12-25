"""Interpret the user menu and operating data of the four-button RedPod."""

from dataclasses import dataclass

from .const import (
    EXHAUST_TEMPERATURE_TYPE,
    EXTRACTOR_TYPE,
    HEATING_FAN_OUTPUT_TYPE,
    LEVEL_OPTIONS,
    LEVEL_SETTINGS,
    MODE_TYPE,
    RECIPES,
)

IDLE_SECONDS = 60
ACTIVE_SECONDS = 10
FAST_SECONDS = 2
FAST_ABOVE_C = 210

# Output plateaus observed on the P0147. This is not a tachometer.
FAN_LEVELS = {0: 0, 112: 1, 132: 2, 153: 3, 171: 4, 190: 5}
OPERATING_STATES = {
    0: "off", 1: "check_up", 2: "ignition", 3: "stabilization",
    4: "ignition", 5: "run", 6: "modulation", 7: "extinguishing", 8: "safety",
    9: "blocked", 10: "recover_ignition", 11: "standby", 13: "run_m",
    **dict.fromkeys(range(30, 35), "ignition"),
}
# Mod. 845-G, section 16. Preserve unlisted codes in the raw attributes.
ERROR_STATES = {
    0: "none",
    **{code: f"er{code:02d}" for code in (1, 2, 3, 5, 7, 8, 12, 15, 16, 39, 44)},
}


@dataclass
class RedPodPolling:
    """Track deadlines for one stove using the monotonic clock."""

    starting_until: float = 0
    fast_retry_at: float = 0
    full_due: float = 0
    next_start: float = 0

    def interval(self, data, now):
        """Only slow down after shutdown, even if the power switch is off."""
        mode = data.get(MODE_TYPE)
        if mode and mode[1] == "J" and mode[0] != 0:
            self.starting_until = 0
        if mode == [0, "J"] and now >= self.starting_until:
            return IDLE_SECONDS

        exhaust = data.get(EXHAUST_TEMPERATURE_TYPE)
        if exhaust and exhaust[1] == "J" and exhaust[0] > FAST_ABOVE_C:
            return FAST_SECONDS if now >= self.fast_retry_at else ACTIVE_SECONDS

        # A latched alarm can leave the display in Block after cooling ends.
        if (
            mode == [9, "J"]
            and data.get(EXTRACTOR_TYPE) == [0, "J"]
            and data.get(HEATING_FAN_OUTPUT_TYPE) == [0, "J"]
        ):
            return IDLE_SECONDS
        return ACTIVE_SECONDS

    def schedule(self, data, started, finished, *, fast):
        """Keep full snapshots on a ten-second cadence during faster sampling."""
        interval = self.interval(data, finished)
        if interval == FAST_SECONDS:
            if not fast:
                self.full_due = started + ACTIVE_SECONDS
        else:
            if fast:
                # Refresh the remaining registers before settling into a slower cycle.
                interval = min(interval, self.full_due - started)
            self.full_due = 0

        # HA schedules its next refresh after the current read completes.
        # Leave a gap after an overrun instead of queuing catch-up requests.
        self.next_start = max(started + interval, finished + 0.25)
        return self.next_start - finished


def combustion_level(mode, raw):
    """Plot zero only for explicit OFF, and real levels only during Run."""
    if not mode or mode[1] != "J":
        return None
    if mode[0] == 0:
        return 0
    if mode[0] in (5, 13) and raw in range(1, 6):
        return raw
    # Codes such as 110 and 120 have no numeric power level.
    return None


def setting_value(data, register):
    """Decode a recognized recipe or level reported with a writable marker."""
    reading = data.get(register)
    if not reading or reading[1] != "B":
        return None
    if register in RECIPES:
        return decode_recipe(reading[0])
    if register in LEVEL_SETTINGS and reading[0] in range(1, 7):
        return LEVEL_OPTIONS[reading[0] - 1]
    return None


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
