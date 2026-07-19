from __future__ import annotations

from dataclasses import dataclass, field

from models.rule_set import NoiseConfidence


@dataclass(slots=True)
class LayoutOptions:
    collapse_blank_lines: bool = True
    normalize_indent: bool = True
    split_long_lines: bool = False
    split_threshold: int = 500
    normalize_chapter_title: bool = False
    force_normalize: bool = False
    renumber_chapters: bool = False
    force_prefix_numbering: bool = False
    convert_chinese: str = ""  # "s2t" = 简→繁, "t2s" = 繁→简, "" = 不转换
    decode_html_entities: bool = True
    strip_invisible_chars: bool = True
    nfkc_normalize: bool = True
    remove_cjk_spaces: bool = True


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
