from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class ParagraphKind(str, Enum):
    TITLE = "title"
    BODY = "body"
    BLANK = "blank"
    # A detected preface/prologue heading before the first main chapter. Its
    # following prose is BODY; this heading is not counted or renumbered.
    FRONT_MATTER = "front_matter"


@dataclass(slots=True)
class Paragraph:
    kind: ParagraphKind
    text: str
    # Original, one-based line numbers. Keep a list so a later explicit hard-
    # wrap merge can retain every source line rather than just its first one.
    source_line_numbers: list[int] = field(default_factory=list)

    @property
    def is_title(self) -> bool:
        return self.kind in (ParagraphKind.TITLE, ParagraphKind.FRONT_MATTER)
