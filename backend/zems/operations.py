"""Deployment operations. Never create or drop an external database."""
import os

from alembic import command
from alembic.config import Config
import sqlalchemy as sa

from .config import CONFIGS, ROOT, Settings
from .db import make_engine, maintain
from .models import metadata


def migration_config():
    config = Config(str(CONFIGS / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "backend/migrations").replace("%", "%%"))
    return config


def check():
    from .web.layout import Layout

    from .web.preferences import Preferences

    settings = Preferences(Settings(), CONFIGS / "web.json").current
    Layout.model_validate_json((CONFIGS / "room.json").read_bytes())
    if settings.mqtt_tls and settings.mqtt_ca_file:
        import ssl
        ssl.create_default_context(cafile=settings.mqtt_ca_file)
    with make_engine(settings).connect() as conn:
        if conn.dialect.server_version_info < (14,):
            raise SystemExit("PostgreSQL 14+ required")
        name, schema = conn.execute(sa.text("select current_database(), current_schema()")).one()
        print(f"PostgreSQL {name} / {schema} OK")
    print(f"网站标题 {settings.web_title}")
    print(f"历史保留 {settings.retention_days} 天")
    print(f"优先使用 availability {settings.prefer_availability}，节点超时 {settings.device_offline_seconds} 秒，"
          f"读数有效期 {settings.metric_stale_seconds} 秒，WebSocket 空闲刷新 {settings.ws_idle_refresh_seconds} 秒")
    print(settings.web_origin or f"http://{settings.web_host}:{settings.web_port}")


def migrate():
    check()
    command.upgrade(migration_config(), "head")
    settings = Settings()
    with make_engine(settings).begin() as conn:
        maintain(conn, conn.scalar(sa.select(sa.func.now())), settings.history_window)


def clear():
    engine = make_engine(Settings())
    with engine.begin() as conn:
        conn.execute(sa.text("SELECT pg_advisory_xact_lock(72461182)"))
        db, schema, host = conn.execute(sa.text(
            "select current_database(), current_schema(), inet_server_addr()"
        )).one()
        if not set(metadata.tables).issubset(sa.inspect(conn).get_table_names(schema=schema)):
            raise SystemExit("无法确认完整 ZEMS 表结构，已取消清理")
        print(f"目标 {host or engine.url.query.get('host', 'local')} / {db} / {schema}")
        print("将永久删除 ZEMS 表、分区、账号、历史数据和布局。保留数据库和角色。")
        print(f"输入 DELETE {db}.{schema} 确认清理，回车取消 >> ", end="", flush=True)
        # The calling shell still needs stdin for its separate configuration prompt.
        with os.fdopen(0, "rb", buffering=0, closefd=False) as prompt:
            confirmation = prompt.readline(512).rstrip(b"\r\n")
        if confirmation != f"DELETE {db}.{schema}".encode():
            print("已保留数据库内容")
            return
        cfg = migration_config()
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "base")
        conn.exec_driver_sql("DROP TABLE alembic_version")
    print("ZEMS 数据已清理")
