from math import ceil

import sqlalchemy as sa

from ... import models as m
from .sources import primary_metrics


def history(connection, start, end, seconds, *, device_id=None, channel_id=None, sensor_id=None, statistics=False):
    selected = (
        sa.select(
            m.metrics.c.id.label("metric_id"), m.metrics.c.measurement_type, m.metrics.c.unit,
            m.catalog.c.label, m.catalog.c.decimals, m.catalog.c.description, m.catalog.c.sort_order,
            m.sensors.c.endpoint_id, m.sensors.c.name.label("sensor_name"), m.sensors.c.retired_at,
            m.sensors.c.discovered_at, m.metrics.c.expected_interval_seconds,
            m.channels.c.id.label("channel_id"), m.channels.c.name.label("channel_name"),
            m.channels.c.channel_id.label("bus"), m.devices.c.ieee_address, m.devices.c.name.label("device_name"),
        )
        .select_from(m.metrics)
        .join(m.catalog, m.catalog.c.key == m.metrics.c.measurement_type)
        .join(m.sensors, m.metrics.c.sensor_id == m.sensors.c.id)
        .join(m.channels, m.sensors.c.channel_id == m.channels.c.id)
        .join(m.devices, m.sensors.c.device_id == m.devices.c.id)
        .where(m.devices.c.archived_at.is_(None))
        .order_by(m.devices.c.id, m.channels.c.channel_id, m.sensors.c.endpoint_id, m.metrics.c.id)
    )
    if device_id is not None:
        selected = selected.where(m.devices.c.id == device_id)
    if channel_id is not None:
        selected = selected.where(m.channels.c.id == channel_id)
    if sensor_id is not None:
        selected = selected.where(m.sensors.c.id == sensor_id)
    else:
        selected = selected.where(m.metrics.c.id.in_(primary_metrics()))
    definitions = list(connection.execute(selected.limit(33)).mappings())
    series = {row["metric_id"]: {**row, "points": [], "stats": None} for row in definitions[:32]}
    if not series:
        return {"from": start, "to": end, "bucket_seconds": seconds, "truncated": False, "series": []}
    value = m.measurements.c.value
    stamp = m.measurements.c.observed_at
    metric = m.measurements.c.metric_id
    where = (stamp >= start, stamp < end, metric.in_(series))
    bucket = sa.func.date_bin(sa.func.make_interval(0, 0, 0, 0, 0, 0, seconds), stamp, start).label("bucket")
    buckets = sa.select(
        metric, bucket, sa.func.avg(value), sa.func.min(value), sa.func.max(value), sa.func.count(),
    ).where(*where).group_by(metric, bucket).order_by(metric, bucket)
    for metric_id, at, mean, low, high, count in connection.execute(buckets):
        series[metric_id]["points"].append([at, mean, low, high, count])
    if statistics:
        interval = m.metrics.c.expected_interval_seconds
        active_from = sa.func.greatest(m.sensors.c.discovered_at, start)
        occupied = sa.func.floor(sa.extract("epoch", stamp - active_from) / sa.func.nullif(interval, 0))
        aggregate = sa.select(
            metric, sa.func.count(), sa.func.min(value), sa.func.max(value), sa.func.avg(value),
            sa.func.percentile_cont(0.5).within_group(value), sa.func.stddev_pop(value),
            sa.func.count().filter(sa.or_(m.measurements.c.quality == "snapshot_unverified",
                sa.and_(m.measurements.c.quality == "reported", m.measurements.c.time_source != "bridge_seen"))),
            sa.func.count(sa.distinct(occupied)).filter(m.measurements.c.quality == "reported", m.measurements.c.time_source == "bridge_seen",
                stamp >= active_from, stamp < sa.func.coalesce(m.sensors.c.retired_at, end)),
        ).join(m.metrics, metric == m.metrics.c.id).join(m.sensors, m.metrics.c.sensor_id == m.sensors.c.id
        ).where(*where).group_by(metric)
        for metric_id, count, low, high, mean, median, deviation, snapshots, covered in connection.execute(aggregate):
            info = series[metric_id]
            cadence = info["expected_interval_seconds"]
            duration = (min(end, info["retired_at"] or end) - max(start, info["discovered_at"])).total_seconds()
            expected = ceil(duration / cadence) if cadence and duration > 0 else 0
            missing = max(0.0, 1 - covered / expected) if expected and covered and not snapshots else None
            series[metric_id]["stats"] = {
                "count": count, "min": low, "max": high, "mean": mean,
                "median": median, "deviation": deviation, "snapshot_count": snapshots,
                "missing_rate": missing,
            }
    return {"from": start, "to": end, "bucket_seconds": seconds, "truncated": len(definitions) > 32,
            "series": list(series.values())}
