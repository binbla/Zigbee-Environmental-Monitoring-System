"""Store the editable rack and probe layout."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "room_layouts",
        sa.Column("slug", sa.String(48), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("layout", postgresql.JSONB, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("slug", name="pk_room_layouts"),
    )
    op.execute("""
        CREATE TRIGGER zems_console_changed AFTER INSERT OR UPDATE OR DELETE ON room_layouts
        FOR EACH STATEMENT EXECUTE FUNCTION zems_notify_console()
    """)


def downgrade():
    op.drop_table("room_layouts")
