#!/usr/bin/env bash
set -euo pipefail
umask 077
cd -- "$(dirname -- "$0")"
root=$HOME/.local/share/zems
bin=$HOME/.local/bin/zems
units=$HOME/.config/systemd/user
mode=${1:-systemd}
[[ $mode == systemd || $mode == --no-systemd ]] || { echo "Usage: $0 [--no-systemd]"; exit 2; }
fail() { echo "$*" >&2; exit 1; }
[[ $EUID != 0 && $(uname -sm) == 'Linux x86_64' ]] || fail '请用 Linux x86_64 普通用户安装'
[[ -x ./zems && -f requirements.txt ]] || fail '请先执行 scripts/build-release.sh，再从解压的发布目录运行 ./install.sh'
command -v uv >/dev/null || fail '请先准备 uv'
[[ ! -e $bin && ! -L $bin ]] || fail "$bin 已存在，请先卸载旧版本"
[[ ! -L $root && ( ! -e $root || -f $root/.zems-kept ) ]] || fail "$root 已存在，请检查目录或运行已安装的卸载脚本"
if [[ $mode == systemd ]]; then
    systemctl --user show-environment >/dev/null || fail '无法连接用户 systemd'
    for f in configs/systemd/zems*; do
        unit=${f##*/}
        [[ ! -e $units/$unit && ! -L $units/$unit ]] || fail "单元冲突 $unit"
        [[ -z $(systemctl --user show -p FragmentPath --value "$unit" 2>/dev/null || :) ]] || fail "已存在 $unit"
    done
fi
cfg=configs
if [[ -f $root/.zems-kept ]]; then
    cfg=$root/configs
    echo "沿用已有配置 $cfg"
fi
[[ -s $cfg/secrets.env ]] || fail "先执行 install -m 600 configs/secrets.env.example configs/secrets.env 并填写数据库连接"
chmod 600 "$cfg/secrets.env"
install -d -m 700 "$root"
install -m 700 uninstall.sh update.sh update.py "$root/"
printf '%s\n' "$mode" > "$root/.zems-installed"
rm -f "$root/.zems-kept"
trap 'echo "安装未完成，可用 $root/uninstall.sh 回收文件" >&2' ERR
mkdir -p "$root/configs"
cp -R backend frontend docs README.md "$root/"
cp -R configs/systemd configs/alembic.ini configs/README.md configs/secrets.env.example "$root/configs/"
if [[ $cfg == configs ]]; then
    cp configs/{zems.env,secrets.env,room.jsonc} "$root/configs/"
    for pem in configs/*.pem; do [[ ! -f $pem ]] || cp "$pem" "$root/configs/"; done
fi
export UV_PYTHON_INSTALL_DIR=$root/python UV_PYTHON_BIN_DIR=$root/python-bin UV_NO_CACHE=1
uv venv --no-config --python 3.14 "$root/.venv"
py=$root/.venv/bin/python
uv pip install --no-config --python "$py" --require-hashes --only-binary :all: -r requirements.txt
uv pip install --no-config --python "$py" --no-deps ./*.whl
# Services and installer must use the same credentials, even from a developer shell.
for name in ${!ZEMS_@}; do unset "$name"; done
./zems migrate
mkdir -p "$HOME/.local/bin"
install -m 755 zems "$bin"
sha256sum "$bin" >"$root/.launcher.sha256"
if [[ $mode == systemd ]]; then
    mkdir -p "$units"
    for template in configs/systemd/zems*; do
        f=$root/$template
        [[ ${f##*/} == zems.target ]] || ln -s "$f" "$units/"
    done
    systemctl --user daemon-reload
    systemctl --user enable --now "$root/configs/systemd/zems.target"
    for unit in zems-web.service zems-ingest.service zems-clean.timer; do
        systemctl --user is-active --quiet "$unit"
    done
else
    echo "跳过 systemd。请在两个终端分别运行 $bin web 和 $bin ingest，并安排每分钟运行 $bin maintain --retention-only"
fi
cat <<HELP
ZEMS 已安装。访问地址见上方连接检查。
首次创建管理员    $bin user admin
添加只读账号      $bin user observer --role viewer
配置和机密        $root/configs/
检查连接和入口    $bin check
检查新版本        $bin update --check
在线更新          $bin update
文档              $root/README.md
卸载              $root/uninstall.sh
HELP
if [[ $mode == systemd ]]; then
    echo '状态    systemctl --user status zems-{web,ingest}.service zems-clean.timer'
    echo '日志    journalctl --user -u zems-web -u zems-ingest -f'
    echo '重启    systemctl --user restart zems.target'
fi
