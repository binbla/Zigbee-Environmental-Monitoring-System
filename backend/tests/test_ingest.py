import json
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa

from zems import models as m
from zems.config import Settings
from zems.ingest import Ingestor
from zems.protocol import Packet


IEEE = "0x1051dbfffe68f4ef"
ALIAS = "room/east"


def inventory(endpoint=1, alias=ALIAS):
    return [{
        "ieee_address": IEEE, "friendly_name": alias, "type": "EndDevice",
        "model_id": "ZEMS-ZED", "interview_state": "SUCCESSFUL",
        "definition": {"vendor": "ZEMS"},
        "endpoints": {str(endpoint): {
            "clusters": {"input": ["msTemperatureMeasurement", "msRelativeHumidity"]}
        }},
    }]


class Input:
    def __init__(self, engine, mode="snapshot"):
        self.ingestor = Ingestor(engine, "test-zems", mode, "test-zems")
        self.generation = self.ingestor.connect(resumed=False)
        self.now = datetime.now(timezone.utc)

    def send(self, path, value, *, second=0, **flags):
        packet = Packet(
            f"test-zems/{path}", json.dumps(value).encode(), self.now + timedelta(seconds=second), **flags
        )
        self.ingestor.store(packet, self.generation)


def test_discovery_state_and_snapshot_persistence(database):
    send = Input(database).send
    send(ALIAS, {"temperature_ep1": 15, "humidity_ep1": 49}, second=1)
    send("bridge/devices", inventory(), second=2, retained=True)
    send(f"{ALIAS}/availability", {"state": "online"}, second=3, retained=True)
    send(ALIAS, {"temperature_ep1": 16, "humidity_ep1": 50, "linkquality": 240}, second=4)
    send(ALIAS, {"temperature_ep1": 99}, second=5, retained=True)
    send(ALIAS + "/set", {"temperature_ep1": 77}, second=6)
    with database.connect() as connection:
        assert connection.scalar(sa.select(m.devices.c.ieee_address)) == IEEE
        assert connection.scalar(sa.select(m.sensors.c.endpoint_id)) == 1
        assert connection.scalar(sa.select(m.channels.c.channel_id)) == 0
        assert set(connection.scalars(sa.select(m.metrics.c.measurement_type))) == {"temperature", "humidity"}
        rows = list(connection.execute(sa.select(m.measurements)))
        assert sorted(row.value for row in rows) == [15, 16, 49, 50]
        assert all(row.sampled_at is None and row.quality == "snapshot_unverified" for row in rows)
        latest = {(row.quality, row.value) for row in connection.execute(sa.select(m.latest))}
        assert latest == {("snapshot_unverified", 16), ("snapshot_unverified", 50), ("retained_snapshot", 99)}
        assert connection.scalar(sa.select(m.source_state.c.value).where(m.source_state.c.kind == "availability")) == {
            "state": "online"
        }
        assert connection.scalar(sa.select(sa.func.count()).select_from(m.pending)) == 0


def test_redelivery_and_transaction_retry(database):
    source = Input(database)
    flags = {"qos": 1, "packet_id": 41}
    values = {"temperature_ep1": 25, "humidity_ep1": 70}
    with database.begin() as connection:
        connection.exec_driver_sql("ALTER TABLE measurements ADD CONSTRAINT test_failure CHECK (value < 60)")
    with pytest.raises(sa.exc.IntegrityError):
        source.send(IEEE, values, **flags)
    with database.begin() as connection:
        for table in (m.devices, m.measurements, m.receipts):
            assert connection.scalar(sa.select(sa.func.count()).select_from(table)) == 0
        connection.exec_driver_sql("ALTER TABLE measurements DROP CONSTRAINT test_failure")
    source.send(IEEE, values, duplicate=True, **flags)
    after_restart = Ingestor(database, "test-zems", "snapshot", "test-zems")
    source.generation = after_restart.connect(resumed=True)
    source.ingestor = after_restart
    source.send(IEEE, values, duplicate=True, second=1, **flags)
    source.send(IEEE, values, second=2, **flags)
    source.generation = after_restart.connect(resumed=False)
    source.send(IEEE, values, duplicate=True, second=3, **flags)
    with database.connect() as connection:
        assert connection.scalar(sa.select(sa.func.count()).select_from(m.measurements)) == 6


def test_new_topology_preserves_history_and_names(database):
    send = Input(database).send
    send("bridge/devices", inventory(), second=1)
    send(ALIAS, {"temperature_ep1": 15}, second=2)
    with database.begin() as connection:
        connection.execute(m.devices.update().values(name="room monitor"))
        connection.execute(m.channels.update().values(name="rack"))
        connection.execute(m.sensors.update().values(name="retired probe"))
    interviewing = inventory(33, "west/rack")
    interviewing[0]["interview_state"] = "IN_PROGRESS"
    send("bridge/devices", interviewing, second=3)
    send("bridge/devices", inventory(33, "west/rack"), second=4)
    send("west/rack", {"temperature_ep1": 18, "temperature_ep33": 17}, second=5)
    send("bridge/devices", inventory(), second=6)
    send(ALIAS, {"temperature_ep1": 19}, second=7)
    with database.connect() as connection:
        assert connection.scalar(sa.select(m.devices.c.name)) == "room monitor"
        assert connection.scalar(sa.select(m.channels.c.name).where(m.channels.c.channel_id == 0)) == "rack"
        sensors = list(connection.execute(sa.select(m.sensors).order_by(m.sensors.c.id)))
        assert [(row.endpoint_id, row.name, bool(row.retired_at)) for row in sensors] == [
            (1, "retired probe", True), (33, None, True), (1, None, False),
        ]
        rows = list(connection.execute(sa.select(m.measurements).order_by(m.measurements.c.id)))
        assert [row.value for row in rows] == [15, 17, 19]
        assert [row.sensor_id for row in rows] == [row.id for row in sensors]


def test_reported_requires_verified_source_and_late_report_keeps_latest(database):
    source = Input(database, "reported")
    source.send("bridge/info", {"config": {"advanced": {"cache_state": True}, "mqtt": {"password": "discard"}}})
    source.send(IEEE, {"temperature_ep1": 14}, second=1)
    source.send("bridge/info", {"config": {"advanced": {"cache_state": False}}}, second=2)
    source.send(IEEE, {"temperature_ep1": 25, "last_seen": (source.now + timedelta(seconds=4)).isoformat()}, second=5)
    source.send(IEEE, {"temperature_ep1": 15, "last_seen": (source.now + timedelta(seconds=3)).isoformat()}, second=6)
    with database.connect() as connection:
        last = connection.execute(sa.select(m.latest).where(m.latest.c.quality == "reported")).one()
        assert last.value == 25
        assert last.observed_at < last.received_at
        assert set(connection.scalars(sa.select(m.measurements.c.time_source))) == {"bridge_seen", "received"}
        state = connection.scalar(sa.select(m.source_state.c.value).where(m.source_state.c.kind == "bridge_info"))
        assert state["telemetry_options"]["cache_state"] is False
        for data in connection.scalars(sa.select(m.source_events.c.value)):
            assert "password" not in json.dumps(data)


def test_new_catalog_row_drives_discovery_filtering_and_history(database):
    from zems.web.queries import snapshot, history

    with database.begin() as conn:
        conn.execute(m.catalog.insert().values(
            key="illuminance", label="照度", description="测试照度", cluster="msIlluminanceMeasurement",
            unit="lx", minimum=0, maximum=100000, scale_min=0, scale_max=1000, decimals=0,
            heat_model="idw", sort_order=40,
        ))
    source = Input(database)
    devices = inventory()
    devices[0]["endpoints"]["1"]["clusters"]["input"] = ["msIlluminanceMeasurement"]
    source.send("bridge/state", {"state": "online"})
    source.send(ALIAS, {"illuminance_ep1": 350})
    source.send("bridge/devices", devices)
    source.send(ALIAS, {"illuminance_ep1": -2, "co2_ep1": 680})
    with database.connect() as conn:
        view = snapshot(conn, Settings(database_url="postgresql+psycopg:///zems_test", retention_days=1))
        assert view["ambient"] == {"illuminance": 350}
        assert view["catalog"][0]["scale_max"] == 1000
        result = history(conn, source.now - timedelta(seconds=1), source.now + timedelta(seconds=1), 3)
        assert len(result["series"]) == 1
        assert result["series"][0]["unit"] == "lx"
        assert result["series"][0]["points"][0][-1] == 1
