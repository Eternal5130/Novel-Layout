from __future__ import annotations

import json
from pathlib import Path

from models.ai_settings import AiSettings


def _settings_path() -> Path:
    """Return a writable path for ai_settings.json.

    Mirrors core.rule_store: when frozen by PyInstaller, persist under
    %APPDATA%/小说排版助手/ instead of the read-only bundle dir. The AI key is
    kept in a separate file from rules.json so rules can be shared/committed
    without leaking credentials.
    """
    import sys
    if getattr(sys, 'frozen', False):
        base = Path.home() / 'AppData' / 'Roaming' / '小说排版助手'
        base.mkdir(parents=True, exist_ok=True)
        return base / 'ai_settings.json'
    return Path(__file__).resolve().parent.parent / 'ai_settings.json'


_SETTINGS_PATH = _settings_path()


class SettingsStore:
    def load(self) -> AiSettings:
        if not _SETTINGS_PATH.exists():
            return AiSettings()
        try:
            data = json.loads(_SETTINGS_PATH.read_text(encoding="utf-8"))
            defaults = AiSettings()
            return AiSettings(
                enabled=bool(data.get("enabled", defaults.enabled)),
                base_url=str(data.get("base_url", defaults.base_url)),
                api_key=str(data.get("api_key", defaults.api_key)),
                model=str(data.get("model", defaults.model)),
                chunk_size=int(data.get("chunk_size", defaults.chunk_size)),
                temperature=float(data.get("temperature", defaults.temperature)),
                extra_instructions=str(data.get("extra_instructions", defaults.extra_instructions)),
            )
        except Exception:
            return AiSettings()

    def save(self, settings: AiSettings) -> None:
        data = {
            "enabled": settings.enabled,
            "base_url": settings.base_url,
            "api_key": settings.api_key,
            "model": settings.model,
            "chunk_size": settings.chunk_size,
            "temperature": settings.temperature,
            "extra_instructions": settings.extra_instructions,
        }
        _SETTINGS_PATH.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
