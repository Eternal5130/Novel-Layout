from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(slots=True)
class DocumentState:
    lines: list[str]
    source_path: Path | None
    encoding: str
    _text: str | None = field(default=None, compare=False, repr=False)

    @property
    def text(self) -> str:
        """Full document text, joined lazily from ``lines`` on first access.

        Edits only ever touch ``lines``; the joined string is large and was
        previously rebuilt on every single-line edit even though nothing reads
        it. Computing it on demand keeps edits O(1)-ish in the line count.
        """
        if self._text is None:
            self._text = "\n".join(self.lines)
        return self._text

    @classmethod
    def empty(cls) -> "DocumentState":
        return cls(lines=[], source_path=None, encoding="UTF-8", _text="")

    @classmethod
    def from_text(
        cls,
        text: str,
        source_path: Path | None,
        encoding: str,
    ) -> "DocumentState":
        normalized_text = text.replace("\r\n", "\n").replace("\r", "\n")
        return cls(
            lines=normalized_text.split("\n"),
            source_path=source_path,
            encoding=encoding,
            _text=normalized_text,
        )

    def with_lines(self, lines: list[str]) -> "DocumentState":
        # Strip any embedded CR/LF so each entry stays exactly one physical line
        # (same guarantee as before — callers like the incremental-edit path rely
        # on the element count being preserved). The cheap ``in`` check skips the
        # replaces for clean lines, and the joined ``text`` stays lazy, so a
        # single-line edit no longer rebuilds a multi-MB string.
        normalized_lines = [
            line.replace("\r", "").replace("\n", "")
            if ("\r" in line or "\n" in line)
            else line
            for line in lines
        ]
        return DocumentState(
            lines=normalized_lines,
            source_path=self.source_path,
            encoding=self.encoding,
            _text=None,
        )
