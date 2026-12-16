import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import isfinite


IEEE = re.compile(r"0x[0-9a-f]{16}", re.IGNORECASE | re.ASCII)
FIELD = re.compile(r"([a-z][a-z0-9_]{0,23})_ep([1-9][0-9]{0,2})", re.ASCII)


@dataclass(frozen=True)
class Packet:
    topic: str
    payload: bytes
    received_at: datetime
    retained: bool = False
    qos: int = 0
    packet_id: int = 0
    duplicate: bool = False


def ieee_address(value):
    return value.lower() if isinstance(value, str) and IEEE.fullmatch(value) else None


def channel_number(endpoint):
    if not 1 <= endpoint <= 224:
        raise ValueError("endpoint outside ZEMS range")
    return (endpoint - 1) >> 5


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError("nonfinite JSON constant")


def _bounded_structure(value, depth=0):
    if depth > 20:
        return False
    if isinstance(value, dict):
        return all(_bounded_structure(item, depth + 1) for item in value.values())
    if isinstance(value, list):
        return all(_bounded_structure(item, depth + 1) for item in value)
    return True


def read_payload(payload):
    if not payload or len(payload) > 1024 * 1024:
        return None
    try:
        value = json.loads(payload.decode("utf-8"), object_pairs_hook=_unique_pairs, parse_constant=_invalid_constant)
        if isinstance(value, (dict, list)) and _bounded_structure(value):
            return value
    except (ValueError, RecursionError):
        return None


def text_value(value, limit=120):
    if isinstance(value, str) and 0 < len(value) <= limit and value.isprintable():
        return value
    return None


def number(value, lower, upper):
    return type(value) in (float, int) and lower <= value <= upper and isfinite(value)


def readings(payload, catalog):
    for key, value in payload.items():
        match = FIELD.fullmatch(key)
        if match:
            kind, endpoint_text = match.groups()
            endpoint = int(endpoint_text)
            definition = catalog.get(kind)
            if definition and endpoint <= 224 and number(value, definition["minimum"], definition["maximum"]):
                yield endpoint, kind, value


def bridge_time(value, received_at):
    try:
        if type(value) is int and 0 < value < 32_503_680_000_000:
            parsed = datetime.fromtimestamp(value / 1000, tz=timezone.utc)
        elif isinstance(value, str):
            parsed = datetime.fromisoformat(value)
        else:
            return None
        if parsed.tzinfo is None or parsed > received_at + timedelta(minutes=5) or parsed.year < 2000:
            return None
        return parsed
    except (ValueError, OverflowError, OSError):
        return None
