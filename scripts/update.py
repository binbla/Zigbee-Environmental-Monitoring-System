"""Standalone updater, also usable from an unpacked release on older installs."""
import argparse
import fcntl
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.request import urlopen

RELEASES = "https://github.com/binbla/Zigbee-Environmental-Monitoring-System/releases"
ROOT = Path.home() / ".local/share/zems"
BIN = Path.home() / ".local/bin/zems"
UNITS = ("zems-web.service", "zems-ingest.service", "zems-clean.timer")
FILES = (".venv", "backend", "frontend", "docs", "README.md", "uninstall.sh",
         "update.sh", "update.py", "configs/systemd", "configs/alembic.ini",
         "configs/secrets.env.example", ".launcher.sha256")
RETIRED_FILES = ("docs", "configs/README.md")


def version(value):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value):
        raise ValueError(f"不支持的版本号 {value}")
    return tuple(map(int, value.split(".")))


def latest():
    with urlopen(RELEASES + "/latest", timeout=20) as response:
        prefix = RELEASES + "/tag/v"
        if not response.url.startswith(prefix):
            raise ValueError("没有找到 vX.Y.Z 正式版标签")
        tag = response.url[len(prefix):]
        version(tag)
        return tag


def fetch(url, path, limit):
    with urlopen(url, timeout=90) as response, path.open("xb") as out:
        if not response.url.startswith("https://"):
            raise ValueError("下载必须使用 HTTPS")
        while chunk := response.read(1024 * 1024):
            if out.tell() + len(chunk) > limit:
                raise ValueError("附件超过大小限制")
            out.write(chunk)


def download(folder, target):
    version(target)
    name = f"zems-{target}-linux-x86_64"
    archive = folder / (name + ".tar.gz")
    checksum = folder / (archive.name + ".sha256")
    url = f"{RELEASES}/download/v{target}/{archive.name}"
    fetch(url + ".sha256", checksum, 4096)
    digest, filename = checksum.read_text().split()
    if filename != archive.name or not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("校验文件与发布包不匹配")
    fetch(url, archive, 256 << 20)
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError("SHA256 校验失败")
    with tarfile.open(archive, "r:gz") as package:
        total = 0
        for member in package:
            total += member.size
            path = Path(member.name)
            if (not path.parts or path.parts[0] != name or ".." in path.parts
                    or not (member.isfile() or member.isdir()) or total > 1024 << 20):
                raise ValueError("发布包目录或文件类型异常")
            package.extract(member, folder, filter="data")
    return folder / name


def output(*cmd, **kwargs):
    return subprocess.check_output(cmd, text=True, **kwargs).strip()


def run(*cmd, **kwargs):
    subprocess.run(cmd, check=True, **kwargs)


def prepare(stage, target):
    env = dict(os.environ, UV_PYTHON_INSTALL_DIR=str(ROOT / "python"),
               UV_PYTHON_BIN_DIR=str(ROOT / "python-bin"), UV_NO_CACHE="1",
               ZEMS_ROOT=str(stage))
    py = stage / ".venv/bin/python"
    run("uv", "venv", "--no-config", "--relocatable", "--python", sys._base_executable,
        stage / ".venv", env=env)
    install = ("uv", "pip", "install", "--no-config", "--python", py)
    run(*install, "--require-hashes", "--only-binary", ":all:", "-r", stage / "requirements.txt", env=env)
    run(*install, "--no-deps", stage / f"zems-{target}-py3-none-any.whl", env=env)
    for path in (ROOT / "configs").iterdir():
        if path.name in ("zems.env", "secrets.env", "room.json", "room.jsonc", "web.json") or path.suffix == ".pem":
            shutil.copyfile(path, stage / "configs" / path.name)
    # The old installation keeps its files during the swap. Validate its actual template.
    if (ROOT / "configs/room.json").exists() and not (ROOT / "configs/room.jsonc").exists():
        (stage / "configs/room.jsonc").unlink(missing_ok=True)
    if output(py, "-I", "-m", "zems.cli", "--version", env=env) != target:
        raise ValueError("安装包版本不一致")
    run(py, "-I", "-m", "zems.cli", "check", env=env)
    (stage / ".launcher.sha256").write_text(hashlib.sha256((stage / "zems").read_bytes()).hexdigest()
                                            + "  " + str(BIN) + "\n")
    for item in FILES + ("frontend/dist/index.html",):
        if not (stage / item).exists():
            raise ValueError(f"发布包缺少 {item}")
    return output(py, "-I", "-c", """
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from zems.operations import migration_config, make_engine, Settings
scripts = ScriptDirectory.from_config(migration_config())
with make_engine(Settings()).connect() as conn:
    current = MigrationContext.configure(conn).get_current_revision()
    head = scripts.get_current_head()
    if not current or not head:
        raise SystemExit('无法确认 ZEMS 数据库版本')
    list(scripts.iterate_revisions(head, current))
    if current != head:
        print(f'{current} → {head}')
""", env=env)


def systemctl(*args):
    run("systemctl", "--user", *args)


def active(unit):
    return subprocess.run(["systemctl", "--user", "is-active", "--quiet", unit]).returncode == 0


def start():
    systemctl("daemon-reload")
    systemctl("start", "zems.target")
    time.sleep(2)
    for unit in UNITS:
        if not active(unit):
            raise RuntimeError(f"{unit} 启动失败")


def replace(stage, managed, migration):
    backup = ROOT / ".update-backup"
    backup.mkdir(mode=0o700)
    changed = []
    migrating = False
    try:
        if managed:
            systemctl("stop", "zems.target")
        for item in (*FILES, *RETIRED_FILES, "zems"):
            dest = BIN if item == "zems" else ROOT / item
            old = backup / item
            old.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                dest.rename(old)
            changed.append((dest, old))
            if item not in RETIRED_FILES:
                (stage / item).rename(dest)
        if migration:
            migrating = True
            run(BIN, "migrate")
        run(BIN, "check")
        if managed:
            start()
    except BaseException:
        if managed:
            systemctl("stop", "zems.target")
        if migrating:
            print(f"已尝试数据库迁移，服务保持停止。旧程序保存在 {backup}，请核实数据库版本后恢复。", file=sys.stderr)
            raise
        for dest, old in reversed(changed):
            if dest.exists():
                dest.rename(stage / old.relative_to(backup))
            if old.exists():
                old.rename(dest)
        if managed:
            start()
        print("已恢复更新前的程序文件。", file=sys.stderr)
        shutil.rmtree(backup)
        raise
    shutil.rmtree(backup)


def main():
    parser = argparse.ArgumentParser(description="从 GitHub Releases 更新 ZEMS")
    parser.add_argument("--check", action="store_true", help="只查询最新正式版本")
    args = parser.parse_args()
    with (ROOT / ".zems-installed").open() as marker:
        fcntl.flock(marker, fcntl.LOCK_EX | fcntl.LOCK_NB)
        current, target = output(BIN, "--version"), latest()
        print(f"当前 v{current}，GitHub 最新正式版 v{target}")
        if version(target) <= version(current):
            print("没有更高版本。")
            return
        print(f"{RELEASES}/tag/v{target}")
        if args.check:
            return
        mode = marker.read().strip()
        if mode not in ("systemd", "--no-systemd") or (ROOT / ".update-backup").exists():
            raise RuntimeError("安装状态异常或上次更新未完成，请先检查安装目录")
        managed = mode == "systemd"
        run("sha256sum", "--check", ROOT / ".launcher.sha256")
        if managed:
            for unit in ("zems.target", *UNITS):
                if not active(unit):
                    raise RuntimeError(f"{unit} 未运行，请先核对服务状态")
        else:
            print("手工托管时请先停止 Web、采集及定期清理，更新后自行启动。")
        if input("确认下载并更新？[y/N] ").strip().lower() != "y":
            return
        with tempfile.TemporaryDirectory(dir=ROOT, prefix=".update-") as work:
            stage = download(Path(work), target)
            migration = prepare(stage, target)
            if migration and input(f"数据库迁移 {migration}，确认已备份并继续？[y/N] ").strip().lower() != "y":
                return
            replace(stage, managed, migration)
        print(f"已更新到 v{target}，请刷新浏览器。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, EOFError, ValueError, RuntimeError, tarfile.TarError, subprocess.CalledProcessError) as error:
        sys.exit(f"更新失败：{error}")
