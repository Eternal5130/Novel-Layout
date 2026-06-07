from __future__ import annotations

import json
import sys
from pathlib import Path

_MIN_SCALE = 0.6
_MAX_SCALE = 3.0
_DEFAULT_SCALE = 1.0


def _view_settings_path() -> Path:
    """Return a writable path for view_settings.json.

    Mirrors core.settings_store / core.shortcut_store: when frozen by
    PyInstaller, persist under %APPDATA%/小说排版助手/ instead of the read-only
    bundle dir; in development, write to the repository root.
    """
    if getattr(sys, "frozen", False):
        base = Path.home() / "AppData" / "Roaming" / "小说排版助手"
        base.mkdir(parents=True, exist_ok=True)
        return base / "view_settings.json"
    return Path(__file__).resolve().parent.parent / "view_settings.json"


_VIEW_SETTINGS_PATH = _view_settings_path()


def clamp_preview_scale(scale: float) -> float:
    """Clamp a preview zoom scale into the supported range."""
    try:
        value = float(scale)
    except (TypeError, ValueError):
        return _DEFAULT_SCALE
    return max(_MIN_SCALE, min(_MAX_SCALE, value))


class ViewStore:
    """Persist lightweight view preferences (currently the preview zoom scale)."""

    MIN_SCALE = _MIN_SCALE
    MAX_SCALE = _MAX_SCALE
    DEFAULT_SCALE = _DEFAULT_SCALE

    def load_preview_scale(self) -> float:
        if not _VIEW_SETTINGS_PATH.exists():
            return _DEFAULT_SCALE
        try:
            data = json.loads(_VIEW_SETTINGS_PATH.read_text(encoding="utf-8"))
            return clamp_preview_scale(data.get("preview_scale", _DEFAULT_SCALE))
        except Exception:
            return _DEFAULT_SCALE

    def save_preview_scale(self, scale: float) -> None:
        data = {"preview_scale": clamp_preview_scale(scale)}
        try:
            _VIEW_SETTINGS_PATH.write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            # View preferences are non-critical; never let a failed write crash the app.
            pass
