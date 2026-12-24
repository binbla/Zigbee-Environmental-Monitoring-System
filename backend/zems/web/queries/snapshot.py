from collections import defaultdict
from datetime import datetime, timezone

import sqlalchemy as sa

from ... import models as m
from ...config import Settings, branding
from ..layout import MAX_PROBES
from .sources import primary_metrics


def is_fresh_metric(metric, now, stale_seconds):
    fresh_at = metric["observed_at"] if metric["quality"] == "reported" else metric["received_at"]
    return (metric["value"] is not None and metric["quality"] != "retained_snapshot"
            and fresh_at is not None and (now - fresh_at).total_seconds() <= stale_seconds)


def snapshot(connection, settings: Settings):
    now = datetime.now(timezone.utc)
    catalog = {row["key"]: dict(row) for row in connection.execute(
        sa.select(m.catalog).order_by(m.catalog.c.sort_order, m.catalog.c.key)
    ).mappings()}
    bridge = connection.execute(sa.select(m.source_state.c.value).where(
        m.source_state.c.subject == "bridge", m.source_state.c.kind == "bridge_state",
    )).scalar_one_or_none() or {}
    availability = {
        row.subject: row for row in connection.execute(sa.select(m.source_state).where(m.source_state.c.kind == "availability"))
    }
    registry = {row.ieee_address: row for row in connection.execute(sa.select(m.registry))}
    active_devices = [dict(row) for row in connection.execute(
        sa.select(m.devices).where(m.devices.c.archived_at.is_(None)).order_by(m.devices.c.id)
    ).mappings()]
    active_ids = [device["id"] for device in active_devices]
    channels = [dict(row) for row in connection.execute(
        sa.select(m.channels).where(m.channels.c.device_id.in_(active_ids)).order_by(m.channels.c.channel_id)
    ).mappings()]
    sensors = [dict(row) for row in connection.execute(
        sa.select(m.sensors).where(m.sensors.c.device_id.in_(active_ids)).order_by(
            m.sensors.c.endpoint_id, m.sensors.c.retired_at.desc().nulls_first(), m.sensors.c.id
        )
    ).mappings()]
    sensor_ids = [sensor["id"] for sensor in sensors]
    recent = (
        sa.select(m.latest)
        .distinct(m.latest.c.metric_id)
        .where(m.latest.c.observed_at >= now - settings.history_window)
        .order_by(
            m.latest.c.metric_id, m.latest.c.quality == "retained_snapshot",
            m.latest.c.observed_at.desc(), m.latest.c.received_at.desc(),
        )
        .subquery()
    )
    metrics = defaultdict(list)
    for row in connection.execute(
        sa.select(
            m.metrics.c.id, m.metrics.c.sensor_id, m.metrics.c.measurement_type, m.metrics.c.unit,
            m.metrics.c.id.in_(primary_metrics()).label("primary"),
            recent.c.value, recent.c.quality, recent.c.received_at, recent.c.observed_at,
        ).outerjoin(recent, m.metrics.c.id == recent.c.metric_id).where(m.metrics.c.sensor_id.in_(sensor_ids))
    ).mappings():
        definition = catalog[row["measurement_type"]]
        metrics[row["sensor_id"]].append(dict(row, label=definition["label"], decimals=definition["decimals"]))

    by_channel = defaultdict(list)
    for sensor in sensors:
        sensor["metrics"] = sorted(metrics[sensor["id"]], key=lambda item: catalog[item["measurement_type"]]["sort_order"])
        by_channel[sensor["channel_id"]].append(sensor)
    by_device = defaultdict(list)
    for channel in channels:
        channel["sensors"] = by_channel[channel["id"]]
        by_device[channel["device_id"]].append(channel)

    totals = {"online": 0, "offline": 0, "unknown": 0}
    samples = defaultdict(list)
    for device in active_devices:
        seen = device["last_received_at"]
        stated = availability.get(device["ieee_address"])
        status = "unknown"
        if bridge.get("state") == "online":
            if settings.prefer_availability and stated and (seen is None or stated.received_at >= seen):
                status = stated.value.get("state", "unknown")
            elif seen is not None:
                status = "online" if (now - seen).total_seconds() <= settings.device_offline_seconds else "offline"
        registered = registry.get(device["ieee_address"])
        device.update(
            status=status, channels=by_device[device["id"]],
            registered=bool(registered and registered.registered),
            zigbee_alias=registered.alias if registered else None,
        )
        totals[status] += 1
        if status == "online":
            for channel in device["channels"]:
                for sensor in channel["sensors"]:
                    if sensor["retired_at"] is not None:
                        continue
                    for metric in sensor["metrics"]:
                        if not metric["primary"]:
                            continue
                        if is_fresh_metric(metric, now, settings.metric_stale_seconds):
                            samples[metric["measurement_type"]].append(metric["value"])

    options = connection.execute(sa.select(m.source_state.c.value).where(
        m.source_state.c.subject == "bridge", m.source_state.c.kind == "bridge_info",
    )).scalar_one_or_none() or {}
    active = {metric["measurement_type"] for group in metrics.values() for metric in group if metric["primary"]}
    return {
        "catalog": [entry for key, entry in catalog.items() if key in active],
        **branding(settings), "generated_at": now, "retention_days": settings.retention_days,
        "metric_stale_seconds": settings.metric_stale_seconds,
        "room_probe_limit": MAX_PROBES,
        "room_revision": connection.scalar(sa.select(m.room_layouts.c.revision).where(
            m.room_layouts.c.slug == "main",
        )) or 0,
        "bridge": {"state": bridge.get("state", "unknown"), "version": options.get("version")},
        "totals": {**totals, "devices": len(active_devices), "channels": len(channels),
                   "sensors": sum(sensor["retired_at"] is None for sensor in sensors)},
        "ambient": {kind: sum(values) / len(values) if values else None
                    for kind in active for values in [samples[kind]]},
        "devices": active_devices,
    }
