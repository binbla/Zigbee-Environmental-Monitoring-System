from datetime import timedelta

from . import models as m
from .config import DEFAULT_RETENTION_DAYS


DEFAULT_WINDOW = timedelta(days=DEFAULT_RETENTION_DAYS)
EXPIRING_STATES = ("availability", "bridge_health", "linkquality", "ota")


def purge_expired(connection, now, window=DEFAULT_WINDOW):
    cutoff = now - window
    counts = {}
    for table, condition in (
        (m.measurements, m.measurements.c.observed_at < cutoff),
        (m.source_events, m.source_events.c.received_at < cutoff),
        (m.latest, m.latest.c.observed_at < cutoff),
        (m.source_state, (m.source_state.c.received_at < cutoff) & m.source_state.c.kind.in_(EXPIRING_STATES)),
    ):
        counts[table.name] = connection.execute(table.delete().where(condition)).rowcount
    return counts
