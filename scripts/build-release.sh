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
cp -R configs/{README.md,room.json,alembic.ini,zems.env,secrets.env.example,systemd} "$out/configs/"
cp scripts/{install,uninstall}.sh README.md "$out/"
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
