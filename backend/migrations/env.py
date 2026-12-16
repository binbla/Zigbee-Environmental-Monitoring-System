import sqlalchemy as sa
from alembic import context

from zems.config import Settings
from zems.db import make_engine
from zems.models import metadata


def include_object(obj, name, type_, reflected, compare_to):
    # Monthly partitions are provisioned by zems-maintain.
    return not (
        type_ == "table" and reflected and compare_to is None
        and name.startswith("measurements_")
    )


def run():
    settings = Settings()
    if context.is_offline_mode():
        context.configure(
            dialect_name="postgresql", target_metadata=metadata,
            literal_binds=True, dialect_opts={"paramstyle": "named"},
        )
        with context.begin_transaction():
            context.run_migrations()
        return

    existing = context.config.attributes.get("connection")
    if existing is not None:
        context.configure(connection=existing, target_metadata=metadata, include_object=include_object)
        context.run_migrations()
        return

    engine = make_engine(settings)
    with engine.begin() as connection:
        connection.execute(sa.text("SELECT pg_advisory_xact_lock(72461182)"))
        context.configure(connection=connection, target_metadata=metadata, include_object=include_object)
        with context.begin_transaction():
            context.run_migrations()


run()
