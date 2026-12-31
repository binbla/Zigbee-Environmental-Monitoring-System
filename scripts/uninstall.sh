#!/usr/bin/env bash
set -euo pipefail
root=$HOME/.local/share/zems
bin=$HOME/.local/bin/zems
units=$HOME/.config/systemd/user
[[ $EUID != 0 && ! -L $root && -f $root/.zems-installed ]] || { echo '没有找到用户安装标记'; exit 1; }
ask() {
    local answer=''
    read -r -p "$1 [y/N] " answer || return 1
    [[ $answer == y || $answer == Y ]]
}
if [[ $(cat "$root/.zems-installed") == systemd ]]; then
    if [[ $(readlink "$units/zems.target" || :) == "$root/configs/systemd/zems.target" ]]; then
        systemctl --user stop zems.target
        systemctl --user disable zems.target
    fi
    for f in "$root"/configs/systemd/zems*; do
        file=$units/${f##*/}
        if [[ $(readlink "$file" || :) == "$f" ]]; then rm -- "$file"; fi
    done
    systemctl --user daemon-reload
else
    echo '请确认手工启动的 Web 和采集进程已退出。'
fi
for name in ${!ZEMS_@}; do unset "$name"; done
if [[ -f $root/.launcher.sha256 ]] && sha256sum --status -c "$root/.launcher.sha256"; then
    if ask '永久清除外接数据库内的 ZEMS 表和数据？'; then "$bin" clear; fi
    rm -- "$bin"
fi
if ask '同时删除本次安装的 configs（包括机密、证书与布局模板）？'; then
    rm -rf -- "$root/configs"
else
    touch "$root/.zems-kept"
    echo "配置已保留在 $root/configs"
fi
cd "$HOME"
rm -rf -- "$root"/{.venv,python,python-bin,backend,frontend,docs,doc}
rm -f -- "$root"/{.zems-installed,.launcher.sha256,README.md,uninstall.sh,update.sh,update.py}
rmdir "$root" 2>/dev/null || true
echo '卸载完成，外部 PostgreSQL 服务、MQTT 与 uv 未改动。'
