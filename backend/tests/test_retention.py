from datetime import timedelta

import sqlalchemy as sa

from zems import models as m
from zems.retention import DEFAULT_WINDOW, purge_expired

from test_ingest import ALIAS, IEEE, Input, inventory


def test_seven_day_cutoff_keeps_boundary_and_business_records(database):
    source = Input(database)
    source.send("bridge/devices", inventory())
    source.send(ALIAS, {"temperature_ep1": 21, "linkquality": 240})
    cutoff = source.now - DEFAULT_WINDOW
    expired = cutoff - timedelta(seconds=1)

    with database.begin() as connection:
        current = connection.execute(sa.select(m.measurements)).one()._mapping
        fields = {key: value for key, value in current.items() if key != "id"}
        connection.execute(m.measurements.insert().values(**{
            **fields, "observed_at": cutoff, "received_at": cutoff, "value": 20,
        }))
        connection.execute(m.measurements.insert().values(**{
            **fields, "observed_at": expired, "received_at": expired, "value": 19,
        }))
        connection.execute(m.latest.update().values(observed_at=expired, received_at=expired))
        connection.execute(m.source_events.update().values(received_at=expired))
        connection.execute(m.source_state.update().values(received_at=expired))

        assert purge_expired(connection, source.now) == {
            "measurements": 1, "source_events": 1, "metric_latest": 1, "source_state": 1,
        }
        assert set(connection.scalars(sa.select(m.measurements.c.value))) == {20, 21}
        for table in (m.devices, m.channels, m.sensors, m.registry):
            assert connection.scalar(sa.select(sa.func.count()).select_from(table)) == 1


def test_old_report_cannot_reenter_history(database):
    source = Input(database, "reported")
    source.send("bridge/info", {"config": {"advanced": {"cache_state": False}}})
    source.send(IEEE, {
        "temperature_ep1": 15,
        "last_seen": (source.now - DEFAULT_WINDOW - timedelta(minutes=1)).isoformat(),
    }, second=1)
    with database.connect() as connection:
        assert connection.scalar(sa.select(sa.func.count()).select_from(m.measurements)) == 0


def test_long_window_late_report_and_shorter_cleanup(database):
    source = Input(database, "reported")
    source.ingestor.window = timedelta(days=120)
    source.send("bridge/info", {"config": {"advanced": {"cache_state": False}}})
    for days in (95, 125):
        source.send(IEEE, {
            "temperature_ep1": days / 5,
            "last_seen": (source.now - timedelta(days=days)).isoformat(),
        }, second=1)
    with database.begin() as connection:
        assert list(connection.scalars(sa.select(m.measurements.c.value))) == [19]
        assert purge_expired(connection, source.now, timedelta(days=120))["measurements"] == 0
        assert purge_expired(connection, source.now, timedelta(days=90))["measurements"] == 1
