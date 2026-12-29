"""Camera configuration API. Source URLs are private to the backend."""
from urllib.parse import urlsplit
from typing import Literal

from . import camera_access

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .. import models as m
from .auth import require_origin, require_user
from .rooms import load_room

MAX_CAMERAS = 64
MAX_RECORDING_CAMERAS = 8
router = APIRouter(prefix="/api/v1/cameras")


class AccessInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    scheme: Literal["rtsp", "rtsps"]
    host: str = Field(min_length=1, max_length=253)
    port: int = Field(ge=1, le=65535)
    username: str = Field(max_length=1024)
    resource: str = Field(max_length=4096)
    password: str | None = Field(default=None, max_length=1024)


class CameraInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    location: str = Field(default="", max_length=200)
    manufacturer: str = Field(default="", max_length=200)
    model: str = Field(default="", max_length=200)
    probe_id: str | None = Field(default=None, max_length=128)
    enabled: bool = True
    recording_enabled: bool = False
    rtsp_url: str | None = Field(default=None, max_length=4096)
    management_url: str | None = Field(default=None, max_length=4096)
    access: AccessInput | None = None

    @field_validator("management_url")
    @classmethod
    def valid_management(cls, value):
        return camera_access.management(value)

    @field_validator("rtsp_url")
    @classmethod
    def valid_url(cls, value):
        if value is None:
            return value
        try:
            if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value):
                raise ValueError()
            parsed = urlsplit(value)
            if parsed.scheme.lower() not in ("rtsp", "rtsps") or not parsed.hostname or parsed.port == 0 or parsed.fragment:
                raise ValueError()
        except ValueError:
            raise ValueError("无效的 RTSP 地址") from None
        return value


def get_camera(connection, id):
    return connection.execute(sa.select(m.cameras).where(m.cameras.c.id == id)).mappings().one_or_none()


def camera_sources(connection):
    columns = (m.cameras.c.id, m.cameras.c.enabled, m.cameras.c.recording_enabled, m.cameras.c.rtsp_url)
    return connection.execute(sa.select(*columns).order_by(m.cameras.c.id)).mappings().all()


def public(row, is_admin=False):
    result = dict(row)
    source = result.pop("rtsp_url")
    access = camera_access.parse(source)
    override = result.pop("management_url", None)
    result["source_configured"] = bool(source)
    result["management_url"] = override or camera_access.default_management(access)
    if is_admin:
        result["access"] = access
        result["management_url_override"] = override
    return result


def admin(request: Request, user=Depends(require_user)):
    require_origin(request)
    if user["role"] != "admin":
        raise HTTPException(403, "只有管理员可以修改摄像头")


async def body_data(request: Request, _admin=Depends(admin)):
    try:
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError()
        return data
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(422, "请求格式无效") from None


def validate(data, old=None):
    try:
        if "access" in data and "rtsp_url" in data:
            raise ValueError()
        parsed = CameraInput.model_validate(data).model_dump()
        access = parsed.pop("access")
        if "access" in data:
            parsed["rtsp_url"] = camera_access.assemble(access, old)
        return parsed
    except camera_access.PasswordTargetChanged:
        raise HTTPException(422, "连接目标已更改，请输入新密码") from None
    except (ValidationError, ValueError):
        raise HTTPException(422, "摄像头配置无效") from None


def check(connection, data, camera_id=None):
    if data["recording_enabled"] and not data["rtsp_url"]:
        raise HTTPException(422, "启用录像需要先配置 RTSP 地址")
    if data["recording_enabled"] and not data["enabled"]:
        raise HTTPException(422, "启用录像需要先启用摄像头")
    if data["probe_id"] is not None:
        probes = load_room(connection)["layout"]["probes"]
        if data["probe_id"] not in {p["id"] for p in probes}:
            raise HTTPException(422, "布局布点不存在")
    if data["recording_enabled"]:
        query = sa.select(sa.func.count()).select_from(m.cameras).where(m.cameras.c.recording_enabled.is_(True))
        if camera_id is not None:
            query = query.where(m.cameras.c.id != camera_id)
        if connection.scalar(query) >= MAX_RECORDING_CAMERAS:
            raise HTTPException(409, "启用录像的摄像头数量已达上限")


def lock(connection):
    connection.execute(sa.text("LOCK TABLE cameras IN SHARE ROW EXCLUSIVE MODE"))


@router.get("")
def list_cameras(request: Request, user=Depends(require_user)):
    with request.app.state.engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
        names = {probe["id"]: probe["name"] for probe in load_room(connection)["layout"]["probes"]}
        rows = connection.execute(sa.select(m.cameras).order_by(m.cameras.c.id)).mappings()
        return [{**public(row, user["role"] == "admin"), "probe_name": names.get(row["probe_id"])} for row in rows]


@router.post("", status_code=201)
def create_camera(request: Request, payload=Depends(body_data)):
    data = validate(payload)
    with request.app.state.engine.begin() as connection:
        lock(connection)
        if connection.scalar(sa.select(sa.func.count()).select_from(m.cameras)) >= MAX_CAMERAS:
            raise HTTPException(409, "摄像头数量已达上限")
        check(connection, data)
        row = connection.execute(m.cameras.insert().values(**data).returning(m.cameras)).mappings().one()
        return public(row, True)


@router.patch("/{camera_id}")
def update_camera(camera_id: int, request: Request, changes=Depends(body_data)):
    with request.app.state.engine.begin() as connection:
        lock(connection)
        row = get_camera(connection, camera_id)
        if row is None:
            raise HTTPException(404, "摄像头不存在")
        original = {key: row[key] for key in CameraInput.model_fields if key != "access"}
        if "access" in changes:
            original.pop("rtsp_url")
        data = validate({**original, **changes}, row["rtsp_url"])
        check(connection, data, camera_id)
        result = connection.execute(m.cameras.update().where(m.cameras.c.id == camera_id).values(
            **data, updated_at=sa.func.now()).returning(m.cameras)).mappings().one()
        return public(result, True)


@router.delete("/{camera_id}")
def delete_camera(camera_id: int, request: Request, _admin=Depends(admin)):
    with request.app.state.engine.begin() as connection:
        lock(connection)
        result = connection.execute(m.cameras.delete().where(m.cameras.c.id == camera_id))
        if not result.rowcount:
            raise HTTPException(404, "摄像头不存在")
    return {"ok": True}
