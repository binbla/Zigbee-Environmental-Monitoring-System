"""Add console users, sessions and transactional realtime notifications."""
import sqlalchemy as sa
from alembic import op


revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

WATCHED_TABLES = ("metric_latest", "devices", "channels", "sensors", "sensor_metrics", "source_state", "web_sessions")


def upgrade():
    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger, sa.Identity(), nullable=False),
        sa.Column("username", sa.String(64), nullable=False),
        sa.Column("password_hash", sa.Text, nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("enabled", sa.Boolean, server_default=sa.true(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("username"),
        sa.CheckConstraint("role IN ('admin', 'viewer')", name="valid_user_role"),
    )
    op.create_table(
        "web_sessions",
        sa.Column("token_digest", sa.LargeBinary, nullable=False),
        sa.Column("user_id", sa.BigInteger, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("token_digest", name="pk_web_sessions"),
    )
    op.create_index("ix_web_sessions_expires_at", "web_sessions", ["expires_at"])
    op.execute("""
        CREATE FUNCTION zems_notify_console() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM pg_notify('zems_changed', '');
            RETURN NULL;
        END;
        $$
    """)
    for name in WATCHED_TABLES:
        op.execute(f"""
            CREATE TRIGGER zems_console_changed AFTER INSERT OR UPDATE OR DELETE ON {name}
            FOR EACH STATEMENT EXECUTE FUNCTION zems_notify_console()
        """)


def downgrade():
    for name in WATCHED_TABLES:
        op.execute(f"DROP TRIGGER zems_console_changed ON {name}")
    op.execute("DROP FUNCTION zems_notify_console()")
    op.drop_table("web_sessions")
    op.drop_table("users")
