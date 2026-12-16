from pathlib import Path

import pytest
from pydantic import ValidationError

from zems.config import CONFIGS, Settings
from zems.web.layout import Layout


def test_files_and_overrides(tmp_path, monkeypatch):
    public = tmp_path / "zems.env"
    private = tmp_path / "secrets.env"
    public.write_text("ZEMS_WEB_PORT=9191\nZEMS_MQTT_CA_FILE=root.pem\n")
    private.write_text("ZEMS_DATABASE_URL=postgresql+psycopg:///isolated\n")
    for key in ("ZEMS_DATABASE_URL", "ZEMS_WEB_PORT", "ZEMS_MQTT_CA_FILE"):
        monkeypatch.delenv(key, raising=False)
    settings = Settings(_env_file=(public, private))
    assert settings.web_port == 9191
    assert settings.database_url.get_secret_value().endswith("/isolated")
    assert Path(settings.mqtt_ca_file) == CONFIGS / "root.pem"
    monkeypatch.setenv("ZEMS_WEB_PORT", "9192")
    assert Settings(_env_file=(public, private)).web_port == 9192


def test_invalid_database_does_not_log_secret():
    with pytest.raises(ValidationError) as error:
        Settings(database_url="secret-input")
    assert "secret-input" not in str(error.value)


def test_distribution_layout_has_no_site_bindings():
    room = Layout.model_validate_json((CONFIGS / "room.json").read_bytes())
    assert all(probe.channel_id is None for probe in room.probes)


@pytest.mark.parametrize("key", ["device_offline_seconds", "metric_stale_seconds", "ws_idle_refresh_seconds"])
def test_status_intervals_must_be_positive(key):
    with pytest.raises(ValidationError) as error:
        Settings(database_url="postgresql+psycopg:///isolated", **{key: 0})
    assert error.value.errors()[0]["loc"] == (key,)
