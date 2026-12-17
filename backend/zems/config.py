import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_RETENTION_DAYS = 7
ROOT = Path(os.environ["ZEMS_ROOT"]) if "ZEMS_ROOT" in os.environ else Path(__file__).resolve().parents[2]
CONFIGS = ROOT / "configs"


class WebOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    web_title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64,
                                               pattern=r"^[^\x00-\x1f\x7f]+$")] = "ZEMS · 机房环境监测"
    prefer_availability: bool = True
    device_offline_seconds: int = Field(default=90, ge=1)
    metric_stale_seconds: int = Field(default=90, ge=1)
    ws_idle_refresh_seconds: int = Field(default=20, ge=1, le=86400)


class Settings(BaseSettings, WebOptions):
    model_config = SettingsConfigDict(
        env_prefix="ZEMS_", env_file=(CONFIGS / "zems.env", CONFIGS / "secrets.env"),
        extra="forbid", hide_input_in_errors=True,
    )

    database_url: SecretStr
    retention_days: int = Field(default=DEFAULT_RETENTION_DAYS, ge=1, lt=datetime.now(timezone.utc).toordinal())

    @property
    def history_window(self) -> timedelta:
        return timedelta(days=self.retention_days)

    mqtt_host: str = "127.0.0.1"
    mqtt_port: int = Field(default=1883, ge=1, le=65535)
    mqtt_base_topic: str = "zigbee2mqtt"
    mqtt_client_id: str = Field(default="zems-ingest", min_length=1)
    mqtt_username: str | None = None
    mqtt_password: SecretStr | None = None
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
