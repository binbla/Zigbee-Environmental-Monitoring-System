"""Read-only queries over room probes and the current device snapshot."""
from collections import Counter

import sqlalchemy as sa

from ... import models
from .. import rooms
from .snapshot import is_fresh_metric, snapshot
from .sources import primary_metrics


def load_room(connection):
    return rooms.load_room(connection)


def _catalog(connection):
    return {row['key']: dict(row) for row in connection.execute(sa.select(models.catalog)).mappings()}


def _channels(snap):
    return {channel['id']: (device['status'], channel)
            for device in snap['devices'] for channel in device['channels']}


def _metrics(channel):
    return {m['measurement_type']: m for sensor in channel['sensors']
            if sensor['retired_at'] is None for m in sensor['metrics'] if m['primary']}


def _point_metric_keys(connection, channel_ids):
    result = {}
    if not channel_ids:
        return result
    rows = connection.execute(
        sa.select(models.sensors.c.channel_id, models.metrics.c.measurement_type)
        .select_from(models.metrics)
        .join(models.sensors, models.sensors.c.id == models.metrics.c.sensor_id)
        .join(models.devices, models.devices.c.id == models.sensors.c.device_id)
        .where(models.sensors.c.channel_id.in_(channel_ids), models.devices.c.archived_at.is_(None),
               models.metrics.c.id.in_(primary_metrics()))
        .order_by(models.metrics.c.measurement_type)
    )
    for channel_id, metric in rows:
        result.setdefault(channel_id, []).append(metric)
    return result


def list_points(connection, settings, *, name=None, offset=0, limit=20):
    room = load_room(connection)
    term = name.casefold() if name else None
    probes = [p for p in room["layout"]["probes"]
              if p["channel_id"] is not None and (not term or term in p["name"].casefold())]
    page = probes[offset:offset + limit]
    keys = _point_metric_keys(connection, [p["channel_id"] for p in page])
    return {"revision": room["revision"], "space_name": room["layout"]["room"]["name"],
            "points": [{"id": p["id"], "name": p["name"], "metrics": keys.get(p["channel_id"], [])} for p in page],
            "offset": offset, "limit": limit, "total": len(probes), "truncated": offset + limit < len(probes)}


def point_readings(connection, settings, *, probe_ids=None, metric, limit=10, order='layout'):
    if order not in ('layout', 'highest', 'lowest'):
        raise ValueError('unknown order')
    catalog = _catalog(connection)
    if metric not in catalog:
        raise ValueError(f'unknown metric: {metric}')
    room, snap = load_room(connection), snapshot(connection, settings)
    probes = room['layout']['probes']
    if probe_ids is not None:
        selected = set(probe_ids)
        missing = selected - {p['id'] for p in probes}
        if missing:
            raise ValueError(f'unknown probes: {sorted(missing)}')
        probes = [p for p in probes if p['id'] in selected]
    else:
        probes = [p for p in probes if p.get('channel_id') is not None]
    channels = _channels(snap)
    now = snap['generated_at']
    points = []
    for probe in probes:
        channel_id = probe.get('channel_id')
        status, channel = channels.get(channel_id, ('unknown', None))
        reading = _metrics(channel).get(metric) if channel else None
        reason = None
        if channel_id is None:
            reason = 'unbound'
        elif status != 'online':
            reason = status if status in ('offline', 'unknown') else 'unknown'
        elif not reading or reading['value'] is None:
            reason = 'no_data'
        elif reading['quality'] == 'retained_snapshot':
            reason = 'retained_snapshot'
        elif not is_fresh_metric(reading, now, snap['metric_stale_seconds']):
            reason = 'stale'
        point = {'id': probe['id'], 'name': probe['name'], 'channel_id': channel_id,
                 'position_m': {axis: probe[axis] for axis in ('x', 'y', 'z')},
                 'status': status, 'reason': reason, 'value': reading['value'] if reason is None else None,
                 'unit': reading['unit'] if reading else catalog[metric]['unit']}
        if reading:
            if reason is not None:
                point['last_value'] = reading['value']
            point.update(quality=reading['quality'], observed_at=reading['observed_at'],
                         received_at=reading['received_at'])
        points.append(point)
    counts = Counter(p['reason'] for p in points if p['reason'])
    if order != 'layout':
        direction = -1 if order == 'highest' else 1
        points.sort(key=lambda point: (point['reason'] is not None, direction * (point['value'] or 0)))
    return {'revision': room['revision'], 'space_name': room['layout']['room']['name'],
            'metric': metric, 'order': order,
            'generated_at': now.isoformat(), 'points': points[:limit], 'limit': limit,
            'selected_total': len(points), 'valid_total': len(points) - sum(counts.values()),
            'excluded_counts': dict(counts), 'truncated': len(points) > limit}
