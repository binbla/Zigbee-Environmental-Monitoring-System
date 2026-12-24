import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from zems import models as m
from zems.web.queries import point_history as query


@pytest.fixture
def history_data(database, monkeypatch):
    now = datetime.now(timezone.utc)
    retention = timedelta(hours=4, microseconds=1)
    start = now - retention

    class Clock(datetime):
        @classmethod
        def now(cls, tz):
            return now.astimezone(tz)

    monkeypatch.setattr(query, "datetime", Clock)

    def add(connection, table, **values):
        return connection.scalar(table.insert().values(**values).returning(table.c.id))

    with database.begin() as connection:
        device = add(connection, m.devices, ieee_address="0x0000000000000001", discovered_at=start)
        channels = [
            add(connection, m.channels, device_id=device, channel_id=bus)
            for bus in range(4)
        ]

        def source(channel, endpoint, metric="temperature", retired=False):
            sensor = add(
                connection, m.sensors, device_id=device, channel_id=channel, endpoint_id=endpoint,
                discovered_at=start, retired_at=now if retired else None,
            )
            metric_id = add(
                connection, m.metrics, sensor_id=sensor, measurement_type=metric,
                unit="°C" if metric == "temperature" else "%", minimum=-100, maximum=100,
                expected_interval_seconds=60,
            )
            return dict(device_id=device, channel_id=channel, sensor_id=sensor, metric_id=metric_id)

        a = source(channels[0], 2)
        b = source(channels[1], 4)
        source(channels[2], 5)
        secondary = source(channels[0], 3)
        retired = source(channels[0], 1, retired=True)
        other_metric = source(channels[0], 6, "humidity")
        unrelated = source(channels[3], 7)
        layout = {"version": 2, "room": {"name": "Test space"}, "probes": [
            {"id": "a", "name": "a", "channel_id": channels[0]},
            {"id": "empty", "name": "empty", "channel_id": channels[2]},
            {"id": "b", "name": "b", "channel_id": channels[1]},
            {"id": "unbound", "name": "unbound", "channel_id": None},
        ]}
        connection.execute(m.room_layouts.insert().values(
            slug="main", revision=7, layout=layout, updated_at=now,
        ))

        def sample(origin, at, value, quality="reported", time_source="bridge_seen"):
            return dict(
                **origin, observed_at=at, received_at=now, value=value,
                quality=quality, time_source=time_source, topic="test",
            )

        microsecond = timedelta(microseconds=1)
        first_edge = start + timedelta(hours=1) + microsecond
        connection.execute(m.measurements.insert(), [
            sample(a, first_edge, -2, "snapshot_unverified", "received"),
            sample(a, start, -6),
            sample(a, first_edge - microsecond, -2),
            sample(a, now - microsecond, -4, "reported", "received"),
            sample(a, start - microsecond, 99),
            sample(a, now, 98),
            sample(b, start, 8),
            sample(secondary, start, 90),
            sample(retired, start, 91),
            sample(other_metric, start, 92),
            sample(unrelated, start, 93),
        ])

    return SimpleNamespace(
        settings=SimpleNamespace(history_window=retention), start=start, now=now,
        first_edge=first_edge, a=a, b=b, layout=layout, unrelated=unrelated,
    )


def test_summary_quality_and_peak_ranking(database, history_data):
    data = history_data
    with database.connect() as connection:
        connection.exec_driver_sql("SET TRANSACTION READ ONLY")
        summary = query.point_history(connection, data.settings, metric="temperature")
        summary_page = query.point_history(connection, data.settings, metric="temperature", limit=1)
        peak = query.point_history(connection, data.settings, metric="temperature", mode="peak", limit=1)
        ranked = query.point_history(connection, data.settings, metric="temperature", mode="peak")

    assert summary["revision"] == 7
    assert summary_page["truncated"] and len(summary_page["series"]) == 1
    assert summary_page["selected_total"] == 3 and summary_page["with_samples"] == 2
    assert summary["binding_semantics"] == "current"
    assert summary["coverage_semantics"] == "unknown"
    assert summary["from"] == data.start.isoformat()
    assert summary["to"] == data.now.isoformat()
    assert [point["probe_id"] for point in summary["series"]] == ["a", "empty", "b"]
    a, empty, b = summary["series"]
    assert a["metric_id"] == data.a["metric_id"]
    assert (a["count"], a["min"], a["max"], a["mean"]) == (4, -6, -2, -3.5)
    assert a["peak_at"] == (data.first_edge - timedelta(microseconds=1)).isoformat()
    assert a["quality"] == {"reported": 3, "snapshot_unverified": 1}
    assert a["time_source"] == {"bridge_seen": 2, "received": 2}
    assert a["coverage"] is None
    assert empty["count"] == 0
    assert empty["peak_at"] is None and empty["coverage"] is None
    assert empty["quality"] == empty["time_source"] == {}
    assert b["coverage"] is None
    assert peak["series"] == [b]
    assert ranked["series"] == [b, a, empty]
    for result in (summary, peak, ranked):
        json.dumps(result, allow_nan=False)


def test_trend_boundaries_and_empty_buckets(database, history_data):
    data = history_data
    with database.connect() as connection:
        result = query.point_history(
            connection, data.settings, metric="temperature", probe_ids=["empty", "a"],
            mode="trend", buckets=4,
        )
    assert result["bucket_count"] == 4
    assert result["bucket_semantics"] == "left_closed_right_open_sparse"
    a, empty = result["series"]
    assert [a["probe_id"], empty["probe_id"]] == ["a", "empty"]
    assert empty["buckets"] == []
    assert a["buckets"] == [
        dict(index=0, **{"from": data.start.isoformat(), "to": data.first_edge.isoformat()},
             count=2, min=-6, max=-2, mean=-4, reported_with_observation_time=2, unverified_snapshots=0),
        dict(index=1, **{"from": data.first_edge.isoformat(),
                         "to": (data.first_edge + timedelta(hours=1)).isoformat()},
             count=1, min=-2, max=-2, mean=-2, reported_with_observation_time=0, unverified_snapshots=1),
        dict(index=3, **{"from": (data.first_edge + timedelta(hours=2)).isoformat(),
                         "to": data.now.isoformat()}, count=1, min=-4, max=-4, mean=-4, reported_with_observation_time=0, unverified_snapshots=0),
    ]
    json.dumps(result, allow_nan=False)


def test_current_binding_and_invalid_selection(database, history_data):
    data = history_data
    with database.begin() as connection:
        for options, message in [
            ({"probe_revision": 6}, "revision conflict"),
            ({"probe_ids": ["unknown"]}, "unknown probe ID"),
            ({"metric": "unknown"}, "unknown metric"),
        ]:
            with pytest.raises(ValueError, match=message):
                query.point_history(connection, data.settings, **({"metric": "temperature"} | options))

        unbound = query.point_history(connection, data.settings, metric="temperature", probe_ids=["unbound"])
        assert unbound["excluded_counts"] == {"unbound": 1} and unbound["series"] == []
        missing = query.point_history(connection, data.settings, metric="humidity")
        assert missing["excluded_counts"] == {"no_primary_metric": 2}
        assert [point["probe_id"] for point in missing["series"]] == ["a"]

        data.layout["probes"][0]["channel_id"] = data.unrelated["channel_id"]
        connection.execute(m.room_layouts.update().where(m.room_layouts.c.slug == "main").values(
            revision=8, layout=data.layout,
        ))
        rebound = query.point_history(
            connection, data.settings, metric="temperature", probe_ids=["a"], probe_revision=8,
        )
        point, = rebound["series"]
        assert point["metric_id"] == data.unrelated["metric_id"]
        assert point["count"] == 1 and point["max"] == 93

        connection.execute(m.devices.update().where(
            m.devices.c.id == data.unrelated["device_id"],
        ).values(archived_at=data.now))
        archived = query.point_history(connection, data.settings, metric="temperature", probe_ids=["a"])
        assert archived["excluded_counts"] == {"no_primary_metric": 1} and archived["series"] == []


@pytest.mark.parametrize("options", [
    {"mode": "trend"}, {"mode": "trend", "probe_ids": ["a", "b", "c", "d"]},
    {"hours": 0}, {"hours": float("inf")}, {"buckets": 25}, {"mode": "invalid"},
    {"limit": 0}, {"probe_ids": ["a", "a"]},
])
def test_invalid_options(options):
    with pytest.raises(ValueError):
        query.point_history(None, None, metric="temperature", **options)
