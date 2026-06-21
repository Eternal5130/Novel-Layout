from __future__ import annotations

import sys
from pathlib import Path

_APP_DIR_NAME = "Novel Layout"


def user_data_path(filename: str) -> Path:
    """Return a writable path for a per-user config / data file.

    When frozen by PyInstaller, ``__file__`` points inside a read-only temp
    dir, so user files are persisted under ``%APPDATA%/Novel Layout/`` (created
    on demand). In development, files are written to the repository root so
    config sits next to the source while iterating.

    Shared by rule_store / settings_store / shortcut_store / view_store so the
    frozen-vs-dev path rule lives in exactly one place.
    """
    if getattr(sys, "frozen", False):
        base = Path.home() / "AppData" / "Roaming" / _APP_DIR_NAME
        base.mkdir(parents=True, exist_ok=True)
        return base / filename
    # core/app_paths.py -> parent.parent is the repository root.
    return Path(__file__).resolve().parent.parent / filename
