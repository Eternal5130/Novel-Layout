from __future__ import annotations

from dataclasses import dataclass


# The sole novel layout: two ideographic spaces, no body blank lines, and one
# shared blank next to headings. These are not user preferences.
NOVEL_INDENT = "　　"


@dataclass(slots=True)
class FormatOptions:
    """Optional content transformations; novel typography is fixed.

    All transformations are opt-in and independent of character cleanup.
    Paragraph boundaries and punctuation are never rewritten by formatting.
    """

    normalize_chapter_title: bool = False
    force_normalize: bool = False
    renumber_chapters: bool = False
    force_prefix_numbering: bool = False
    convert_chinese: str = ""  # "s2t" = 简→繁, "t2s" = 繁→简, "" = 不转换
