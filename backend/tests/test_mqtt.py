import os
import json
import shutil
import socket
import subprocess
from contextlib import contextmanager
from threading import Thread
from time import monotonic, sleep

import pytest
import sqlalchemy as sa
from paho.mqtt import publish

from zems import models as m
from zems.config import Settings
from zems.mqtt import Collector


def wait_for(check, seconds=10):
    expiry = monotonic() + seconds
    while monotonic() < expiry:
        if result := check():
            return result
        sleep(0.025)
    pytest.fail("condition did not become true before the deadline")


def connectable(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.25):
            return True
    except OSError:
        return False


@pytest.fixture
def broker(tmp_path):
    exe = shutil.which("mosquitto")
    if not exe:
        pytest.skip("install Mosquitto to run the transport integration test")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    config = tmp_path / "mosquitto.conf"
    config.write_text(f"listener {port} 127.0.0.1\nallow_anonymous true\npersistence false\n")
    with (tmp_path / "mosquitto.log").open("w") as log:
        proc = subprocess.Popen([exe, "-c", str(config)], stdout=log, stderr=log)
        try:
            wait_for(lambda: connectable(port) or proc.poll() is not None)
            assert proc.poll() is None
            yield port
        finally:
            proc.terminate()
            proc.wait(timeout=5)


@contextmanager
def worker(settings, engine):
    collector = Collector(settings, engine)
    thread = Thread(target=collector.run, daemon=True)
    thread.start()
    try:
        wait_for(lambda: collector.ready)
        yield collector
    finally:
        collector.request_stop()
        thread.join(timeout=10)
        assert not thread.is_alive()


def test_retained_snapshot_and_qos1_recovery(database, broker):
    settings = Settings(
        database_url="postgresql+psycopg:///zems_test", mqtt_host="127.0.0.1", mqtt_port=broker,
        mqtt_tls=False, mqtt_username=None, mqtt_password=None, telemetry_mode="snapshot",
        mqtt_client_id="isolated-test", mqtt_base_topic="isolated-test",
    )
    topic = "isolated-test/0x1051dbfffe68f4ef"

    def send(value, retain=False):
        publish.single(
            topic, json.dumps({"temperature_ep1": value}), hostname="127.0.0.1",
            port=broker, qos=1, retain=retain,
        )

    def measurements():
        with database.connect() as connection:
            return list(connection.scalars(sa.select(m.measurements.c.value).order_by(m.measurements.c.id)))

    send(15, retain=True)
    with worker(settings, database) as collector:
        wait_for(lambda: collector.ingestor.counts["telemetry"] == 1)
        assert measurements() == []
        with database.begin() as connection:
            connection.exec_driver_sql("ALTER TABLE measurements ADD CONSTRAINT test_failure CHECK (value < 16)")
        send(17)
        wait_for(lambda: collector.ingestor.counts["db_failures"] == 1)
        assert measurements() == []
        with database.begin() as connection:
            connection.exec_driver_sql("ALTER TABLE measurements DROP CONSTRAINT test_failure")
        wait_for(lambda: measurements() == [17])
    send(18)
    with worker(settings, database):
        wait_for(lambda: measurements() == [17, 18])
        send(18)
        wait_for(lambda: measurements() == [17, 18, 18])


def test_catalog_co2_through_broker(database, broker):
    from datetime import datetime, timedelta, timezone
    from zems.web.queries import history, snapshot
    from test_ingest import inventory, ALIAS

    settings = Settings(
        database_url="postgresql+psycopg:///zems_test", mqtt_host="127.0.0.1", mqtt_port=broker,
        mqtt_tls=False, mqtt_username=None, mqtt_password=None, mqtt_client_id="catalog-test",
        mqtt_base_topic="catalog-test", telemetry_mode="snapshot",
    )

    def send(path, payload):
        publish.single("catalog-test/" + path, json.dumps(payload), hostname="127.0.0.1", port=broker, qos=1)

    devices = inventory()
    devices[0]["endpoints"]["1"]["clusters"]["input"].append("msCO2")
    with worker(settings, database) as collector:
        send("bridge/state", {"state": "online"})
        send("bridge/devices", devices)
        send(ALIAS, {"temperature_ep1": 24.2, "humidity_ep1": 48, "co2_ep1": 620, "unknown_ep1": 33})
        wait_for(lambda: collector.ingestor.counts["telemetry"] == 1)
        send(ALIAS, {"co2_ep1": -3})
    with database.connect() as conn:
        current = snapshot(conn, settings)
        assert current["ambient"]["co2"] == 620
        assert [row["key"] for row in current["catalog"]] == ["temperature", "humidity", "co2"]
        end = datetime.now(timezone.utc)
        result = history(conn, end - timedelta(hours=1), end, 10, statistics=True)
        co2 = next(item for item in result["series"] if item["measurement_type"] == "co2")
        assert co2["unit"] == "ppm" and co2["stats"]["mean"] == 620
        assert co2["expected_interval_seconds"] is None


def test_live_retention_reload_preserves_broker_session(database, tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone

    monkeypatch.setattr("zems.mqtt.CONFIGS", tmp_path)
    defaults = Settings(database_url="postgresql+psycopg:///zems_test", retention_days=7, mqtt_port=1883)
    collector = Collector(defaults.model_copy(), database, defaults)
    now = datetime.now(timezone.utc)
    collector.last_maintenance = now.date()
    path = tmp_path / "web.json"
    path.write_text('{"web_title": "旧版配置"}')
    collector.cleanup(now)
    assert collector.ingestor.window == timedelta(days=7)
    updated = tmp_path / "updated.json"
    updated.write_text('{"retention_days": 21, "mqtt_port": 1885}')
    os.utime(updated, (now.timestamp() + 1, now.timestamp() + 1))
    updated.replace(path)
    collector.cleanup(now)
    assert collector.ingestor.window == timedelta(days=21)
    assert collector.settings.mqtt_port == 1883
    path.unlink()
    collector.cleanup(now)
    assert collector.settings.retention_days == 7
    assert collector.ingestor.window == timedelta(days=7)


def test_invalid_live_config_keeps_previous_settings_and_skips_maintenance(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from unittest.mock import Mock

    monkeypatch.setattr("zems.mqtt.CONFIGS", tmp_path)
    defaults = Settings(database_url="postgresql+psycopg:///zems_test", retention_days=7)
    engine = Mock()
    collector = Collector(defaults.model_copy(), engine, defaults)
    path = tmp_path / "web.json"
    path.write_text('{"retention_days": 21}')
    now = datetime.now(timezone.utc)
    collector.last_maintenance = now.date()
    collector.cleanup(now)
    revision = collector.revision
    path.write_text('{invalid')
    os.utime(path, ns=(revision + 1000000000, revision + 1000000000))
    collector.last_maintenance = None
    collector.cleanup(now)
    assert collector.settings.retention_days == 21
    assert collector.ingestor.window == timedelta(days=21)
    assert collector.revision == revision
    engine.begin.assert_not_called()
