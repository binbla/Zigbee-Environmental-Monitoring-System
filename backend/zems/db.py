import argparse
import logging
from datetime import datetime, timedelta, timezone

import sqlalchemy as sa

from .config import Settings
from .models import pending
from .retention import DEFAULT_WINDOW, purge_expired


def make_engine(settings):
    return sa.create_engine(
        settings.database_url.get_secret_value(),
        pool_pre_ping=True, hide_parameters=True,
        connect_args={"connect_timeout": 4, "options": "-c statement_timeout=8000 -c timezone=UTC"},
    )


def month_start(value, offset):
    year, month = divmod(value.year * 12 + value.month - 1 + offset, 12)
    return datetime(year, month + 1, 1, tzinfo=timezone.utc)


def ensure_partition(connection, start):
    """Call under the ingestion/maintenance advisory lock."""
    end = month_start(start, 1)
    name = f"measurements_{start:%Y_%m}"
    if connection.scalar(sa.text("SELECT to_regclass(:name)"), {"name": name}) is None:
        connection.exec_driver_sql(
            f"CREATE TABLE {name} PARTITION OF measurements "
            f"FOR VALUES FROM ('{start.isoformat()}') TO ('{end.isoformat()}')"
        )


def maintain(connection, now, window=DEFAULT_WINDOW):
    # All literals below come exclusively from UTC calendar arithmetic.
    connection.execute(sa.text("SELECT pg_advisory_xact_lock(72461182)"))
    for offset in (-1, 0, 1):
        ensure_partition(connection, month_start(now, offset))
    purge_expired(connection, now, window)
    connection.execute(pending.delete().where(pending.c.received_at < now - timedelta(minutes=2)))


def main():
    parser = argparse.ArgumentParser(description="Maintain ZEMS PostgreSQL storage")
    parser.add_argument("--retention-only", action="store_true", help="purge expired history without changing partitions")
    args = parser.parse_args()
    settings = Settings().with_overrides()
    engine = make_engine(settings)
    with engine.begin() as connection:
        now = datetime.now(timezone.utc)
        if args.retention_only:
            removed = purge_expired(connection, now, settings.history_window)
        else:
            maintain(connection, now, settings.history_window)
            removed = {}
    if any(removed.values()):
        logging.basicConfig(level=logging.INFO)
        logging.info("Removed expired ZEMS records: %s", removed)
