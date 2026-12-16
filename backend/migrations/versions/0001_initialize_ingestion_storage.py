"""initialize ingestion storage

Revision ID: 0001
Revises:
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'devices',
        sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column('ieee_address', sa.String(length=18), nullable=False),
        sa.Column('name', sa.Text(), nullable=True),
        sa.Column('manufacturer', sa.Text(), nullable=True),
        sa.Column('model', sa.Text(), nullable=True),
        sa.Column('discovered_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_received_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('bridge_seen_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('archived_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_devices')),
        sa.UniqueConstraint('ieee_address'),
    )
    op.create_table(
        'mqtt_sessions',
        sa.Column('client_id', sa.Text(), nullable=False),
        sa.Column('generation', sa.UUID(), nullable=False),
        sa.PrimaryKeyConstraint('client_id', name=op.f('pk_mqtt_sessions')),
    )
    op.create_table(
        'pending_alias_messages',
        sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column('alias', sa.Text(), nullable=False),
        sa.Column('topic', sa.Text(), nullable=False),
        sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('retained', sa.Boolean(), nullable=False),
        sa.Column('value', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_pending_alias_messages')),
    )
    op.create_index(op.f('ix_pending_alias_messages_alias'), 'pending_alias_messages', ['alias'], unique=False)
    op.create_table(
        'source_events',
        sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('kind', sa.String(length=32), nullable=False),
        sa.Column('subject', sa.Text(), nullable=False),
        sa.Column('topic', sa.Text(), nullable=False),
        sa.Column('value', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_source_events')),
    )
    op.create_index(op.f('ix_source_events_received_at'), 'source_events', ['received_at'], unique=False)
    op.create_table(
        'source_state',
        sa.Column('subject', sa.Text(), nullable=False),
        sa.Column('kind', sa.String(length=24), nullable=False),
        sa.Column('value', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('retained', sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint('subject', 'kind', name=op.f('pk_source_state')),
    )
    op.create_table(
        'zigbee_registry',
        sa.Column('ieee_address', sa.String(length=18), nullable=False),
        sa.Column('alias', sa.Text(), nullable=True),
        sa.Column('registered', sa.Boolean(), nullable=False),
        sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('ieee_address', name=op.f('pk_zigbee_registry')),
    )
    op.create_index(op.f('ix_zigbee_registry_alias'), 'zigbee_registry', ['alias'], unique=False)
    op.create_table(
        'channels',
        sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column('device_id', sa.BigInteger(), nullable=False),
        sa.Column('channel_id', sa.SmallInteger(), nullable=False),
        sa.Column('name', sa.Text(), nullable=True),
        sa.Column('description', sa.Text(), nullable=True),
        sa.CheckConstraint('channel_id BETWEEN 0 AND 6', name='valid_channel'),
        sa.ForeignKeyConstraint(['device_id'], ['devices.id'], ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_channels')),
        sa.UniqueConstraint('device_id', 'channel_id'),
        sa.UniqueConstraint('id', 'device_id'),
    )
    op.create_table(
        'mqtt_receipts',
        sa.Column('client_id', sa.Text(), nullable=False),
        sa.Column('packet_id', sa.Integer(), nullable=False),
        sa.Column('generation', sa.UUID(), nullable=False),
        sa.Column('digest', sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(['client_id'], ['mqtt_sessions.client_id'], ),
        sa.PrimaryKeyConstraint('client_id', 'packet_id', name=op.f('pk_mqtt_receipts')),
    )
    op.create_table(
        'sensors',
        sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column('device_id', sa.BigInteger(), nullable=False),
        sa.Column('channel_id', sa.BigInteger(), nullable=False),
        sa.Column('endpoint_id', sa.SmallInteger(), nullable=False),
        sa.Column('name', sa.Text(), nullable=True),
        sa.Column('discovered_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('retired_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint('endpoint_id BETWEEN 1 AND 224', name='valid_endpoint'),
        sa.ForeignKeyConstraint(['channel_id', 'device_id'], ['channels.id', 'channels.device_id'], ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_sensors')),
        sa.UniqueConstraint('id', 'device_id', 'channel_id'),
    )
    op.create_index('uq_active_endpoint', 'sensors', ['device_id', 'endpoint_id'], unique=True, postgresql_where=sa.text('retired_at IS NULL'))
    op.create_table(
        'sensor_metrics',
        sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column('sensor_id', sa.BigInteger(), nullable=False),
        sa.Column('measurement_type', sa.String(length=24), nullable=False),
        sa.Column('unit', sa.String(length=16), nullable=False),
        sa.Column('minimum', sa.Float(), nullable=False),
        sa.Column('maximum', sa.Float(), nullable=False),
        sa.Column('expected_interval_seconds', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['sensor_id'], ['sensors.id'], ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_sensor_metrics')),
        sa.UniqueConstraint('id', 'sensor_id'),
        sa.UniqueConstraint('sensor_id', 'measurement_type'),
    )
    op.create_table(
        'measurements',
        sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column('observed_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('metric_id', sa.BigInteger(), nullable=False),
        sa.Column('sensor_id', sa.BigInteger(), nullable=False),
        sa.Column('device_id', sa.BigInteger(), nullable=False),
        sa.Column('channel_id', sa.BigInteger(), nullable=False),
        sa.Column('value', sa.Float(), nullable=False),
        sa.Column('sampled_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('bridge_seen_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('quality', sa.String(length=24), nullable=False),
        sa.Column('time_source', sa.String(length=20), nullable=False),
        sa.Column('topic', sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(['metric_id', 'sensor_id'], ['sensor_metrics.id', 'sensor_metrics.sensor_id'], ),
        sa.ForeignKeyConstraint(['sensor_id', 'device_id', 'channel_id'], ['sensors.id', 'sensors.device_id', 'sensors.channel_id'], ),
        sa.PrimaryKeyConstraint('id', 'observed_at', name=op.f('pk_measurements')),
        postgresql_partition_by='RANGE (observed_at)',
    )
    op.create_index('ix_measurements_channel_id_time', 'measurements', ['channel_id', sa.literal_column('observed_at DESC'), 'id'], unique=False)
    op.create_index('ix_measurements_device_id_time', 'measurements', ['device_id', sa.literal_column('observed_at DESC'), 'id'], unique=False)
    op.create_index('ix_measurements_metric_id_time', 'measurements', ['metric_id', sa.literal_column('observed_at DESC'), 'id'], unique=False)
    op.create_index('ix_measurements_sensor_id_time', 'measurements', ['sensor_id', sa.literal_column('observed_at DESC'), 'id'], unique=False)
    op.create_table(
        'metric_latest',
        sa.Column('metric_id', sa.BigInteger(), nullable=False),
        sa.Column('quality', sa.String(length=24), nullable=False),
        sa.Column('value', sa.Float(), nullable=False),
        sa.Column('observed_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['metric_id'], ['sensor_metrics.id'], ),
        sa.PrimaryKeyConstraint('metric_id', 'quality', name=op.f('pk_metric_latest')),
    )


def downgrade():
    op.drop_table('metric_latest')
    op.drop_index('ix_measurements_sensor_id_time', table_name='measurements')
    op.drop_index('ix_measurements_metric_id_time', table_name='measurements')
    op.drop_index('ix_measurements_device_id_time', table_name='measurements')
    op.drop_index('ix_measurements_channel_id_time', table_name='measurements')
    op.drop_table('measurements')
    op.drop_table('sensor_metrics')
    op.drop_index('uq_active_endpoint', table_name='sensors', postgresql_where=sa.text('retired_at IS NULL'))
    op.drop_table('sensors')
    op.drop_table('mqtt_receipts')
    op.drop_table('channels')
    op.drop_index(op.f('ix_zigbee_registry_alias'), table_name='zigbee_registry')
    op.drop_table('zigbee_registry')
    op.drop_table('source_state')
    op.drop_index(op.f('ix_source_events_received_at'), table_name='source_events')
    op.drop_table('source_events')
    op.drop_index(op.f('ix_pending_alias_messages_alias'), table_name='pending_alias_messages')
    op.drop_table('pending_alias_messages')
    op.drop_table('mqtt_sessions')
    op.drop_table('devices')
