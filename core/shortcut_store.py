from __future__ import annotations

import json

from core.app_paths import user_data_path
from models.shortcut_settings import DEFAULT_SHORTCUTS, ShortcutSettings

_SHORTCUTS_PATH = user_data_path("shortcuts.json")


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
