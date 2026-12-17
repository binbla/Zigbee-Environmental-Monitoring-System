"""Read JSONC layout documents without treating comment markers in names as syntax."""
import json
from pathlib import Path

from .layout import Layout


def parse_layout(source: str) -> Layout:
    # Mask comments and trailing commas in place to keep JSON error coordinates.
    chars = list(source)
    i = 0
    previous = None
    trailing = None
    while i < len(source):
        if source[i] == '"':
            _, i = json.decoder.scanstring(source, i + 1)
            previous = i - 1
            trailing = None
            continue
        if source.startswith("//", i):
            end = i + 2
            while end < len(source) and source[end] not in "\r\n":
                end += 1
        elif source.startswith("/*", i):
            end = source.find("*/", i + 2)
            if end == -1:
                raise json.JSONDecodeError("块注释缺少 */", source, i)
            end += 2
        else:
            if source[i] not in " \t\r\n":
                if source[i] in "]}" and trailing is not None:
                    chars[trailing] = " "
                trailing = i if source[i] == "," and previous is not None and source[previous] not in "[{," else None
                previous = i
            i += 1
            continue
        for j in range(i, end):
            if chars[j] not in "\r\n":
                chars[j] = " "
        i = end
    return Layout.model_validate(json.loads("".join(chars)))


def load_template(folder: Path) -> tuple[Layout, str]:
    path = folder / "room.jsonc"
    if not path.exists():
        path = folder / "room.json"
    source = path.read_text(encoding="utf-8-sig")
    return parse_layout(source), source
