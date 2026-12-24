"""Aggregate measurements using the current layout bindings and primary sources."""

from datetime import datetime, timedelta, timezone
from math import isfinite

import sqlalchemy as sa

from ... import models as m
from .. import rooms
from .sources import primary_metrics


def _selected_sources(connection, layout, metric, probe_ids):
    probes = layout["probes"]
    if probe_ids is None:
        selected = [probe for probe in probes if probe.get("channel_id") is not None]
    else:
        requested = set(probe_ids)
        selected = [probe for probe in probes if probe["id"] in requested]
        if len(selected) != len(requested):
            raise ValueError("unknown probe ID")
    if connection.scalar(sa.select(m.catalog.c.key).where(m.catalog.c.key == metric)) is None:
        raise ValueError("unknown metric")

    rows = connection.execute(
        sa.select(m.metrics.c.id, m.sensors.c.channel_id, m.metrics.c.unit)
        .select_from(m.metrics)
        .join(m.sensors, m.metrics.c.sensor_id == m.sensors.c.id)
        .join(m.devices, m.sensors.c.device_id == m.devices.c.id)
        .where(
            m.devices.c.archived_at.is_(None),
            m.metrics.c.id.in_(primary_metrics()),
            m.metrics.c.measurement_type == metric,
            m.sensors.c.channel_id.in_([probe["channel_id"] for probe in selected if probe["channel_id"] is not None]),
        )
    )
    sources = {row.channel_id: row for row in rows}
    series = {}
    excluded = []
    for probe in selected:
        channel_id = probe["channel_id"]
        source = sources.get(channel_id)
        point = {"probe_id": probe["id"], "name": probe["name"], "channel_id": channel_id}
        if source is None:
            reason = "unbound" if channel_id is None else "no_primary_metric"
            excluded.append({**point, "reason": reason})
        else:
            series[source.id] = {**point, "metric_id": source.id, "unit": source.unit}
    return series, excluded


def _summaries(connection, series, start, end):
    c = m.measurements.c
    samples = sa.select(
        c.metric_id, c.observed_at, c.value, c.quality, c.time_source,
        sa.func.max(c.value).over(partition_by=c.metric_id).label("peak"),
    ).where(c.observed_at >= start, c.observed_at < end, c.metric_id.in_(series)).subquery()
    s = samples.c
    # Totals and label counts share one snapshot even when late measurements arrive.
    query = sa.select(
        s.metric_id, s.quality, s.time_source, sa.func.count(),
        sa.func.min(s.value), sa.func.max(s.value), sa.func.avg(s.value),
        sa.func.min(s.observed_at).filter(s.value == s.peak),
        sa.func.grouping(s.quality).label("total"),
    ).group_by(sa.func.grouping_sets(
        sa.tuple_(s.metric_id), sa.tuple_(s.metric_id, s.quality, s.time_source),
    ))
    for item in series.values():
        item.update(count=0, min=None, max=None, mean=None, peak_at=None,
                    quality={}, time_source={}, coverage=None)
    for metric_id, quality, source, count, low, high, mean, at, total in connection.execute(query):
        item = series[metric_id]
        if total:
            item.update(count=count, min=low, max=high, mean=mean, peak_at=at.isoformat())
        else:
            item["quality"][quality] = item["quality"].get(quality, 0) + count
            item["time_source"][source] = item["time_source"].get(source, 0) + count

    return list(series.values())


def _trend(connection, series, start, end, buckets):
    c = m.measurements.c
    duration = (end - start) // timedelta(microseconds=1)
    if duration < buckets:
        raise ValueError("time window must contain at least one microsecond per bucket")
    elapsed = sa.extract("epoch", c.observed_at - sa.literal(start, type_=m.utc)) * 1_000_000
    bucket = sa.func.div(elapsed * buckets, duration).label("bucket")
    query = sa.select(
        c.metric_id, bucket, sa.func.count(), sa.func.min(c.value),
        sa.func.max(c.value), sa.func.avg(c.value),
        sa.func.count().filter(c.quality == "reported", c.time_source == "bridge_seen"),
        sa.func.count().filter(c.quality == "snapshot_unverified"),
    ).where(
        c.observed_at >= start, c.observed_at < end, c.metric_id.in_(series),
    ).group_by(c.metric_id, bucket).order_by(c.metric_id, bucket)

    # Round up to the first timestamp representable in each bucket.
    edges = [
        (start + timedelta(microseconds=(i * duration + buckets - 1) // buckets)).isoformat()
        for i in range(buckets + 1)
    ]
    for item in series.values():
        item["buckets"] = []
    for metric_id, index, count, low, high, mean, verified, unverified in connection.execute(query):
        index = int(index)
        series[metric_id]["buckets"].append({
            "index": index, "from": edges[index], "to": edges[index + 1],
            "count": count, "min": low, "max": high, "mean": mean,
            "reported_with_observation_time": verified, "unverified_snapshots": unverified,
        })
    return list(series.values())


def point_history(
    connection, settings, *, metric, probe_ids=None, hours=24,
    mode="summary", limit=20, buckets=24, probe_revision=None,
):
    """Report history attributed to current bindings and sources without replaying mappings.

    Quality and time_source are recorded label counts. Coverage is unknown.
    Trend buckets omit empty intervals and use zero-based indices.
    """
    if mode not in ("summary", "peak", "trend"):
        raise ValueError("unknown mode")
    if (isinstance(hours, bool) or not isinstance(hours, (int, float))
            or (isinstance(hours, float) and not isfinite(hours)) or hours <= 0):
        raise ValueError("hours must be positive and finite")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("limit must be a positive integer")
    if isinstance(buckets, bool) or not isinstance(buckets, int) or not 1 <= buckets <= 24:
        raise ValueError("buckets must be an integer between 1 and 24")
    if not isinstance(metric, str) or not metric:
        raise ValueError("unknown metric")
    if probe_ids is not None and (
        not isinstance(probe_ids, (list, tuple)) or not probe_ids
        or any(not isinstance(probe_id, str) for probe_id in probe_ids)
        or len(set(probe_ids)) != len(probe_ids)
    ):
        raise ValueError("invalid probe IDs")
    if mode == "trend" and (probe_ids is None or len(probe_ids) > 3):
        raise ValueError("trend requires one to three probe IDs")

    room = rooms.load_room(connection)
    if probe_revision is not None and probe_revision != room["revision"]:
        raise ValueError("room revision conflict")
    series, excluded = _selected_sources(connection, room["layout"], metric, probe_ids)

    end = datetime.now(timezone.utc)
    retention = settings.history_window
    span = min(timedelta(hours=min(hours, retention.total_seconds() / 3600)), retention)
    start = end - span
    if mode == "trend":
        result = _trend(connection, series, start, end, buckets) if series else []
        with_samples = sum(bool(item["buckets"]) for item in result)
    else:
        result = _summaries(connection, series, start, end) if series else []
        with_samples = sum(item["count"] > 0 for item in result)
        if mode == "peak":
            result.sort(key=lambda item: (item["max"] is None, -(item["max"] or 0)))
    excluded_counts = {}
    for point in excluded:
        reason = point["reason"]
        excluded_counts[reason] = excluded_counts.get(reason, 0) + 1
    return {
        "revision": room["revision"], "space_name": room["layout"]["room"]["name"],
        "metric": metric, "mode": mode, "from": start.isoformat(), "to": end.isoformat(),
        "requested_hours": hours, "window_clipped": span.total_seconds() < hours * 3600,
        "selected_total": len(series) + len(excluded), "with_samples": with_samples,
        "excluded_counts": excluded_counts, "excluded_points": excluded[:limit],
        "truncated": len(result) > limit or len(excluded) > limit,
        "binding_semantics": "current", "coverage_semantics": "unknown",
        "bucket_semantics": "left_closed_right_open_sparse" if mode == "trend" else None,
        "bucket_count": buckets if mode == "trend" else None, "series": result[:limit],
    }
