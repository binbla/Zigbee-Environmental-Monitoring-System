"""Add camera channels and preserve existing sources."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB
from urllib.parse import urlsplit

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("cameras", sa.Column("channels", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")))
    connection = op.get_bind()
    cameras = sa.table("cameras", sa.column("id", sa.BigInteger), sa.column("rtsp_url", sa.Text), sa.column("channels", JSONB))
    for row in connection.execute(sa.select(cameras.c.id, cameras.c.rtsp_url).where(cameras.c.rtsp_url.is_not(None))):
        p = urlsplit(row.rtsp_url)
        resource = p.path + ('?' + p.query if p.query else '')
        connection.execute(cameras.update().where(cameras.c.id == row.id).values(channels=[{"id": "1", "name": "通道 1", "streams": [{"id": "main", "resource_path": resource}]}]))


def downgrade():
    op.drop_column("cameras", "channels")
