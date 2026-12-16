#!/usr/bin/env bash
set -euo pipefail
umask 077
root=$HOME/.local/share/zems
cd -- "$(dirname -- "$0")"
[[ $EUID != 0 && ! -L $root && -f $root/.zems-installed ]] || {
    echo '请用安装 ZEMS 发布版的普通用户运行' >&2
    exit 1
}
for name in ${!ZEMS_@}; do unset "$name"; done
exec "$root/.venv/bin/python" -I ./update.py "$@"
