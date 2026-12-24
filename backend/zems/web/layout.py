from typing import Literal

from pydantic import Field, model_validator

from ..spatial import DocumentModel, Identifier, Label, Position, Space

MAX_PROBES = 256


class RoomProbe(DocumentModel):
    id: Identifier
    name: Label
    channel_id: int | None = Field(default=None, ge=1, le=2**63 - 1)
    x: Position
    y: Position
    z: Position


class Layout(Space):
    version: Literal[2]
    probes: list[RoomProbe] = Field(max_length=MAX_PROBES)

    @model_validator(mode="after")
    def check_layout(self):
        members = [*self.objects, *self.probes]
        if len({member.id for member in members}) != len(members):
            raise ValueError("布局对象的 ID 必须唯一")
        bound = [probe.channel_id for probe in self.probes if probe.channel_id is not None]
        if len(set(bound)) != len(bound):
            raise ValueError("一个监测点只能绑定一个布点")
        for probe in self.probes:
            if probe.x > self.room.width or probe.y > self.room.depth or probe.z > self.room.height:
                raise ValueError(f"{probe.name} 超出了空间边界")
        return self


class LegacyProbe(DocumentModel):
    id: Identifier
    name: Label
    sensor_id: int | None = Field(default=None, ge=1, le=2**63 - 1)
    x: Position
    y: Position
    z: Position


class LegacyLayout(Space):
    version: Literal[1]
    probes: list[LegacyProbe] = Field(max_length=MAX_PROBES)


class SaveLayout(DocumentModel):
    source: str | None = Field(default=None, max_length=200_000)
    revision: int = Field(ge=0, lt=2**31 - 1)
    layout: Layout | LegacyLayout = Field(discriminator="version")
