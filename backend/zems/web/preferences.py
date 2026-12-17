"""Admin-editable Web settings. Never serialize the deployment Settings object."""
import hashlib
import os
import ssl
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, field_validator
from starlette.concurrency import run_in_threadpool

from ..config import CONFIGS, MQTT_TRANSPORT, Settings, WebOptions, branding
from .auth import require_origin, require_user


router = APIRouter(prefix="/api/v1")


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: str
    values: WebOptions
    confirm_retention: bool = False

    @field_validator("values", mode="before")
    @classmethod
    def complete_values(cls, value):
        if not isinstance(value, dict) or set(value) != set(WebOptions.model_fields):
            raise ValueError("请提交完整的系统设置")
        return WebOptions.model_validate(value, strict=True)


def public_values(settings: Settings):
    values = settings.model_dump(include=set(WebOptions.model_fields))
    if settings.mqtt_ca_file and Path(settings.mqtt_ca_file).parent == CONFIGS:
        values["mqtt_ca_file"] = Path(settings.mqtt_ca_file).name
    return WebOptions.model_validate(values)


class Preferences:
    def __init__(self, defaults: Settings, path: Path):
        self.defaults = defaults
        self.path = path
        self.lock = Lock()
        self.current = defaults.with_overrides(path)
        self.started = self.current

    def describe(self):
        values = public_values(self.current)
        return {"values": values, "defaults": public_values(self.defaults),
                "configured": {"database_url": bool(self.defaults.database_url),
                               "mqtt_username": bool(self.defaults.mqtt_username),
                               "mqtt_password": bool(self.defaults.mqtt_password)},
                "web_restart": any(getattr(self.started, key) != getattr(values, key)
                                   for key in ("web_host", "web_port", "web_origin", "secure_cookie")),
                "revision": hashlib.sha256(values.model_dump_json().encode()).hexdigest()}

    def save(self, change: Change):
        with self.lock:
            return self._save(change)

    def _save(self, change: Change):
        if change.revision != self.describe()["revision"]:
            raise HTTPException(409, "设置已被修改，请重新加载后再编辑")
        defaults = public_values(self.defaults).model_dump()
        values = change.values.model_dump()
        overrides = {k: v for k, v in values.items() if defaults[k] != v}
        if values["retention_days"] < self.current.retention_days and not change.confirm_retention:
            raise HTTPException(422, "缩短保留期将清除超期数据，请确认后保存")
        if (self.defaults.mqtt_username or self.defaults.mqtt_password) and MQTT_TRANSPORT.intersection(overrides):
            raise HTTPException(422, "已有 MQTT 凭据，连接目标和 TLS 需要在服务器修改")
        if ca := overrides.get("mqtt_ca_file"):
            path = CONFIGS / ca
            if Path(ca).name != ca or path.suffix != ".pem" or path.is_symlink() or not path.is_file():
                raise HTTPException(422, "请选择 configs 目录中的 PEM 证书文件")
            try:
                ssl.create_default_context(cafile=str(path))
            except (OSError, ValueError) as error:
                raise HTTPException(422, "无法使用该 CA 证书") from error
        if overrides:
            with NamedTemporaryFile(dir=self.path.parent, delete=False) as tmp:
                try:
                    tmp.write(WebOptions(**overrides).model_dump_json(exclude_unset=True, indent=2).encode())
                    tmp.flush()
                    os.fsync(tmp.fileno())
                    os.replace(tmp.name, self.path)
                finally:
                    Path(tmp.name).unlink(missing_ok=True)
        else:
            self.path.unlink(missing_ok=True)
        self.current = self.defaults.with_overrides(self.path)
        return self.describe()


def admin(user=Depends(require_user)):
    if user["role"] != "admin":
        raise HTTPException(403, "只有管理员可以管理系统设置")


@router.get("/site")
def site(request: Request):
    return branding(request.app.state.preferences.current)


@router.get("/settings", dependencies=[Depends(admin)])
def read_settings(request: Request):
    return request.app.state.preferences.describe()


@router.put("/settings", dependencies=[Depends(admin)])
async def update_settings(request: Request, change: Change):
    require_origin(request)
    try:
        result = await run_in_threadpool(request.app.state.preferences.save, change)
    except OSError as error:
        raise HTTPException(500, "无法写入 configs/web.json，请检查目录权限和可用空间") from error
    request.app.state.live.pending.set()
    return result
