from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class AiSettings:
    """User configuration for the optional AI-assisted regex generation.

    Uses an OpenAI-compatible Chat Completions endpoint, so it works with
    OpenAI, DeepSeek, Moonshot, Zhipu, a local Ollama, etc. — the user only
    needs to point base_url/model at their provider.
    """

    enabled: bool = False
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    chunk_size: int = 200
    temperature: float = 0.0
    extra_instructions: str = ""
    # Custom prompts. Empty string means "use the built-in default", so old
    # config files and users who never touch these keep the current behavior.
    system_prompt: str = ""
    chapter_instruction: str = ""
    noise_instruction: str = ""
    replace_instruction: str = ""

    def is_configured(self) -> bool:
        return bool(self.base_url.strip() and self.model.strip())
