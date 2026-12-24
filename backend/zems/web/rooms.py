import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.dialects.postgresql import insert

from .. import models as m
from ..config import CONFIGS
from .auth import require_origin, require_user
from .layout_source import load_template, parse_layout
from .layout import Layout, LegacyLayout, SaveLayout
from pydantic import ValidationError


DEFAULT, TEMPLATE = load_template(CONFIGS)
router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_user)])
KEY = "main"


def convert_layout(connection, layout, *, existing=False):
    if isinstance(layout, Layout):
        return layout
    data = layout.model_dump()
    data["version"] = 2
    ids = [p.sensor_id for p in layout.probes if p.sensor_id is not None]
    mapping = dict(connection.execute(sa.select(m.sensors.c.id, m.sensors.c.channel_id).where(
        m.sensors.c.id.in_(ids)
    )).tuples().all())
    used = set()
    for probe in data["probes"]:
        sensor = probe.pop("sensor_id")
        point = mapping.get(sensor)
        if sensor is not None and (point is None or point in used):
            if not existing:
                raise HTTPException(422, "旧布局的传感器不存在或多个布点对应同一监测点")
            point = None
        probe["channel_id"] = point
        used.add(point)
    try:
        return Layout.model_validate(data)
    except ValidationError as error:
        raise HTTPException(422, "请检查旧布局的坐标和物件 ID") from error


def load_room(connection, *, include_source=False):
    table = m.room_layouts.c
    columns = [table.revision, table.layout]
    if include_source:
        columns.append(table.source)
    found = connection.execute(sa.select(*columns).where(
        table.slug == KEY,
    )).mappings().one_or_none()
    if not found:
        return {"revision": 0, "layout": DEFAULT.model_dump(), **({"source": TEMPLATE} if include_source else {})}
    data = found["layout"]
    if data["version"] == 1:
        data = convert_layout(connection, LegacyLayout.model_validate(data), existing=True).model_dump()
    return {**found, "layout": data}


@router.get("/room")
def read_room(request: Request, include_source: bool = False, user=Depends(require_user)):
    editable = include_source and user["role"] == "admin"
    with request.app.state.engine.connect() as connection:
        return load_room(connection, include_source=editable)


@router.put("/room")
def save_room(request: Request, body: SaveLayout, user=Depends(require_user)):
    require_origin(request)
    if user["role"] != "admin":
        raise HTTPException(403, "只有管理员可以保存空间布局")
    if body.source is not None:
        try:
            if "\x00" in body.source or parse_layout(body.source) != body.layout:
                raise ValueError
        except (ValueError, RecursionError) as error:
            raise HTTPException(422, "JSONC 原文无效或与布局不一致") from error
    with request.app.state.engine.begin() as connection:
        layout = convert_layout(connection, body.layout)
        bound = {probe.channel_id for probe in layout.probes if probe.channel_id is not None}
        values = {"source": body.source, "revision": body.revision + 1, "layout": layout.model_dump(mode="json"), "updated_at": sa.func.now()}
        known = set(connection.scalars(sa.select(m.channels.c.id).where(m.channels.c.id.in_(bound))))
        if known != bound:
            raise HTTPException(422, "绑定的监测点不存在，请重新选择")
        if body.revision == 0:
            statement = insert(m.room_layouts).values(slug=KEY, **values).on_conflict_do_nothing()
        else:
            statement = m.room_layouts.update().where(
                m.room_layouts.c.slug == KEY, m.room_layouts.c.revision == body.revision,
            ).values(**values)
        result = connection.execute(
            statement.returning(m.room_layouts.c.revision, m.room_layouts.c.layout)
        ).mappings().one_or_none()
    if result is None:
        raise HTTPException(409, "布局已被更新，请重新载入后再编辑")
    return {**result, **({"source": body.source} if body.source is not None else {})}
