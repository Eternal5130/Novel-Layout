from __future__ import annotations

from dataclasses import dataclass, field, fields

from models.format_options import FormatOptions
from models.paragraph import Paragraph
from models.rule_set import NoiseConfidence


@dataclass(slots=True)
class LayoutOptions(FormatOptions):
    """Character cleanup and optional content transformations for novel layout."""

    decode_html_entities: bool = True
    strip_invisible_chars: bool = True
    nfkc_normalize: bool = True
    remove_cjk_spaces: bool = True

    def to_format_options(self) -> FormatOptions:
        return FormatOptions(**{item.name: getattr(self, item.name) for item in fields(FormatOptions)})


@dataclass(slots=True)
class ProcessedChapter:
    title: str
    output_line_index: int
    source_line_number: int | None
    preview_text: str
    content_text: str


@dataclass(slots=True)
class InlineRemoval:
    source_line_number: int
    removed_text: str
    confidence: NoiseConfidence
    rule_description: str = ""


@dataclass(slots=True)
class ProcessedDocument:
    text: str
    lines: list[str]
    source_line_numbers: list[int | None] = field(default_factory=list)
    removed_line_numbers: set[int] = field(default_factory=set)
    inline_removals: list[InlineRemoval] = field(default_factory=list)
    chapter_line_numbers: set[int] = field(default_factory=set)
    chapters: list[ProcessedChapter] = field(default_factory=list)
    # Cleaned/classified paragraphs before formatting, with complete source provenance.
    paragraphs: list[Paragraph] = field(default_factory=list)
