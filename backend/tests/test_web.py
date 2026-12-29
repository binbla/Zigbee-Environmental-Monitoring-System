from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from zems import models as m
from zems.config import Settings, WebOptions
from zems.web.app import create_app
from zems.web.auth import hasher
from zems.web.queries import history

from test_ingest import ALIAS, Input, inventory


ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "isolated-test-account-password"


@pytest.fixture
def console(database, tmp_path):
    with database.begin() as connection:
        connection.execute(m.users.insert(), [
            {"username": "admin", "role": "admin", "password_hash": hasher.hash(PASSWORD)},
            {"username": "viewer", "role": "viewer", "password_hash": hasher.hash(PASSWORD)},
        ])
    source = Input(database)
    source.send("bridge/state", {"state": "online"})
    source.send("bridge/devices", inventory())
    source.send(ALIAS, {"temperature_ep1": 24.5, "humidity_ep1": 51})
    settings = Settings(database_url="postgresql+psycopg:///zems_test", web_origin=None, secure_cookie=False, retention_days=7)
    app = create_app(settings, engine=database, dist=tmp_path, preferences_path=tmp_path / "web.json")
    with TestClient(app) as client:
        yield client


def login(client, username):
    return client.post("/api/v1/auth/login", json={"username": username, "password": PASSWORD}, headers=ORIGIN)


def test_authenticated_routes_and_session_revocation(console):
    assert console.get("/api/v1/snapshot").status_code == 401
    with pytest.raises(WebSocketDisconnect):
        with console.websocket_connect("/api/v1/live", headers=ORIGIN):
            pytest.fail("anonymous realtime connection was accepted")
    assert console.post("/api/v1/auth/login", json={"username": "admin", "password": PASSWORD}).status_code == 403
    response = login(console, "admin")
    assert response.status_code == 200
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "SameSite=strict" in response.headers["set-cookie"]
    data = console.get("/api/v1/snapshot").json()
    assert data["totals"]["online"] == 1
    assert data["ambient"] == {"temperature": 24.5, "humidity": 51.0}
    assert data["devices"][0]["channels"][0]["sensors"][0]["metrics"][0]["value"] == 24.5
    with console.websocket_connect("/api/v1/live", headers=ORIGIN) as socket:
        assert socket.receive_json()["data"]["totals"]["online"] == 1
    assert console.post("/api/v1/auth/logout", headers=ORIGIN).status_code == 200
    assert console.get("/api/v1/auth/me").status_code == 401


def test_history_bounds_statistics_and_permissions(console):
    assert login(console, "viewer").is_success
    query = console.get("/api/v1/history", params={"period": "15m", "statistics": "true"})
    assert query.is_success
    series = {row["measurement_type"]: row for row in query.json()["series"]}
    assert series["temperature"]["stats"]["median"] == 24.5
    assert series["temperature"]["stats"]["missing_rate"] is None
    assert series["humidity"]["points"][0][-1] == 1
    channel_id = series["temperature"]["channel_id"]
    average = console.get("/api/v1/history", params={"average_only": "true", "average_channel_ids": [channel_id]})
    assert average.is_success and average.json()["series"] == []
    assert {row["measurement_type"]: row["points"][0][1:] for row in average.json()["averages"]} == {
        "temperature": [24.5, 1], "humidity": [51.0, 1],
    }
    assert console.get("/api/v1/history", params={"average_channel_ids": [0]}).status_code == 422
    now = datetime.now(timezone.utc)
    too_old = console.get("/api/v1/history", params={
        "start": (now - timedelta(days=8)).isoformat(), "end": (now - timedelta(days=7, hours=1)).isoformat(),
    })
    assert too_old.status_code == 422
    device = console.get("/api/v1/snapshot").json()["devices"][0]
    path = "/api/v1/resources/devices/" + str(device["id"])
    assert console.patch(path, json={"name": "Equipment Room"}, headers=ORIGIN).status_code == 403
    assert login(console, "admin").is_success
    assert console.patch(path, json={"name": "Equipment Room"}).status_code == 403
    assert console.patch(path, json={"name": " Equipment Room "}, headers=ORIGIN).json()["name"] == "Equipment Room"
    assert console.get("/api/v1/snapshot").json()["devices"][0]["name"] == "Equipment Room"


def test_missing_rate_uses_distinct_verified_report_slots(database):
    source = Input(database, "reported")
    source.send("bridge/info", {"config": {"advanced": {"cache_state": False}}})
    source.send("bridge/devices", inventory())
    for second in (1, 2, 4):
        source.send(ALIAS, {"temperature_ep1": 24.5, "last_seen": (source.now + timedelta(seconds=second)).isoformat()}, second=second)
    with database.connect() as connection:
        result = history(connection, source.now, source.now + timedelta(seconds=12), 3, statistics=True)
    temperature = next(row for row in result["series"] if row["measurement_type"] == "temperature")
    assert temperature["stats"]["count"] == 3
    assert temperature["stats"]["missing_rate"] == 0.5
    source.send(ALIAS, {"temperature_ep1": 24.5}, second=7)
    with database.connect() as connection:
        result = history(connection, source.now, source.now + timedelta(seconds=12), 3, statistics=True)
    temperature = next(row for row in result["series"] if row["measurement_type"] == "temperature")
    assert temperature["stats"]["count"] == 4
    assert temperature["stats"]["missing_rate"] is None


def test_room_layout_binds_monitoring_points_and_validates_geometry(console):
    assert console.get("/api/v1/room").status_code == 401
    assert login(console, "viewer").is_success
    default = console.get("/api/v1/room").json()
    assert default["revision"] == 0
    # Exercise bindings independently of the installed room template.
    default["layout"]["probes"] = [
        dict(id=f"test-{i}", name=f"Point {i}", x=0, y=0, z=0, channel_id=None)
        for i in range(2)
    ]
    device = console.get("/api/v1/snapshot").json()["devices"][0]
    endpoint = device["channels"][0]["sensors"][0]
    assert len(endpoint["metrics"]) == 2
    probes = default["layout"]["probes"]
    probes[0]["channel_id"] = device["channels"][0]["id"]
    assert console.put("/api/v1/room", json=default, headers=ORIGIN).status_code == 403
    assert login(console, "admin").is_success
    assert console.put("/api/v1/room", json=default).status_code == 403
    probes[0]["z"] = default["layout"]["room"]["height"] + 0.1
    assert console.put("/api/v1/room", json=default, headers=ORIGIN).status_code == 422
    probes[0]["z"] = default["layout"]["room"]["height"] / 2
    probes[1]["channel_id"] = probes[0]["channel_id"]
    assert console.put("/api/v1/room", json=default, headers=ORIGIN).status_code == 422
    probes[1]["channel_id"] = 99999
    assert console.put("/api/v1/room", json=default, headers=ORIGIN).status_code == 422
    probes[1]["channel_id"] = None
    saved = console.put("/api/v1/room", json=default, headers=ORIGIN)
    assert saved.is_success
    assert saved.json()["layout"]["probes"][0]["channel_id"] == device["channels"][0]["id"]
    assert console.get("/api/v1/snapshot").json()["room_revision"] == 1
    assert console.get("/api/v1/room").json() == saved.json()
    assert console.put("/api/v1/room", json=default, headers=ORIGIN).status_code == 409


def test_point_source_and_legacy_binding(console, database):
    assert login(console, "admin").is_success
    catalog = inventory()
    catalog[0]["endpoints"]["2"] = catalog[0]["endpoints"]["1"]
    source = Input(database)
    source.send("bridge/devices", catalog)
    source.send(ALIAS, {"temperature_ep2": 39, "humidity_ep2": 75})
    snapshot = console.get("/api/v1/snapshot").json()
    point = snapshot["devices"][0]["channels"][0]
    assert snapshot["ambient"]["temperature"] == 24.5
    assert len(point["sensors"]) == 2
    assert all(not metric["primary"] for metric in point["sensors"][1]["metrics"])
    series = console.get("/api/v1/history").json()["series"]
    assert [row["endpoint_id"] for row in series] == [1, 1]
    second = point["sensors"][1]["id"]
    assert console.patch(f"/api/v1/resources/sensors/{second}", headers=ORIGIN, json={"name": "x"}).status_code == 422
    room = console.get("/api/v1/room").json()
    room["layout"]["version"] = 1
    room["layout"]["probes"] = [dict(id="legacy-test", name="P", x=0, y=0, z=0, sensor_id=second)]
    saved = console.put("/api/v1/room", json=room, headers=ORIGIN).json()["layout"]
    assert saved["version"] == 2
    assert saved["probes"][0]["channel_id"] == point["id"]


def test_configured_history_range(console):
    assert login(console, "admin").is_success
    for days in (2, 45):
        console.app.state.settings.retention_days = days
        assert console.get("/api/v1/snapshot").json()["retention_days"] == days
        data = console.get("/api/v1/history?period=all").json()
        assert datetime.fromisoformat(data["to"]) - datetime.fromisoformat(data["from"]) == timedelta(days=days)


def test_status_windows_and_availability(console, database):
    assert login(console, "viewer").is_success
    settings = console.app.state.settings
    settings.device_offline_seconds = 300
    settings.metric_stale_seconds = 30
    earlier = datetime.now(timezone.utc) - timedelta(seconds=120)
    with database.begin() as conn:
        conn.execute(m.devices.update().values(last_received_at=earlier))
        conn.execute(m.latest.update().values(received_at=earlier, observed_at=earlier))
    data = console.get("/api/v1/snapshot").json()
    assert data["totals"]["online"] == 1
    assert data["metric_stale_seconds"] == 30
    assert data["ambient"]["temperature"] is None

    settings.metric_stale_seconds = 300
    with console.websocket_connect("/api/v1/live", headers=ORIGIN) as socket:
        data = socket.receive_json()["data"]
        assert data["metric_stale_seconds"] == 300
        assert data["ambient"]["temperature"] == 24.5

    settings.device_offline_seconds = 60
    assert console.get("/api/v1/snapshot").json()["totals"]["offline"] == 1
    source = Input(database)
    source.send("bridge/state", {"state": "online"})
    source.send(f"{ALIAS}/availability", {"state": "online"})
    settings.prefer_availability = True
    assert console.get("/api/v1/snapshot").json()["totals"]["online"] == 1
    settings.prefer_availability = False
    assert console.get("/api/v1/snapshot").json()["totals"]["offline"] == 1


def test_preferences_access_and_validation(console):
    url = "/api/v1/settings"
    assert set(console.get("/api/v1/site").json()) == {"web_title", "web_subtitle", "brand_title"}
    assert console.get(url).status_code == 401
    assert login(console, "viewer").is_success
    assert console.get(url).status_code == 403
    assert console.put(url, json={}, headers=ORIGIN).status_code == 403
    assert login(console, "admin").is_success
    original = console.get(url).json()
    assert set(original["values"]) == set(WebOptions.model_fields)
    assert set(original["defaults"]) == set(original["values"])
    secrets = {"database_url", "mqtt_username", "mqtt_password"}
    assert set(original["configured"]) == secrets
    assert all(type(value) is bool for value in original["configured"].values())
    payload = {"revision": original["revision"], "values": original["values"]}
    assert console.put(url, json=payload).status_code == 403
    for invalid in [{"web_title": "  "}, {"web_title": "a\nb"}, {"metric_stale_seconds": 0},
                    {"ws_idle_refresh_seconds": 86401}, {"database_url": "x"}, {"mqtt_username": "x"}, {"mqtt_password": "x"}, {"prefer_availability": 1}]:
        payload["values"] = {**original["values"], **invalid}
        assert console.put(url, json=payload, headers=ORIGIN).status_code == 422
    assert console.get(url).json() == original


def test_preferences_live_persist_conflict_and_reset(console):
    from zems.web.preferences import Preferences

    assert login(console, "admin").is_success
    url = "/api/v1/settings"
    original = console.get(url).json()
    payload = {"revision": original["revision"], "values": {
        **original["values"], "web_title": "  一楼监测空间  ", "metric_stale_seconds": 137,
    }}
    with console.websocket_connect("/api/v1/live", headers=ORIGIN) as socket:
        socket.receive_json()
        response = console.put(url, json=payload, headers=ORIGIN)
        assert response.status_code == 200
        for _ in range(3):
            pushed = socket.receive_json()["data"]
            if pushed["web_title"] == "一楼监测空间":
                break
        assert pushed["web_title"] == "一楼监测空间"
        assert pushed["metric_stale_seconds"] == 137
    assert console.get("/api/v1/site").json()["web_title"] == "一楼监测空间"
    assert console.get("/api/v1/snapshot").json()["metric_stale_seconds"] == 137
    assert console.put(url, json=payload, headers=ORIGIN).status_code == 409
    path = console.app.state.preferences.path
    assert Preferences(console.app.state.settings, path).current.web_title == "一楼监测空间"
    assert "database_url" not in path.read_text()
    payload = {"revision": response.json()["revision"], "values": original["defaults"]}
    assert console.put(url, json=payload, headers=ORIGIN).json() == original
    assert not path.exists()


def test_deployment_and_retention_settings(console):
    assert login(console, "admin").is_success
    url = "/api/v1/settings"
    initial = console.get(url).json()
    values = dict(initial["values"], web_port=18765, web_origin="https://example.org",
                  web_subtitle="一号楼", brand_title="环境中心", retention_days=2,
                  mqtt_base_topic="west/zigbee2mqtt", mqtt_session_seconds=600)
    payload = {"revision": initial["revision"], "values": values}
    assert console.put(url, json=payload, headers=ORIGIN).status_code == 422
    payload["confirm_retention"] = True
    response = console.put(url, json=payload, headers=ORIGIN)
    assert response.status_code == 200 and response.json()["web_restart"]
    state = console.app.state
    assert state.settings.web_port != 18765
    loaded = state.settings.with_overrides(state.preferences.path)
    assert loaded.mqtt_base_topic == "west/zigbee2mqtt" and loaded.web_port == 18765
    assert loaded.history_window == timedelta(days=2)
    assert console.get("/api/v1/site").json()["brand_title"] == "环境中心"
    assert console.get("/api/v1/snapshot").json()["web_subtitle"] == "一号楼"
    data = console.get("/api/v1/history?period=all").json()
    assert datetime.fromisoformat(data["to"]) - datetime.fromisoformat(data["from"]) == timedelta(days=2)


def test_mqtt_credentials_stay_on_server(console):
    assert login(console, "admin").is_success
    state = console.app.state
    state.settings.mqtt_username = "isolated-private-user"
    url = "/api/v1/settings"
    initial = console.get(url)
    assert "isolated-private-user" not in initial.text
    values = dict(initial.json()["values"], mqtt_host="new.example.org")
    payload = {"revision": initial.json()["revision"], "values": values}
    assert console.put(url, json=payload, headers=ORIGIN).status_code == 422
    assert not state.preferences.path.exists()


@pytest.mark.parametrize("version", [1, 2])
def test_large_probe_layout_round_trip(console, version):
    assert login(console, "admin").is_success
    limit = console.get("/api/v1/snapshot").json()["room_probe_limit"]
    assert limit == 256
    url = "/api/v1/room"
    record = console.get(url).json()
    for count in (56, limit, limit + 1):
        layout = record["layout"]
        layout["version"] = version
        layout["probes"] = [
            {"id": f"point-{i}", "name": f"监测点 {i}", "x": i % 16 / 16, "y": i // 16 / 32,
             "z": 1, ("sensor_id" if version == 1 else "channel_id"): None}
            for i in range(count)
        ]
        result = console.put(url, json=record, headers=ORIGIN)
        if count > limit:
            assert result.status_code == 422
            assert result.json()["detail"][0]["loc"][-1] == "probes"
            assert len(console.get(url).json()["layout"]["probes"]) == limit
        else:
            assert result.is_success
            record = console.get(url).json()
            assert record == result.json()
            assert record["layout"]["version"] == 2
            assert len(record["layout"]["probes"]) == count


def test_room_source_round_trip(console):
    import json

    assert login(console, "admin").is_success
    url = "/api/v1/room?include_source=true"
    data = console.get(url).json()
    assert data["source"]
    data["layout"]["probes"] = []
    source = "// 调试注释\n" + json.dumps(data["layout"])[:-1] + ", /* end */ }"
    data["source"] = source
    saved = console.put("/api/v1/room", json=data, headers=ORIGIN)
    assert saved.is_success
    assert console.get(url).json()["source"] == source
    assert "source" not in console.get("/api/v1/room").json()
    bad = saved.json()
    bad["layout"]["room"]["name"] = "changed"
    assert console.put("/api/v1/room", json=bad, headers=ORIGIN).status_code == 422
    assert login(console, "viewer").is_success
    assert "source" not in console.get(url).json()
