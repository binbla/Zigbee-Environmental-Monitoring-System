from datetime import datetime, timedelta, timezone

import pytest

from zems.catalog_v1 import SEEDS
from zems.ingest import registry_entries
from zems.protocol import bridge_time, channel_number, read_payload, readings


@pytest.mark.parametrize(("endpoint", "channel"), [(1, 0), (32, 0), (33, 1), (224, 6)])
def test_channel(endpoint, channel):
    assert channel_number(endpoint) == channel


@pytest.mark.parametrize("endpoint", [0, 225, 256])
def test_reserved_endpoint(endpoint):
    with pytest.raises(ValueError):
        channel_number(endpoint)


@pytest.mark.parametrize("payload", [
    b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":Infinity}', b'{"a":', b'"\xff"',
    b" " * (1024 * 1024 + 1), b"[" * 1500 + b"]" * 1500,
])
def test_rejects_bad_json(payload):
    assert read_payload(payload) is None


def test_rejects_invalid_values_without_discarding_legal_readings():
    payload = {
        "temperature_ep1": -40, "humidity_ep224": 100, "temperature_ep33": True,
        "humidity_ep32": -1, "temperature_ep225": 1, "temperature_ep1a": 25,
        "temperature_ep44": float("inf"), "humidity_ep2": "55", "temperature_ep0": 22,
    }
    assert list(readings(payload, {row["key"]: row for row in SEEDS})) == [(1, "temperature", -40), (224, "humidity", 100)]


def test_bridge_time():
    now = datetime.now(timezone.utc)
    assert bridge_time(now.isoformat(), now) == now
    assert bridge_time(int(now.timestamp() * 1000), now).tzinfo is timezone.utc
    assert bridge_time(now.replace(tzinfo=None).isoformat(), now) is None
    assert bridge_time((now + timedelta(minutes=6)).isoformat(), now) is None
    assert bridge_time(True, now) is None


def test_invalid_registry_cannot_unregister_existing_inventory():
    assert registry_entries([]) is None
    assert registry_entries([{"friendly_name": "sensor"}]) is None
    device = {"friendly_name": "sensor", "ieee_address": "0x0000000000000001"}
    assert registry_entries([device, device]) is None
