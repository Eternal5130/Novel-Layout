from __future__ import annotations

import json

from core.app_paths import user_data_path

_MIN_SCALE = 0.6
_MAX_SCALE = 3.0
_DEFAULT_SCALE = 1.0


_VIEW_SETTINGS_PATH = user_data_path("view_settings.json")


def clamp_preview_scale(scale: float) -> float:
    """Clamp a preview zoom scale into the supported range."""
    try:
        value = float(scale)
    except (TypeError, ValueError):
        return _DEFAULT_SCALE
    return max(_MIN_SCALE, min(_MAX_SCALE, value))


class ViewStore:
    """Persist lightweight UI preferences in a single view_settings.json.

    The whole file is loaded into memory once at construction; setters update
    the in-memory dict and rewrite the full file, so independent preferences
    (zoom, window geometry, option states, ...) never clobber one another.
    """

    MIN_SCALE = _MIN_SCALE
    MAX_SCALE = _MAX_SCALE
    DEFAULT_SCALE = _DEFAULT_SCALE

    def __init__(self) -> None:
        self._data: dict = {}
        if _VIEW_SETTINGS_PATH.exists():
            try:
                loaded = json.loads(_VIEW_SETTINGS_PATH.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self._data = loaded
            except Exception:
                self._data = {}

    def _save(self) -> None:
        try:
            _VIEW_SETTINGS_PATH.write_text(
                json.dumps(self._data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            # View preferences are non-critical; never let a failed write crash the app.
            pass

    # --- preview zoom ---------------------------------------------------
    def load_preview_scale(self) -> float:
        return clamp_preview_scale(self._data.get("preview_scale", _DEFAULT_SCALE))

    def save_preview_scale(self, scale: float) -> None:
        self._data["preview_scale"] = clamp_preview_scale(scale)
        self._save()

    # --- window geometry ------------------------------------------------
    def get_window_geometry(self) -> str | None:
        value = self._data.get("window_geometry")
        return value if isinstance(value, str) and value else None

    def set_window_geometry(self, geometry_b64: str) -> None:
        self._data["window_geometry"] = geometry_b64
        self._save()

    def get_window_maximized(self) -> bool:
        return bool(self._data.get("window_maximized", False))

    def set_window_maximized(self, maximized: bool) -> None:
        self._data["window_maximized"] = bool(maximized)
        self._save()

    def get_main_splitter_sizes(self) -> list[int] | None:
        value = self._data.get("main_splitter_sizes")
        if isinstance(value, list) and value and all(isinstance(v, int) for v in value):
            return value
        return None

    def set_main_splitter_sizes(self, sizes: list[int]) -> None:
        self._data["main_splitter_sizes"] = [int(v) for v in sizes]
        self._save()

    def get_outline_splitter_sizes(self) -> list[int] | None:
        value = self._data.get("outline_splitter_sizes")
        if isinstance(value, list) and value and all(isinstance(v, int) for v in value):
            return value
        return None

    def set_outline_splitter_sizes(self, sizes: list[int]) -> None:
        self._data["outline_splitter_sizes"] = [int(v) for v in sizes]
        self._save()

    # --- processing options --------------------------------------------
    def get_options(self) -> dict | None:
        value = self._data.get("options")
        return value if isinstance(value, dict) else None

    def set_options(self, options: dict) -> None:
        self._data["options"] = dict(options)
        self._save()

    # --- misc -----------------------------------------------------------
    def get_last_open_dir(self) -> str:
        value = self._data.get("last_open_dir")
        return value if isinstance(value, str) else ""

    def set_last_open_dir(self, directory: str) -> None:
        self._data["last_open_dir"] = str(directory)
        self._save()

    def get_diff_view(self) -> bool:
        return bool(self._data.get("diff_view", False))

    def set_diff_view(self, enabled: bool) -> None:
        self._data["diff_view"] = bool(enabled)
        self._save()
