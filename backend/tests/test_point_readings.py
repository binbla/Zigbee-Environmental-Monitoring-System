import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.encoders import jsonable_encoder
from zems.web.queries import point_readings as q


@pytest.fixture
def data(monkeypatch):
    now = datetime.now(timezone.utc)
    room = {"revision": 7, "layout": {"room": {"name": "Test space"}, "probes": [
        {"id": "a", "name": "Alpha", "channel_id": 1, "x": 1, "y": 2, "z": 1},
        {"id": "b", "name": "Beta", "channel_id": 2, "x": 1, "y": 2, "z": 1},
        {"id": "c", "name": "Empty", "channel_id": None, "x": 1, "y": 2, "z": 1},
    ]}}
    def device(channel, value, age):
        return {"status": "online", "channels": [{"id": channel, "sensors": [{
            "retired_at": None, "metrics": [{"primary": True, "measurement_type": "pressure", "unit": "Pa",
              "value": value, "quality": "reported", "observed_at": now - timedelta(seconds=age), "received_at": now}]}]}]}
    snap = {"generated_at": now, "metric_stale_seconds": 60, "devices": [device(1, 5, 0), device(2, 9, 61)]}
    monkeypatch.setattr(q, 'load_room', lambda _: room)
    monkeypatch.setattr(q, 'snapshot', lambda *_: snap)
    monkeypatch.setattr(q, '_point_metric_keys', lambda _, channels: {c: ['pressure'] for c in channels})
    monkeypatch.setattr(q, '_catalog', lambda _: {"pressure": {"key": "pressure", "unit": "Pa"}})
    return room


def test_catalog_pagination(data):
    result = q.list_points(None, None, name='a', limit=1)
    assert result['total'] == 2 and result['points'][0]['id'] == 'a'
    assert result['truncated'] and result['revision'] == 7
    json.dumps(jsonable_encoder(result))


def test_readings_count_before_limit_and_stale(data):
    result = q.point_readings(None, None, metric='pressure', order='highest', limit=1)
    assert result['selected_total'] == 2 and result['valid_total'] == 1
    assert result['excluded_counts'] == {'stale': 1}
    assert result['points'][0]['id'] == 'a' and result['truncated']
    json.dumps(jsonable_encoder(result))


def test_explicit_unbound_and_errors(data):
    result = q.point_readings(None, None, probe_ids=['c'], metric='pressure')
    assert result['points'][0]['reason'] == 'unbound'
    with pytest.raises(ValueError):
        q.point_readings(None, None, probe_ids=['missing'], metric='pressure')
    with pytest.raises(ValueError):
        q.point_readings(None, None, metric='bad')
