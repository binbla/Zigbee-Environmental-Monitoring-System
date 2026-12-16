"""One active endpoint per monitoring point and metric, independent of freshness."""
import sqlalchemy as sa

from ... import models as m


def primary_metrics():
    ranked = (
        sa.select(
            m.metrics.c.id,
            sa.func.row_number().over(
                partition_by=(m.sensors.c.channel_id, m.metrics.c.measurement_type),
                order_by=m.sensors.c.endpoint_id,
            ).label("position"),
        )
        .join(m.sensors, m.metrics.c.sensor_id == m.sensors.c.id)
        .where(m.sensors.c.retired_at.is_(None))
        .subquery()
    )
    return sa.select(ranked.c.id).where(ranked.c.position == 1)
