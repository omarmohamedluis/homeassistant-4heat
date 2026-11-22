"""Read-only diagnostics for the local 4Heat module."""

import asyncio
import json
import re
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DATA_COORDINATOR, DATA_QUERY, DOMAIN
from .protocol import FourHeatProtocolError

_DIAGNOSTIC_REGISTERS = (
    "C10000",  # Board product code.
    "A20493",  # Read the writable room set point.
    "I30003",
    "I30004",
    "I30007",
    "I30008",  # Combustion fan reference.
    "I30009",
    "I30025",  # Actual combustion fan speed when equipped with a tachometer.
    "I40007",
    "I40016",
    "I50001",
    "I50010",
)
_DIAGNOSTIC_QUERY = json.dumps(
    ["SEC", str(len(_DIAGNOSTIC_REGISTERS))]
    + [f"{register}000000000000" for register in _DIAGNOSTIC_REGISTERS],
    separators=(",", ":"),
).encode("ascii")
_SCHEDULE_QUERY = b'["CCG","0"]'
_READING = re.compile(r"([BJ])([0-9]{5})(-?[0-9]{1,12})", re.ASCII)
_PRODUCT_CODE = re.compile(r"D10000([A-Za-z][A-Za-z0-9_-]{4,19})", re.ASCII)


def _readings(items: list[str]) -> list[dict[str, str | int]]:
    """Keep numeric readings in order, including repeated register IDs."""
    readings = []
    for item in items:
        if match := _READING.fullmatch(item):
            marker, reading_id, value = match.groups()
            readings.append({"register": reading_id, "marker": marker, "value": int(value)})
    return readings


def _schedule_summary(frame: list[str]) -> dict[str, str | int] | None:
    """Report the schedule format and mode without exporting household times."""
    if len(frame) == 73 and frame[0] in ("CCG", "CCS") and frame[1] == "71":
        result: dict[str, str | int] = {"format": frame[0]}
        if frame[2] in ("0", "1", "2", "3"):
            result["mode"] = int(frame[2])
        return result
    if len(frame) >= 3 and frame[0] == "H24":
        return {"format": "H24"}
    return None


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return a fresh register snapshot and optional reads for diagnosis."""
    runtime = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if runtime is None:
        return {"status": "not_loaded"}

    coordinator = runtime[DATA_COORDINATOR]
    report: dict[str, Any] = {"errors": {}}
    errors = report["errors"]
    queries = (
        ("snapshot", DATA_QUERY, ("SEL", "SEC")),
        ("additional_registers", _DIAGNOSTIC_QUERY, ("SEC",)),
        ("schedule", _SCHEDULE_QUERY, ("CCG", "CCS", "H24")),
    )
    for index, (section, query, headers) in enumerate(queries):
        if index:
            # Give the module a chance to close its previous TCP session.
            await asyncio.sleep(1)
        try:
            frame = await coordinator.async_read_diagnostic_frame(query)
        except TimeoutError:
            errors[section] = "timeout"
            continue
        except OSError:
            errors[section] = "connection_failed"
            continue
        except FourHeatProtocolError:
            errors[section] = "invalid_frame"
            continue

        if len(frame) < 3 or frame[0] not in headers:
            errors[section] = "unexpected_reply"
            continue

        if section == "schedule":
            if summary := _schedule_summary(frame):
                report[section] = summary
            else:
                errors[section] = "unexpected_reply"
            continue

        report[section] = _readings(frame[2:])
        if section == "additional_registers":
            for item in frame[2:]:
                if match := _PRODUCT_CODE.fullmatch(item):
                    report["board_product_code"] = match[1]
                    break

    return report
