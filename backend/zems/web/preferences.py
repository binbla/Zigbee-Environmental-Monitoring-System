"""Admin-editable Web settings. Never serialize the deployment Settings object."""
import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, field_validator
from starlette.concurrency import run_in_threadpool

from ..config import Settings, WebOptions
from .auth import require_origin, require_user


router = APIRouter(prefix="/api/v1")


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: str
    values: WebOptions

    @field_validator("values", mode="before")
    @classmethod
    def complete_values(cls, value):
        if not isinstance(value, dict) or set(value) != set(WebOptions.model_fields):
            raise ValueError("请提交完整的网站和监控设置")
        return WebOptions.model_validate(value, strict=True)


def public_values(settings: Settings):
    return WebOptions.model_validate(settings.model_dump(include=set(WebOptions.model_fields)))


class Preferences:
    def __init__(self, defaults: Settings, path: Path):
        self.defaults = defaults
        self.path = path
        self.lock = Lock()
        self.current = defaults
        if path.exists():
            data = path.read_bytes()
            values = WebOptions.model_validate_json(data, strict=True)
            self.current = defaults.model_copy(update=values.model_dump(include=values.model_fields_set))

    def describe(self):
        values = public_values(self.current)
        return {"values": values, "defaults": public_values(self.defaults),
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
        self.current = self.defaults.model_copy(update=overrides)
        return self.describe()


def admin(user=Depends(require_user)):
    if user["role"] != "admin":
        raise HTTPException(403, "只有管理员可以管理系统设置")


@router.get("/site")
def site(request: Request):
    return {"web_title": request.app.state.preferences.current.web_title}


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
