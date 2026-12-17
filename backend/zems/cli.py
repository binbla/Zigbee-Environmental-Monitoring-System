"""Shared entry point for development, systemd and the Linux launcher."""
import argparse
import sys
from importlib.metadata import version


def main():
    parser = argparse.ArgumentParser(prog="zems", description="ZEMS 环境监控")
    parser.add_argument("--version", action="version", version=version("zems"))
    parser.add_argument("command", choices=["web", "ingest", "user", "maintain", "check", "migrate", "clear", "update"])
    args = parser.parse_args(sys.argv[1:2])
    if args.command == "update":
        import os
        from pathlib import Path

        updater = Path.home() / ".local/share/zems/update.sh"
        if not os.environ.get("ZEMS_ROOT") or not updater.is_file():
            parser.error("在线更新仅支持已安装的发布版")
        os.execv(updater, [str(updater), *sys.argv[2:]])
    if args.command not in ("user", "maintain") and len(sys.argv) > 2:
        parser.error("unexpected arguments")
    sys.argv = [f"zems {args.command}", *sys.argv[2:]]
    if args.command == "user":
        from .web.auth import main as run
    elif args.command == "ingest":
        from .mqtt import main as run
    elif args.command == "maintain":
        from .db import main as run
    elif args.command == "web":
        import uvicorn
        from .config import Settings
        from .web.app import create_app

        settings = Settings()
        app = create_app(settings)
        active = app.state.settings
        uvicorn.run(app, host=active.web_host, port=active.web_port)
        return
    else:
        from . import operations
        run = getattr(operations, args.command)
    run()


if __name__ == "__main__":
    main()
