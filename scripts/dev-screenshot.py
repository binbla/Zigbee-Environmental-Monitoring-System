#!/usr/bin/env python3
"""Compatibility entry point for the development screenshot helper."""
import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools/agent/dev-screenshot.py"), run_name="__main__")
