import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_RETENTION_DAYS = 7
ROOT = Path(os.environ["ZEMS_ROOT"]) if "ZEMS_ROOT" in os.environ else Path(__file__).resolve().parents[2]
CONFIGS = ROOT / "configs"


class WebOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    web_title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64,
                                               pattern=r"^[^\x00-\x1f\x7f]+$")] = "ZEMS · 环境监测"
    web_subtitle: Annotated[str, StringConstraints(strip_whitespace=True, max_length=96,
                                                  pattern=r"^[^\x00-\x1f\x7f]*$")] = "环境监测系统"
    brand_title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=64,
                                                 pattern=r"^[^\x00-\x1f\x7f]*$")] = ""
    prefer_availability: bool = True
    device_offline_seconds: int = Field(default=90, ge=1)
    metric_stale_seconds: int = Field(default=90, ge=1)
    ws_idle_refresh_seconds: int = Field(default=20, ge=1, le=86400)

    retention_days: int = Field(default=DEFAULT_RETENTION_DAYS, ge=1, lt=datetime.now(timezone.utc).toordinal())

    mqtt_host: str = "127.0.0.1"
    mqtt_port: int = Field(default=1883, ge=1, le=65535)
    mqtt_base_topic: str = "zigbee2mqtt"
    mqtt_client_id: str = Field(default="zems-ingest", min_length=1)
    mqtt_tls: bool = False
    mqtt_ca_file: str | None = None
    mqtt_session_seconds: int = Field(default=86_400, ge=60, le=604_800)
    telemetry_mode: Literal["snapshot", "reported"] = "snapshot"
    web_host: str = Field(default="127.0.0.1", min_length=1)
    web_port: int = Field(default=8765, ge=1, le=65535)
    web_origin: str | None = None
    secure_cookie: bool = False

    @field_validator("mqtt_base_topic")
    @classmethod
    def validate_base_topic(cls, topic: str) -> str:
        if not topic or any(not part for part in topic.split("/")) or any(c in topic for c in "#+\x00"):
            raise ValueError("use a literal MQTT topic prefix")
        return topic

    @field_validator("web_host", "mqtt_host")
    @classmethod
    def host_only(cls, value):
        if not value or any(c.isspace() or c in "/@?#\\\x00" for c in value):
            raise ValueError("请填写主机名或 IP，不含协议、端口或路径")
        if ":" in value:
            from ipaddress import IPv6Address
            IPv6Address(value)
        return value

    @field_validator("web_origin")
    @classmethod
    def origin_only(cls, value):
        if not value:
            return None
        parts = urlsplit(value)
        if (parts.scheme not in ("https", "http") or not parts.hostname or parts.username is not None
                or parts.path not in ("", "/") or parts.query or parts.fragment or parts.port == 0
                or any(c.isspace() for c in value)):
            raise ValueError("请填写完整的 HTTP 或 HTTPS 来源，不含路径和账号")
        return value.rstrip("/")


class Settings(BaseSettings, WebOptions):
    model_config = SettingsConfigDict(
        env_prefix="ZEMS_", env_file=(CONFIGS / "zems.env", CONFIGS / "secrets.env"),
        extra="forbid", hide_input_in_errors=True,
    )

    camera_storage_dir: Path | None = None

    ai_chat_url: str | None = None
    ai_model: str | None = None
    ai_api_key: SecretStr | None = None

    @field_validator("ai_chat_url")
    @classmethod
    def validate_ai_url(cls, value):
        if not value:
            return None
        parts = urlsplit(value)
        if (parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None
                or parts.password is not None or parts.query or parts.fragment or any(c.isspace() for c in value)):
            raise ValueError("invalid AI chat URL")
        return value

    database_url: SecretStr
    mqtt_username: str | None = None
    mqtt_password: SecretStr | None = None

    @property
    def history_window(self) -> timedelta:
        return timedelta(days=self.retention_days)

    @field_validator("mqtt_ca_file")
    @classmethod
    def resolve_ca(cls, value):
        return str(CONFIGS / value) if value else None

    @field_validator("database_url")
    @classmethod
    def validate_database(cls, value):
        from sqlalchemy.engine import make_url
        from sqlalchemy.exc import ArgumentError

        try:
            url = make_url(value.get_secret_value())
        except (ArgumentError, ValueError):
            raise ValueError("invalid PostgreSQL URL") from None
        if url.drivername != "postgresql+psycopg" or not url.database:
            raise ValueError("provide a dedicated postgresql+psycopg database")
        return value

    def with_overrides(self, path=CONFIGS / "web.json"):
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            return self
        options = WebOptions.model_validate_json(data, strict=True)
        overrides = options.model_dump(exclude_unset=True)
        if self.mqtt_username or self.mqtt_password:
            if MQTT_TRANSPORT.intersection(overrides):
                raise ValueError("启用 MQTT 凭据前，请将连接地址和 TLS 配置移至 zems.env 并清除对应网页覆盖项")
        if overrides.get("mqtt_ca_file"):
            overrides["mqtt_ca_file"] = self.resolve_ca(overrides["mqtt_ca_file"])
        return self.model_copy(update=overrides)


MQTT_TRANSPORT = {"mqtt_host", "mqtt_port", "mqtt_tls", "mqtt_ca_file"}


def branding(settings):
    return {key: getattr(settings, key) for key in ("web_title", "web_subtitle", "brand_title")}
