import sqlalchemy as sa

from .catalog_v1 import columns
from sqlalchemy.dialects.postgresql import JSONB, UUID


metadata = sa.MetaData(naming_convention={"ix": "ix_%(column_0_label)s", "pk": "pk_%(table_name)s"})
utc = sa.DateTime(timezone=True)


def table(name, *columns, **kwargs):
    return sa.Table(name, metadata, *columns, **kwargs)


def id_column():
    return sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True)


devices = table(
    "devices", id_column(),
    sa.Column("ieee_address", sa.String(18), nullable=False, unique=True),
    sa.Column("name", sa.Text),
    sa.Column("manufacturer", sa.Text),
    sa.Column("model", sa.Text),
    sa.Column("discovered_at", utc, nullable=False),
    sa.Column("last_received_at", utc),
    sa.Column("bridge_seen_at", utc),
    sa.Column("archived_at", utc),
)
channels = table(
    "channels", id_column(),
    sa.Column("device_id", sa.ForeignKey("devices.id"), nullable=False),
    sa.Column("channel_id", sa.SmallInteger, nullable=False),
    sa.Column("name", sa.Text),
    sa.Column("description", sa.Text),
    sa.CheckConstraint("channel_id BETWEEN 0 AND 6", name="valid_channel"),
    sa.UniqueConstraint("device_id", "channel_id"),
    sa.UniqueConstraint("id", "device_id"),
)
sensors = table(
    "sensors", id_column(),
    sa.Column("device_id", sa.BigInteger, nullable=False),
    sa.Column("channel_id", sa.BigInteger, nullable=False),
    sa.Column("endpoint_id", sa.SmallInteger, nullable=False),
    sa.Column("name", sa.Text),
    sa.Column("discovered_at", utc, nullable=False),
    sa.Column("retired_at", utc),
    sa.ForeignKeyConstraint(["channel_id", "device_id"], ["channels.id", "channels.device_id"]),
    sa.CheckConstraint("endpoint_id BETWEEN 1 AND 224", name="valid_endpoint"),
    sa.UniqueConstraint("id", "device_id", "channel_id"),
)
sa.Index("uq_active_endpoint", sensors.c.device_id, sensors.c.endpoint_id, unique=True,
         postgresql_where=sensors.c.retired_at.is_(None))
catalog = table("metric_catalog", *columns())
metrics = table(
    "sensor_metrics", id_column(),
    sa.Column("sensor_id", sa.ForeignKey("sensors.id"), nullable=False),
    sa.Column("measurement_type", sa.String(24), sa.ForeignKey("metric_catalog.key", name="fk_metric_definition"), nullable=False),
    sa.Column("unit", sa.String(16), nullable=False),
    sa.Column("minimum", sa.Float, nullable=False),
    sa.Column("maximum", sa.Float, nullable=False),
    sa.Column("expected_interval_seconds", sa.Integer),
    sa.UniqueConstraint("sensor_id", "measurement_type"),
    sa.UniqueConstraint("id", "sensor_id"),
)
measurements = table(
    "measurements", id_column(),
    sa.Column("observed_at", utc, primary_key=True),
    sa.Column("metric_id", sa.BigInteger, nullable=False),
    sa.Column("sensor_id", sa.BigInteger, nullable=False),
    sa.Column("device_id", sa.BigInteger, nullable=False),
    sa.Column("channel_id", sa.BigInteger, nullable=False),
    sa.Column("value", sa.Float, nullable=False),
    sa.Column("sampled_at", utc),
    sa.Column("bridge_seen_at", utc),
    sa.Column("received_at", utc, nullable=False),
    sa.Column("quality", sa.String(24), nullable=False),
    sa.Column("time_source", sa.String(20), nullable=False),
    sa.Column("topic", sa.Text, nullable=False),
    sa.ForeignKeyConstraint(["metric_id", "sensor_id"], ["sensor_metrics.id", "sensor_metrics.sensor_id"]),
    sa.ForeignKeyConstraint(["sensor_id", "device_id", "channel_id"], ["sensors.id", "sensors.device_id", "sensors.channel_id"]),
    postgresql_partition_by="RANGE (observed_at)",
)
for name in ("metric_id", "sensor_id", "device_id", "channel_id"):
    sa.Index(f"ix_measurements_{name}_time", measurements.c[name], measurements.c.observed_at.desc(), measurements.c.id)
sa.Index("ix_measurements_retention", measurements.c.observed_at)
latest = table(
    "metric_latest",
    sa.Column("metric_id", sa.ForeignKey("sensor_metrics.id"), primary_key=True),
    sa.Column("quality", sa.String(24), primary_key=True),
    sa.Column("value", sa.Float, nullable=False),
    sa.Column("observed_at", utc, nullable=False),
    sa.Column("received_at", utc, nullable=False),
)
registry = table(
    "zigbee_registry",
    sa.Column("ieee_address", sa.String(18), primary_key=True),
    sa.Column("alias", sa.Text, index=True),
    sa.Column("registered", sa.Boolean, nullable=False),
    sa.Column("details", JSONB, nullable=False),
    sa.Column("updated_at", utc, nullable=False),
)
source_state = table(
    "source_state",
    sa.Column("subject", sa.Text, primary_key=True),
    sa.Column("kind", sa.String(24), primary_key=True),
    sa.Column("value", JSONB, nullable=False),
    sa.Column("received_at", utc, nullable=False),
    sa.Column("retained", sa.Boolean, nullable=False),
)
source_events = table(
    "source_events", id_column(),
    sa.Column("received_at", utc, nullable=False, index=True),
    sa.Column("kind", sa.String(32), nullable=False),
    sa.Column("subject", sa.Text, nullable=False),
    sa.Column("topic", sa.Text, nullable=False),
    sa.Column("value", JSONB, nullable=False),
)
mqtt_sessions = table(
    "mqtt_sessions",
    sa.Column("client_id", sa.Text, primary_key=True),
    sa.Column("generation", UUID(as_uuid=True), nullable=False),
)
receipts = table(
    "mqtt_receipts",
    sa.Column("client_id", sa.ForeignKey("mqtt_sessions.client_id"), primary_key=True),
    sa.Column("packet_id", sa.Integer, primary_key=True),
    sa.Column("generation", UUID(as_uuid=True), nullable=False),
    sa.Column("digest", sa.LargeBinary, nullable=False),
)
pending = table(
    "pending_alias_messages", id_column(),
    sa.Column("alias", sa.Text, nullable=False, index=True),
    sa.Column("topic", sa.Text, nullable=False),
    sa.Column("received_at", utc, nullable=False),
    sa.Column("retained", sa.Boolean, nullable=False),
    sa.Column("value", JSONB, nullable=False),
)
users = table(
    "users", id_column(),
    sa.Column("username", sa.String(64), nullable=False, unique=True),
    sa.Column("password_hash", sa.Text, nullable=False),
    sa.Column("role", sa.String(16), nullable=False),
    sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.true()),
    sa.CheckConstraint("role IN ('admin', 'viewer')", name="valid_user_role"),
)
web_sessions = table(
    "web_sessions",
    sa.Column("token_digest", sa.LargeBinary, primary_key=True),
    sa.Column("user_id", sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    sa.Column("expires_at", utc, nullable=False, index=True),
)
room_layouts = table(
    "room_layouts",
    sa.Column("slug", sa.String(48), primary_key=True),
    sa.Column("revision", sa.Integer, nullable=False),
    sa.Column("layout", JSONB, nullable=False),
    sa.Column("source", sa.Text),
    sa.Column("updated_at", utc, nullable=False),
)

cameras = table(
    "cameras", id_column(),
    sa.Column("name", sa.String(200), nullable=False),
    sa.Column("description", sa.Text, nullable=False, server_default=""),
    sa.Column("location", sa.String(200), nullable=False, server_default=""),
    sa.Column("manufacturer", sa.String(200), nullable=False, server_default=""),
    sa.Column("model", sa.String(200), nullable=False, server_default=""),
    sa.Column("probe_id", sa.String(128)),
    sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.true()),
    sa.Column("recording_enabled", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column("rtsp_url", sa.Text),
    sa.Column("management_url", sa.Text),
    sa.Column("channels", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    sa.Column("created_at", utc, nullable=False, server_default=sa.func.now()),
    sa.Column("updated_at", utc, nullable=False, server_default=sa.func.now()),
    sa.CheckConstraint("NOT recording_enabled OR enabled", name="camera_recording_requires_enabled"),
)
