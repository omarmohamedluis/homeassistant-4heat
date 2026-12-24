"""TCP exchanges and validated writes for the 4Heat module."""

import json
import math
import socket
import time

from .const import SOCKET_BUFFER, SOCKET_TIMEOUT, TCP_PORT


class FourHeatProtocolError(Exception):
    """The module returned an invalid response or rejected a write."""


def read_query(*registers: str) -> bytes:
    """Create a single read-only SEC batch."""
    if any(len(r) != 6 or r[0] not in "ACI" or not r[1:].isascii() or not r[1:].isdigit()
           for r in registers):
        raise ValueError("Expected read requests with a five-digit ID")
    return json.dumps(
        ["SEC", str(len(registers)), *(f"{r}000000000000" for r in registers)],
        separators=(",", ":"),
    ).encode("ascii")


def exchange(
    host: str,
    query: bytes,
    *,
    timeout: float = SOCKET_TIMEOUT,
    connect_delay: float = 0,
) -> list[str]:
    """Exchange one complete JSON frame, including fragmented TCP replies."""
    with socket.create_connection((host, TCP_PORT), timeout=timeout) as sock:
        if connect_delay:
            time.sleep(connect_delay)
        sock.sendall(query)
        response = bytearray()
        while not response.rstrip().endswith(b"]"):
            chunk = sock.recv(SOCKET_BUFFER)
            if not chunk:
                break
            response.extend(chunk)
            if len(response) > 65536:
                raise FourHeatProtocolError("Response exceeds 64 KiB")

    try:
        items = json.loads(response)
    except (ValueError, UnicodeError) as err:
        raise FourHeatProtocolError("Invalid or incomplete response from 4Heat") from err
    if not isinstance(items, list) or not all(isinstance(item, str) for item in items):
        raise FourHeatProtocolError("Expected a list of strings from 4Heat")
    return items


def write_value(
    host: str, reading_id: str, value: float, *, connect_delay: float = 0
) -> None:
    """Write an unsigned integer and require the matching acknowledgement."""
    if (
        not isinstance(reading_id, str)
        or len(reading_id) != 5
        or not reading_id.isascii()
        or not reading_id.isdigit()
    ):
        raise ValueError("The reading ID must contain exactly five ASCII digits")
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not 0 <= value < 10**12
        or not math.isfinite(value)
        or value != int(value)
    ):
        raise ValueError("The value must be a non-negative integer of at most 12 digits")

    value = int(value)
    command = f'["SEC","1","B{reading_id}{value:012d}"]'.encode("ascii")
    items = exchange(host, command, connect_delay=connect_delay)
    if len(items) >= 3 and items[0] == "SEC":
        for item in items[2:]:
            if (
                len(item) == 18
                and item.startswith(f"A{reading_id}")
                and item[6:].isascii()
                and item[6:].isdigit()
                and int(item[6:]) == value
            ):
                return
    raise FourHeatProtocolError(f"4Heat did not acknowledge setting {reading_id} to {value}")
