"""Initial catalog schema and seeds shared by migration 0005 and test fixtures.

Keep this version frozen. Extend installed catalogs with subsequent migrations.
"""
import sqlalchemy as sa


def columns():
    return (
        sa.Column("key", sa.String(24), primary_key=True),
        sa.Column("label", sa.String(64), nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("cluster", sa.String(60), nullable=False, unique=True),
        sa.Column("unit", sa.String(16), nullable=False),
        sa.Column("minimum", sa.Float, nullable=False),
        sa.Column("maximum", sa.Float, nullable=False),
        sa.Column("scale_min", sa.Float, nullable=False),
        sa.Column("scale_max", sa.Float, nullable=False),
        sa.Column("decimals", sa.SmallInteger, nullable=False),
        sa.Column("expected_interval_seconds", sa.Integer),
        sa.Column("heat_model", sa.String(32)),
        sa.Column("sort_order", sa.Integer, nullable=False),
        sa.CheckConstraint("key ~ '^[a-z][a-z0-9_]{0,23}$'", name="valid_metric_key"),
        sa.CheckConstraint("minimum <= scale_min AND scale_min < scale_max AND scale_max <= maximum AND "
                           "minimum > '-Infinity'::float8 AND maximum < 'Infinity'::float8", name="metric_bounds"),
        sa.CheckConstraint("decimals BETWEEN 0 AND 6 AND expected_interval_seconds > 0", name="metric_precision"),
    )


SEEDS = [
    dict(key="temperature", label="温度", description="监测点空气温度", cluster="msTemperatureMeasurement",
         unit="°C", minimum=-40, maximum=125, scale_min=16, scale_max=32, decimals=1,
         expected_interval_seconds=3, heat_model="idw", sort_order=10),
    dict(key="humidity", label="相对湿度", description="空气相对湿度百分比", cluster="msRelativeHumidity",
         unit="% RH", minimum=0, maximum=100, scale_min=20, scale_max=80, decimals=1,
         expected_interval_seconds=3, heat_model="idw", sort_order=20),
    dict(key="co2", label="二氧化碳", description="空气中 CO₂ 的体积分数，按 ppm 上报", cluster="msCO2",
         unit="ppm", minimum=0, maximum=1000000, scale_min=400, scale_max=1600, decimals=0,
         expected_interval_seconds=None, heat_model="idw", sort_order=30),
]
