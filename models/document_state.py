from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class DocumentState:
    text: str
    lines: list[str]
    source_path: Path | None
    encoding: str

    @classmethod
    def empty(cls) -> "DocumentState":
        return cls(text="", lines=[], source_path=None, encoding="UTF-8")

    @classmethod
    def from_text(
        cls,
        text: str,
        source_path: Path | None,
        encoding: str,
    ) -> "DocumentState":
        normalized_text = text.replace("\r\n", "\n").replace("\r", "\n")
        return cls(
            text=normalized_text,
            lines=normalized_text.split("\n"),
            source_path=source_path,
            encoding=encoding,
        )

    def with_lines(self, lines: list[str]) -> "DocumentState":
        normalized_lines = [line.replace("\r", "").replace("\n", "") for line in lines]
        return self.from_text(
            text="\n".join(normalized_lines),
            source_path=self.source_path,
            encoding=self.encoding,
        )
