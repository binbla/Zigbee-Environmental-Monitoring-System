from datetime import datetime, timedelta, timezone
from math import ceil
from typing import Annotated, Literal

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from .. import models as m
from .auth import require_origin, require_user
from .queries import history, snapshot


router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_user)])
RANGES = {"15m": 900, "1h": 3600, "6h": 21600, "24h": 86400, "7d": 604800, "30d": 2592000}
RESOURCES = {"devices": m.devices, "channels": m.channels}


class Rename(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=400)


@router.get("/snapshot")
def read_snapshot(request: Request):
    with request.app.state.engine.connect() as connection:
        return snapshot(connection.execution_options(isolation_level="REPEATABLE READ"), request.app.state.preferences.current)


@router.get("/history")
def read_history(
    request: Request,
    period: Literal["15m", "1h", "6h", "24h", "7d", "30d", "all"] = "1h",
    start: AwareDatetime | None = None,
    end: AwareDatetime | None = None,
    device_id: int | None = Query(default=None, ge=1),
    channel_id: int | None = Query(default=None, ge=1),
    sensor_id: int | None = Query(default=None, ge=1),
    statistics: bool = False,
    averages: bool = False,
    average_channel_ids: Annotated[list[Annotated[int, Field(gt=0)]] | None, Query(max_length=64)] = None,
    average_only: bool = False,
):
    now = datetime.now(timezone.utc)
    if (start is None) != (end is None):
        raise HTTPException(422, "自定义区间需要开始和结束时间")
    to_time = min(end, now) if end else now
    window = request.app.state.preferences.current.history_window
    duration = window if period == "all" else timedelta(seconds=RANGES[period])
    from_time = max(start or (to_time - duration), now - window)
    if from_time >= to_time:
        raise HTTPException(422, f"时间区间超出 {window.days} 天保留范围或顺序错误")
    seconds = max(3, ceil((to_time - from_time).total_seconds() / 360))
    with request.app.state.engine.connect() as connection:
        return history(
            connection.execution_options(isolation_level="REPEATABLE READ"),
            from_time, to_time, seconds, device_id=device_id,
            channel_id=channel_id, sensor_id=sensor_id, statistics=statistics, averages=averages,
            average_channel_ids=average_channel_ids, average_only=average_only,
        )


@router.patch("/resources/{kind}/{resource_id}")
def update_resource(
    request: Request, kind: Literal["devices", "channels"], resource_id: int, body: Rename,
    user=Depends(require_user),
):
    require_origin(request)
    if user["role"] != "admin":
        raise HTTPException(403, "只有管理员可以编辑设备资料")
    table = RESOURCES[kind]
    changes = {key: (value.strip() or None if value else None)
               for key, value in body.model_dump(exclude_unset=True).items()}
    if not changes or (kind != "channels" and "description" in changes):
        raise HTTPException(422, "没有可更新的字段")
    with request.app.state.engine.begin() as connection:
        connection.execute(sa.text("SELECT pg_advisory_xact_lock(72461182)"))
        result = connection.execute(
            table.update().where(table.c.id == resource_id).values(**changes).returning(table.c.id, table.c.name)
        ).mappings().one_or_none()
    if result is None:
        raise HTTPException(404, "记录不存在")
    return dict(result)
