from datetime import datetime, timedelta, timezone

import pytest

from zems import models as m
from zems.web.queries import history


def test_averages_use_all_selected_points_and_equal_weight(database):
    start = datetime.now(timezone.utc).replace(second=0, microsecond=0) - timedelta(minutes=1)
    end = start + timedelta(seconds=30)
    ids = []
    with database.begin() as conn:
        for i in range(33):
            device = conn.scalar(m.devices.insert().values(ieee_address=f"{i:016x}", discovered_at=start).returning(m.devices.c.id))
            channel = conn.scalar(m.channels.insert().values(device_id=device, channel_id=0).returning(m.channels.c.id))
            sensor = conn.scalar(m.sensors.insert().values(device_id=device, channel_id=channel, endpoint_id=1, discovered_at=start).returning(m.sensors.c.id))
            metric = conn.scalar(m.metrics.insert().values(sensor_id=sensor, measurement_type="temperature", unit="°C", minimum=-50, maximum=100).returning(m.metrics.c.id))
            ids.append((device, channel, sensor, metric))
            for j in range(3 if i == 0 else 1):
                conn.execute(m.measurements.insert().values(observed_at=start + timedelta(seconds=j), received_at=start,
                    device_id=device, channel_id=channel, sensor_id=sensor, metric_id=metric,
                    value=0 if i == 0 else 33, quality="reported", time_source="bridge_seen", topic="test"))
        result = history(conn, start, end, 10, averages=True, statistics=True)
        assert result["truncated"] and len(result["series"]) == 32
        point = result["averages"][0]["points"][0]
        assert point[0] == start and point[1] == pytest.approx(32) and point[2] == 33
        assert result["series"][0]["stats"]["count"] == 3
        filtered = history(conn, start, end, 10, device_id=ids[0][0], averages=True)
        assert filtered["averages"][0]["points"][0][1:] == [0, 1]
        selected_ids = [ids[0][1], ids[-1][1]]
        selected = history(conn, start, end, 10, averages=True, average_channel_ids=selected_ids)
        assert len(selected["series"]) == 32
        assert selected["averages"][0]["points"][0][1:] == [16.5, 2]
        only = history(conn, start, end, 10, device_id=ids[-1][0], average_only=True,
                       average_channel_ids=selected_ids)
        assert only["series"] == []
        assert only["averages"][0]["points"][0][1:] == [33, 1]
        assert history(conn, start, end, 10, sensor_id=999999, averages=True)["averages"] == []
        assert "averages" not in history(conn, start, end, 10)

        for index, seconds, value in ((0, 12, 5), (0, 17, 15), (-1, 18, 40)):
            device, channel, sensor, metric = ids[index]
            stamp = start + timedelta(seconds=seconds)
            conn.execute(m.measurements.insert().values(
                observed_at=stamp, received_at=stamp, device_id=device, channel_id=channel,
                sensor_id=sensor, metric_id=metric, value=value,
                quality="reported", time_source="bridge_seen", topic="test",
            ))
        rolling_shift = timedelta(seconds=3)
        bucket_start = start + timedelta(seconds=10)
        for offset in (timedelta(), rolling_shift):
            rolled = history(conn, start + offset, end + offset, 10,
                             averages=True, average_channel_ids=selected_ids)
            assert [bucket_start, 25, 2] in rolled["averages"][0]["points"]
            detail = next(series for series in rolled["series"] if series["metric_id"] == ids[0][3])
            assert [bucket_start, 10, 5, 15, 2] in detail["points"]
