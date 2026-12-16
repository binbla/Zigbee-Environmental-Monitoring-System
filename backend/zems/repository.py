from datetime import datetime, timedelta, timezone
from hashlib import sha256
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from . import models as m
from .protocol import bridge_time, channel_number
from .db import ensure_partition, month_start


class Repository:
    def __init__(self, connection, window, catalog):
        self.catalog = catalog
        self.window = window
        self.db = connection

    def open_session(self, client_id, resumed):
        previous = self.db.scalar(sa.select(m.mqtt_sessions.c.generation).where(
            m.mqtt_sessions.c.client_id == client_id
        ))
        if resumed and previous is not None:
            return previous
        generation = uuid4()
        stmt = insert(m.mqtt_sessions).values(client_id=client_id, generation=generation)
        self.db.execute(stmt.on_conflict_do_update(
            index_elements=["client_id"], set_={"generation": generation}
        ))
        self.db.execute(m.receipts.delete().where(m.receipts.c.client_id == client_id))
        return generation

    def is_retry(self, packet, client_id, generation):
        if packet.qos == 0:
            return False
        digest = sha256(packet.topic.encode() + b"\0" + packet.payload).digest()
        key = sa.and_(m.receipts.c.client_id == client_id, m.receipts.c.packet_id == packet.packet_id)
        if packet.duplicate and self.db.scalar(sa.select(m.receipts.c.digest).where(
            key, m.receipts.c.generation == generation
        )) == digest:
            return True
        stmt = insert(m.receipts).values(
            client_id=client_id, packet_id=packet.packet_id, generation=generation, digest=digest
        )
        self.db.execute(stmt.on_conflict_do_update(
            index_elements=["client_id", "packet_id"],
            set_={"generation": generation, "digest": digest},
        ))
        return False

    def device(self, ieee, now, manufacturer=None, model=None):
        stmt = insert(m.devices).values(
            ieee_address=ieee, discovered_at=now, manufacturer=manufacturer, model=model,
        )
        changes = {key: value for key, value in {"manufacturer": manufacturer, "model": model}.items()
                   if value is not None}
        if changes:
            self.db.execute(stmt.on_conflict_do_update(index_elements=["ieee_address"], set_=changes))
        else:
            self.db.execute(stmt.on_conflict_do_nothing(index_elements=["ieee_address"]))
        return self.db.execute(sa.select(m.devices).where(m.devices.c.ieee_address == ieee)).one()

    def historical_sensor(self, device_id, endpoint, at):
        return self.db.execute(sa.select(m.sensors).where(
            m.sensors.c.device_id == device_id,
            m.sensors.c.endpoint_id == endpoint,
            m.sensors.c.discovered_at <= at,
            m.sensors.c.retired_at > at,
        )).first()

    def has_retired_metric(self, ieee, endpoint, kind, at):
        device_id = sa.select(m.devices.c.id).where(m.devices.c.ieee_address == ieee).scalar_subquery()
        sensor = self.historical_sensor(device_id, endpoint, at)
        return sensor is not None and self.db.scalar(sa.select(m.metrics.c.id).where(
            m.metrics.c.sensor_id == sensor.id, m.metrics.c.measurement_type == kind
        )) is not None

    def sensor(self, device_id, endpoint, now):
        active = self.db.execute(sa.select(m.sensors).where(
            m.sensors.c.device_id == device_id, m.sensors.c.endpoint_id == endpoint, m.sensors.c.retired_at.is_(None),
        )).first()
        if active is not None:
            return active
        number = channel_number(endpoint)
        self.db.execute(insert(m.channels).values(device_id=device_id, channel_id=number).on_conflict_do_nothing(
            index_elements=["device_id", "channel_id"]
        ))
        channel = self.db.scalar(sa.select(m.channels.c.id).where(
            m.channels.c.device_id == device_id, m.channels.c.channel_id == number,
        ))
        return self.db.execute(m.sensors.insert().values(
            device_id=device_id, channel_id=channel, endpoint_id=endpoint, discovered_at=now,
        ).returning(m.sensors)).one()

    def metric(self, sensor_id, kind):
        definition = self.catalog[kind]
        self.db.execute(insert(m.metrics).values(
            sensor_id=sensor_id, measurement_type=kind, unit=definition["unit"],
            minimum=definition["minimum"], maximum=definition["maximum"],
            expected_interval_seconds=definition["expected_interval_seconds"],
        ).on_conflict_do_nothing(index_elements=["sensor_id", "measurement_type"]))
        return self.db.scalar(sa.select(m.metrics.c.id).where(
            m.metrics.c.sensor_id == sensor_id, m.metrics.c.measurement_type == kind,
        ))

    def observe(self, packet, ieee, payload, values, mode):
        now = packet.received_at
        seen = bridge_time(payload.get("last_seen"), now)
        quality = "retained_snapshot" if packet.retained else (
            "reported" if mode == "reported" else "snapshot_unverified"
        )
        use_seen = quality == "reported" and seen is not None
        observed = seen if use_seen else now
        current = datetime.now(timezone.utc)
        if observed < current - self.window:
            return
        if not packet.retained and observed < month_start(current, -1):
            ensure_partition(self.db, month_start(observed.astimezone(timezone.utc), 0))
        device = self.device(ieee, now)
        if device.archived_at is not None:
            return
        if values and not packet.retained:
            self.db.execute(m.devices.update().where(m.devices.c.id == device.id).values(
                last_received_at=sa.func.greatest(m.devices.c.last_received_at, now),
                bridge_seen_at=sa.func.greatest(m.devices.c.bridge_seen_at, seen),
            ))
        for endpoint, kind, value in values:
            sensor = self.historical_sensor(device.id, endpoint, observed) if use_seen else None
            if sensor is not None and self.db.scalar(sa.select(m.metrics.c.id).where(
                m.metrics.c.sensor_id == sensor.id, m.metrics.c.measurement_type == kind
            )) is None:
                continue
            if sensor is None:
                sensor = self.sensor(device.id, endpoint, now)
            metric = self.metric(sensor.id, kind)
            if not packet.retained:
                self.db.execute(m.measurements.insert().values(
                    observed_at=observed, metric_id=metric, sensor_id=sensor.id,
                    device_id=device.id, channel_id=sensor.channel_id, value=value,
                    bridge_seen_at=seen, received_at=now, quality=quality,
                    time_source="bridge_seen" if use_seen else "received", topic=packet.topic,
                ))
            stmt = insert(m.latest).values(
                metric_id=metric, quality=quality, value=value, observed_at=observed, received_at=now,
            )
            self.db.execute(stmt.on_conflict_do_update(
                index_elements=["metric_id", "quality"],
                set_={key: stmt.excluded[key] for key in ("value", "observed_at", "received_at")},
                where=sa.tuple_(stmt.excluded.observed_at, stmt.excluded.received_at)
                >= sa.tuple_(m.latest.c.observed_at, m.latest.c.received_at),
            ))

    def event(self, packet, kind, subject, value):
        self.db.execute(m.source_events.insert().values(
            received_at=packet.received_at, topic=packet.topic, kind=kind, subject=subject, value=value,
        ))

    def state(self, packet, kind, subject, value, *, history=True):
        key = (m.source_state.c.kind == kind, m.source_state.c.subject == subject)
        old = self.db.execute(sa.select(m.source_state).where(*key)).first()
        if old is not None and packet.received_at < old.received_at:
            return
        if history and (old is None or old.value != value):
            self.event(packet, kind, subject, value)
        stmt = insert(m.source_state).values(
            subject=subject, kind=kind, value=value, received_at=packet.received_at,
            retained=packet.retained,
        )
        self.db.execute(stmt.on_conflict_do_update(
            index_elements=["subject", "kind"],
            set_={key: stmt.excluded[key] for key in ("value", "received_at", "retained")},
        ))

    def inventory(self, packet, entries):
        known = {row.ieee_address: row for row in self.db.execute(sa.select(m.registry))}
        for ieee, details in entries.items():
            previous = known.pop(ieee, None)
            if previous is not None and not details["interview_complete"]:
                if last_confirmed := confirmed_endpoints(previous.details):
                    details = {**details, "confirmed_endpoints": last_confirmed}
            if previous is None or not previous.registered or previous.details != details:
                stmt = insert(m.registry).values(
                    ieee_address=ieee, alias=details.get("friendly_name"), registered=True,
                    details=details, updated_at=packet.received_at,
                )
                self.db.execute(stmt.on_conflict_do_update(
                    index_elements=["ieee_address"],
                    set_={key: stmt.excluded[key] for key in ("alias", "registered", "details", "updated_at")},
                ))
                self.event(packet, "registry", ieee, {"registered": True, **details})
                if details.get("model_id") == "ZEMS-ZED" and details.get("type") == "EndDevice":
                    self.sync_discovered_endpoints(packet, ieee, details, previous)
        for ieee, previous in known.items():
            if previous.registered:
                self.db.execute(m.registry.update().where(m.registry.c.ieee_address == ieee).values(
                    registered=False, updated_at=packet.received_at
                ))
                self.event(packet, "registry", ieee, {"registered": False})

    def sync_discovered_endpoints(self, packet, ieee, details, previous):
        device = self.device(ieee, packet.received_at, details.get("manufacturer"), details["model_id"])
        if device.archived_at is not None or not details.get("interview_complete"):
            return
        current = endpoint_metrics(details, self.catalog)
        if previous is not None and confirmed_endpoints(previous.details) is not None:
            old = endpoint_metrics(previous.details, self.catalog)
            changed = [ep for ep, kinds in old.items() if kinds != current.get(ep)]
            if changed:
                self.db.execute(m.sensors.update().where(
                    m.sensors.c.device_id == device.id, m.sensors.c.retired_at.is_(None),
                    m.sensors.c.endpoint_id.in_(changed),
                ).values(retired_at=packet.received_at))
        for endpoint, kinds in current.items():
            sensor = self.sensor(device.id, endpoint, packet.received_at)
            for kind in kinds:
                self.metric(sensor.id, kind)

    def match_alias(self, alias, direct):
        rows = list(self.db.execute(sa.select(m.registry).where(
            m.registry.c.registered, m.registry.c.alias == alias
        )))
        if len(rows) > 1 or (rows and direct and rows[0].ieee_address != direct):
            return None, False
        if rows:
            return rows[0].ieee_address, True
        return direct, True

    def pending_alias(self, packet, alias, payload):
        expiry = packet.received_at - timedelta(minutes=2)
        self.db.execute(m.pending.delete().where(m.pending.c.received_at < expiry))
        newest = sa.select(m.pending.c.id).order_by(m.pending.c.id.desc()).offset(511).limit(1).scalar_subquery()
        self.db.execute(m.pending.delete().where(m.pending.c.id <= newest))
        self.db.execute(m.pending.insert().values(
            alias=alias, topic=packet.topic, received_at=packet.received_at,
            retained=packet.retained, value=payload,
        ))

    def found_pending(self, aliases, now):
        aliases = {alias for alias in aliases if alias}
        if not aliases:
            return []
        rows = list(self.db.execute(sa.select(m.pending).where(
            m.pending.c.alias.in_(aliases), m.pending.c.received_at >= now - timedelta(minutes=2),
        ).order_by(m.pending.c.id)))
        if rows:
            self.db.execute(m.pending.delete().where(m.pending.c.id.in_([row.id for row in rows])))
        return rows


def confirmed_endpoints(details):
    if details.get("interview_complete"):
        return details.get("endpoints", {})
    return details.get("confirmed_endpoints")


def endpoint_metrics(details, catalog):
    endpoints = confirmed_endpoints(details) or {}
    result = {}
    for endpoint, clusters in endpoints.items():
        kinds = {kind for kind, definition in catalog.items() if definition["cluster"] in clusters.get("input", [])}
        if 1 <= int(endpoint) <= 224 and kinds:
            result[int(endpoint)] = kinds
    return result
