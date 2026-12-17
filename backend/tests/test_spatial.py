import pytest
from pydantic import ValidationError

from zems.spatial import Space
from zems.web.layout import Layout


def test_space_without_monitoring():
    room = dict(name="Lab", width=6, depth=4, height=3)
    rack = dict(id="r1", kind="rack", name="Rack", x=1, y=0.5, width=1, depth=2, height=2, rotation=90)
    space = Space(room=room, objects=[rack])
    assert set(space.model_dump()) == {"room", "objects"}
    with pytest.raises(ValidationError, match="边界"):
        Space(room=room, objects=[dict(rack, rotation=0)])
    with pytest.raises(ValidationError, match="唯一"):
        Space(room=room, objects=[rack, rack])
    with pytest.raises(ValidationError, match="唯一"):
        Layout(**space.model_dump(), version=2, probes=[dict(id="r1", name="P", x=0, y=0, z=0)])
