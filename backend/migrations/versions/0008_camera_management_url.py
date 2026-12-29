"""Add optional camera management URL override."""
import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("cameras", sa.Column("management_url", sa.Text, nullable=True))


def downgrade():
    op.drop_column("cameras", "management_url")
