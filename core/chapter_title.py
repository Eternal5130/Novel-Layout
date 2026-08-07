from __future__ import annotations

import re


_FIRST_CHAPTER_PATTERNS = (
    re.compile(
        r"^[\s　]*(?:正文[\s　]*)?第[\s　]*(?:1|一|壹)[\s　]*[章节回]",
        re.IGNORECASE,
    ),
    re.compile(r"^[\s　]*1[\s　]*[.．、:：,_—-]"),
    re.compile(
        r"^[\s　]*(?:chapter|episode|part|section|no[.、]?)[\s　]*1\b",
        re.IGNORECASE,
    ),
)


def is_first_chapter_title(title: str) -> bool:
    """Return whether a detected title marks the first numbered chapter."""
    stripped = title.strip()
    return any(pattern.search(stripped) for pattern in _FIRST_CHAPTER_PATTERNS)
