from __future__ import annotations

import json

from core.app_paths import user_data_path
from models.ai_settings import AiSettings

# The AI key is kept in a separate file from rules.json so rules can be
# shared / committed without leaking credentials.
_SETTINGS_PATH = user_data_path("ai_settings.json")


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
                system_prompt=str(data.get("system_prompt", defaults.system_prompt)),
                chapter_instruction=str(data.get("chapter_instruction", defaults.chapter_instruction)),
                noise_instruction=str(data.get("noise_instruction", defaults.noise_instruction)),
                replace_instruction=str(data.get("replace_instruction", defaults.replace_instruction)),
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
            "system_prompt": settings.system_prompt,
            "chapter_instruction": settings.chapter_instruction,
            "noise_instruction": settings.noise_instruction,
            "replace_instruction": settings.replace_instruction,
        }
        _SETTINGS_PATH.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
