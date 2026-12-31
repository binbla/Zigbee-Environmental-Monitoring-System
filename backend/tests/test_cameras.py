import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from zems.web import cameras
from zems.web.auth import require_user


def test_invalid_urls_do_not_echo_credentials():
    app = FastAPI()
    app.include_router(cameras.router)
    app.dependency_overrides[require_user] = lambda: {"role": "admin"}
    app.state.settings = type("Settings", (), {"web_origin": None})()
    with TestClient(app) as client:
        for url in ("http://user:secret@example.com", "rtsp://user:secret@", "rtsp://user:secret@example.com/\npath", "rtsp://user:secret@example.com:99999"):
            response = client.post("/api/v1/cameras", headers={"origin": "http://testserver"}, json={"name": "x", "rtsp_url": url})
            assert response.status_code == 422
            assert "secret" not in response.text


def test_valid_source_and_public_representation():
    url = "rtsps://user:password@example.com/live"
    data = cameras.validate({"name": "cam", "rtsp_url": url})
    assert data["rtsp_url"] == url
    assert cameras.public({"id": 1, "rtsp_url": url}) == {"id": 1, "source_configured": True, "management_url": "http://example.com:80"}


def test_permission_checked_before_body():
    app = FastAPI()
    app.include_router(cameras.router)
    app.dependency_overrides[require_user] = lambda: {"role": "viewer"}
    app.state.settings = type("Settings", (), {"web_origin": None})()
    with TestClient(app) as client:
        assert client.post("/api/v1/cameras", headers={"origin": "http://testserver"}, json={}).status_code == 403


def test_camera_crud_and_probe_binding(database, tmp_path):
    from zems.config import Settings
    from zems.web.app import create_app

    settings = Settings(database_url="postgresql+psycopg://user:pass@localhost/zems")
    app = create_app(
        settings, engine=database, preferences_path=tmp_path / "web.json",
        ai_settings_path=tmp_path / "ai.json", camera_storage_path=tmp_path / "media",
    )
    client = TestClient(app)
    assert client.get("/api/v1/cameras").status_code == 401
    app.dependency_overrides[require_user] = lambda: {"role": "admin"}
    origin = {"Origin": "http://testserver"}
    url = "/api/v1/cameras"
    probe = client.get("/api/v1/room").json()["layout"]["probes"][0]
    payload = {"name": "Entrance", "probe_id": probe["id"],
               "rtsp_url": "rtsp://camera:test-secret@example.invalid/stream"}
    assert client.post(url, json=payload).status_code == 403
    assert client.post(url, headers=origin, json={**payload, "probe_id": "missing"}).status_code == 422
    assert client.post(url, headers=origin, json={"name": "No source", "recording_enabled": True}).status_code == 422
    created = client.post(url, headers=origin, json=payload)
    assert created.status_code == 201 and "test-secret" not in created.text
    camera_url = f"{url}/{created.json()['id']}"
    listed, = client.get(url).json()
    assert listed["probe_name"] == probe["name"] and listed["source_configured"]

    app.dependency_overrides[require_user] = lambda: {"role": "viewer"}
    assert client.get(url).status_code == 200
    assert client.patch(camera_url, headers=origin, json={"recording_enabled": True}).status_code == 403
    assert client.post(camera_url + "/live", json={}).status_code == 403
    assert client.get(camera_url + "/recordings/file.mp4").status_code == 404

    app.dependency_overrides[require_user] = lambda: {"role": "admin"}
    result = client.patch(camera_url, headers=origin, json={"recording_enabled": True})
    assert result.json()["recording_enabled"] and result.json()["source_configured"]
    assert client.patch(camera_url, headers=origin, json={"enabled": False}).status_code == 422
    assert client.patch(camera_url, headers=origin, json={"enabled": False, "recording_enabled": False}).is_success
    assert client.delete(camera_url, headers=origin).is_success
    assert client.get(url).json() == []


def test_access_components_and_password_lifecycle():
    url = "rtsps://user:p%40ss@[2001:db8::1]:8554/live?x=1"
    public = cameras.public({"rtsp_url": url, "management_url": None}, True)
    access = public["access"]
    assert access == {"scheme": "rtsps", "host": "2001:db8::1", "port": 8554, "username": "user", "resource": "/live?x=1", "has_password": True}
    assert public["management_url"] == "http://[2001:db8::1]:80"
    assert "p%40ss" not in str(public)
    payload = {k: v for k, v in access.items() if k != "has_password"}
    payload["resource"] = "/new?x=2"
    kept = cameras.validate({"name": "x", "access": payload}, url)["rtsp_url"]
    assert "p%40ss" in kept
    with pytest.raises(Exception):
        cameras.validate({"name": "x", "access": {**payload, "host": "other"}}, url)
    empty = cameras.validate({"name": "x", "access": {**payload, "password": ""}}, url)["rtsp_url"]
    assert empty == kept
    replaced = cameras.validate({"name": "x", "access": {**payload, "password": "new%pass"}}, url)["rtsp_url"]
    assert "new%25pass" in replaced and "p%40ss" not in replaced
    assert cameras.validate({"name": "x", "access": None}, url)["rtsp_url"] is None


def test_management_url_validation():
    assert cameras.validate({"name": "x", "management_url": "https://example.com/admin"})["management_url"] == "https://example.com/admin"
    for value in ("ftp://example.com", "http://user:pass@example.com", "http://example.com:99999"):
        with pytest.raises(Exception):
            cameras.validate({"name": "x", "management_url": value})


def test_rtsps_default_port_and_password_target_protection():
    from fastapi import HTTPException
    old = "rtsps://user:secret@Example.COM/stream"
    access = {"scheme": "rtsps", "host": "EXAMPLE.com", "port": 322,
              "username": "user", "resource": "/other"}
    assert cameras.camera_access.parse(old)["port"] == 322
    assert "secret" in cameras.validate({"name": "x", "access": access}, old)["rtsp_url"]
    with pytest.raises(HTTPException) as error:
        cameras.validate({"name": "x", "access": {**access, "host": "other.example"}}, old)
    assert "请输入新密码" in error.value.detail
    assert "secret" not in error.value.detail
    for host in (r"example.com\evil", "example.com:123", "bad%host", "bad|host"):
        with pytest.raises(HTTPException):
            cameras.validate({"name": "x", "access": {**access, "host": host}}, old)

@pytest.mark.parametrize("resource", ["stream1&channel=1", "/stream1&channel=1"])
def test_accept_camera_resource_with_optional_leading_slash(resource):
    access = {
        "scheme": "rtsp", "host": "192.168.200.200", "port": 554,
        "username": "username", "password": "example", "resource": resource,
    }
    source = cameras.validate({"name": "Camera", "access": access})["rtsp_url"]
    assert source == "rtsp://username:example@192.168.200.200:554/stream1&channel=1"
    assert cameras.camera_access.parse(source)["resource"] == "/stream1&channel=1"


def test_channels_validation_visibility_and_live_source():
    access = {"scheme": "rtsp", "host": "camera.local", "port": 554, "username": "u", "password": "p"}
    channels = [{"id": "2", "name": "Door", "streams": [
        {"id": "sub", "resource_path": "sub&x=1"},
        {"id": "main", "resource_path": "main?x=1&y=2"}]}]
    data = cameras.validate({"name": "x", "access": access, "channels": channels})
    assert data["rtsp_url"] == "rtsp://u:p@camera.local:554/main?x=1&y=2"
    row = {"rtsp_url": data["rtsp_url"], "channels": data["channels"]}
    assert cameras.camera_access.live_source(row, "2", "sub") == "rtsp://u:p@camera.local:554/sub&x=1"
    assert cameras.camera_access.live_source(row, "1", "main") is None
    assert "resource_path" not in str(cameras.public(row))
    assert "resource_path" in str(cameras.public(row, True))
    assert "u:p@" not in str(cameras.public(row, True))
    for path in ("rtsp://evil/a", "//evil/a", "/bad#fragment"):
        bad = [{"id": "1", "name": "x", "streams": [{"id": "main", "resource_path": path}]}]
        with pytest.raises(Exception):
            cameras.validate({"name": "x", "channels": bad})
    with pytest.raises(Exception):
        cameras.validate({"name": "x", "channels": channels * 2})


def test_access_without_resource_preserves_recording_source():
    old = "rtsp://u:p@camera.local:554/record?x=1"
    access = {"scheme": "rtsp", "host": "camera.local", "port": 554, "username": "u"}
    channels = [{"id": "1", "name": "x", "streams": [{"id": "main", "resource_path": "/live"}]}]
    assert cameras.validate({"name": "x", "access": access, "channels": channels}, old)["rtsp_url"] == old
