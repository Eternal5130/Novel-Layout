from __future__ import annotations

import json
from pathlib import Path

from models.shortcut_settings import DEFAULT_SHORTCUTS, ShortcutSettings


def _shortcuts_path() -> Path:
    """Return a writable path for shortcuts.json.

    Mirrors core.settings_store / core.rule_store: when frozen by PyInstaller,
    persist under %APPDATA%/小说排版助手/ instead of the read-only bundle dir.
    """
    import sys
    if getattr(sys, "frozen", False):
        base = Path.home() / "AppData" / "Roaming" / "小说排版助手"
        base.mkdir(parents=True, exist_ok=True)
        return base / "shortcuts.json"
    return Path(__file__).resolve().parent.parent / "shortcuts.json"


_SHORTCUTS_PATH = _shortcuts_path()


class ShortcutStore:
    def load(self) -> ShortcutSettings:
        if not _SHORTCUTS_PATH.exists():
            return ShortcutSettings.with_defaults()
        try:
            data = json.loads(_SHORTCUTS_PATH.read_text(encoding="utf-8"))
            bindings = dict(DEFAULT_SHORTCUTS)
            for key in DEFAULT_SHORTCUTS:
                value = data.get(key)
                if isinstance(value, str):
                    bindings[key] = value
            return ShortcutSettings(bindings=bindings)
        except Exception:
            return ShortcutSettings.with_defaults()

    def save(self, settings: ShortcutSettings) -> None:
        data = {key: settings.get(key) for key in DEFAULT_SHORTCUTS}
        _SHORTCUTS_PATH.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
