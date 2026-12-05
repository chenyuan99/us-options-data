"""Compatibility entry point for the repository's Rust-enabled VIX fetcher."""

import runpy
from pathlib import Path

_VIX_SCRIPT = Path(__file__).resolve().parents[1] / "fetch_vix.py"


def fetch_vix():
    return runpy.run_path(str(_VIX_SCRIPT))["fetch_vix"]()


if __name__ == "__main__":
    runpy.run_path(str(_VIX_SCRIPT), run_name="__main__")
