from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


MAX_PROBES = 256


class DocumentModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,39}$")]
Position = Annotated[float, Field(ge=0, le=60)]
Width = Annotated[float, Field(ge=0.03, le=60)]


class RoomSize(DocumentModel):
    name: Label
    width: float = Field(ge=1, le=60)
    depth: float = Field(ge=1, le=60)
    height: float = Field(ge=1, le=20)


class RoomItem(DocumentModel):
    id: Identifier
    kind: Literal["door", "ac", "rack", "switch", "desk", "chair", "kvm_cart", "fan"]
    name: Label
    x: Position
    y: Position
    z: Position = 0
    width: Width
    depth: Width
    height: Width
    rotation: Literal[0, 90, 180, 270] = 0


class RoomProbe(DocumentModel):
    id: Identifier
    name: Label
    channel_id: int | None = Field(default=None, ge=1, le=2**63 - 1)
    x: Position
    y: Position
    z: Position


class Layout(DocumentModel):
    version: Literal[2]
    room: RoomSize
    objects: list[RoomItem] = Field(max_length=100)
    probes: list[RoomProbe] = Field(max_length=MAX_PROBES)

    @model_validator(mode="after")
    def check_layout(self):
        members = [*self.objects, *self.probes]
        if len({member.id for member in members}) != len(members):
            raise ValueError("布局对象的 ID 必须唯一")
        bound = [probe.channel_id for probe in self.probes if probe.channel_id is not None]
        if len(set(bound)) != len(bound):
            raise ValueError("一个监测点只能绑定一个布点")
        for item in self.objects:
            w, d = (item.depth, item.width) if item.rotation in (90, 270) else (item.width, item.depth)
            if (item.x - w / 2 < -1e-8 or item.x + w / 2 > self.room.width + 1e-8
                or item.y - d / 2 < -1e-8 or item.y + d / 2 > self.room.depth + 1e-8
                or item.z + item.height > self.room.height + 1e-8):
                raise ValueError(f"{item.name} 超出了机房边界")
        for probe in self.probes:
            if probe.x > self.room.width or probe.y > self.room.depth or probe.z > self.room.height:
                raise ValueError(f"{probe.name} 超出了机房边界")
        return self


class LegacyProbe(DocumentModel):
    id: Identifier
    name: Label
    sensor_id: int | None = Field(default=None, ge=1, le=2**63 - 1)
    x: Position
    y: Position
    z: Position


class LegacyLayout(DocumentModel):
    version: Literal[1]
    room: RoomSize
    objects: list[RoomItem] = Field(max_length=100)
    probes: list[LegacyProbe] = Field(max_length=MAX_PROBES)


class SaveLayout(DocumentModel):
    revision: int = Field(ge=0, lt=2**31 - 1)
    layout: Layout | LegacyLayout = Field(discriminator="version")
