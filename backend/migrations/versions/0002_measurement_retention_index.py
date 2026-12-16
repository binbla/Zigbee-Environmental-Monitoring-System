"""Index measurements by retention timestamp."""
from alembic import op


revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ix_measurements_retention", "measurements", ["observed_at"])


def downgrade():
    op.drop_index("ix_measurements_retention", table_name="measurements")
