#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $(uname -sm) == "Linux x86_64" ]]
if grep -Eiq 'ZEMS_(DATABASE_URL|MQTT_USERNAME|MQTT_PASSWORD)[[:space:]]*=' configs/zems.env; then
    echo '禁止将机密字段写入公共配置' >&2
    exit 1
fi
uv sync --locked
version=$(uv run --locked zems --version)
[[ $(node -p "require('./frontend/package.json').version") == "$version" ]] || {
    echo '前后端版本号不一致' >&2
    exit 1
}
name=zems-$version-linux-x86_64
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
out=$stage/$name
mkdir -p "$out"/{backend/migrations/versions,configs,frontend} dist
npm --prefix frontend ci --no-audit --no-fund
npm --prefix frontend run build
cp -R frontend/dist "$out/frontend/"
cp backend/migrations/{env.py,script.py.mako} "$out/backend/migrations/"
cp backend/migrations/versions/*.py "$out/backend/migrations/versions/"
cp -R configs/{README.md,room.jsonc,alembic.ini,zems.env,secrets.env.example,systemd} "$out/configs/"
# Channel IDs belong to the source database only.
uv run --locked python - "$out/configs/room.jsonc" <<'PYTHON'
from pathlib import Path
import sys
from zems.web.layout_source import parse_layout

path = Path(sys.argv[1])
layout = parse_layout(path.read_text(encoding="utf-8-sig"))
for probe in layout.probes:
    probe.channel_id = None
# Never distribute operator comments or site-specific bindings.
path.write_text("// ZEMS 房间布局，单位为米。channel_id 为 null 表示未绑定。\n"
                + layout.model_dump_json(indent=2) + "\n", encoding="utf-8")
PYTHON
cp scripts/{install,uninstall,update}.sh scripts/update.py README.md "$out/"
mkdir -p "$out/docs"
cp docs/{development,database,room-layout,deployment}.md "$out/docs/"
cc -Wall -Wextra -Werror -O2 -static -s scripts/launcher.c -o "$out/zems"
uv export --locked --no-dev --no-emit-project --no-header >"$out/requirements.txt"
mkdir "$stage/source"
cp pyproject.toml "$stage/source/"
mkdir "$stage/source/backend"
cp -R backend/zems "$stage/source/backend/"
uv build "$stage/source" --wheel --out-dir "$out"
rm -f "$out/.gitignore"
tar -C "$stage" -czf "dist/$name.tar.gz" "$name"
(cd dist && sha256sum "$name.tar.gz" | tee "$name.tar.gz.sha256")
