"""Register environmental measurement definitions."""
import sqlalchemy as sa
from alembic import op
from zems.catalog_v1 import SEEDS, columns

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    catalog = op.create_table("metric_catalog", *columns())
    op.bulk_insert(catalog, SEEDS)
    op.create_foreign_key("fk_metric_definition", "sensor_metrics", "metric_catalog", ["measurement_type"], ["key"])


def downgrade():
    op.drop_constraint("fk_metric_definition", "sensor_metrics", type_="foreignkey")
    op.drop_table("metric_catalog")
