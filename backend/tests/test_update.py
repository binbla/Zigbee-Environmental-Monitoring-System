import hashlib
import importlib.util
import io
from pathlib import Path
import tarfile

import pytest


@pytest.fixture
def updater(tmp_path):
    script = Path(__file__).resolve().parents[2] / "scripts/update.py"
    spec = importlib.util.spec_from_file_location("update", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.ROOT = tmp_path / "app"
    module.ROOT.mkdir()
    module.BIN = tmp_path / "zems"
    return module


def test_release_versions(updater):
    assert updater.version("1.10.0") > updater.version("1.9.9")
    for value in ["Release", "2.0.0-rc1", "../1.0.0"]:
        with pytest.raises(ValueError):
            updater.version(value)


@pytest.mark.parametrize("bad_hash", [False, True])
def test_untrusted_archive_rejected(updater, tmp_path, bad_hash):
    content = io.BytesIO()
    name = "zems-1.1.0-linux-x86_64"
    with tarfile.open(fileobj=content, mode="w:gz") as package:
        package.addfile(tarfile.TarInfo(name + "/../escape"))
    blob = content.getvalue()
    digest = "0" * 64 if bad_hash else hashlib.sha256(blob).hexdigest()

    def fetch(url, path, limit):
        if url.endswith(".sha256"):
            path.write_text(f"{digest}  {name}.tar.gz")
        else:
            path.write_bytes(blob)

    updater.fetch = fetch
    with pytest.raises(ValueError, match="SHA256" if bad_hash else "发布包目录"):
        updater.download(tmp_path, "1.1.0")
    assert not (tmp_path / "escape").exists()


@pytest.mark.parametrize("fail", [False, True])
def test_managed_switch_and_rollback(updater, tmp_path, fail):
    stage = tmp_path / "stage"
    stage.mkdir()
    updater.FILES = ("frontend", "update.py")
    old = updater.ROOT / "frontend"
    for dest in [old, updater.BIN]:
        dest.write_text("before")
    for name in (*updater.FILES, "zems"):
        (stage / name).write_text("after")
    calls = []
    updater.systemctl = lambda *args: calls.append(args)
    updater.run = lambda *args: None
    updater.active = lambda unit: not fail or old.read_text() == "before"
    updater.time = type("Clock", (), {"sleep": lambda seconds: None})
    if fail:
        with pytest.raises(RuntimeError, match="启动失败"):
            updater.replace(stage, True, "")
    else:
        updater.replace(stage, True, "")
    assert old.read_text() == updater.BIN.read_text() == ("before" if fail else "after")
    assert (updater.ROOT / "update.py").exists() == (not fail)
    assert not (updater.ROOT / ".update-backup").exists()
    assert calls == [("stop", "zems.target"), ("daemon-reload",), ("start", "zems.target")] * (2 if fail else 1)
