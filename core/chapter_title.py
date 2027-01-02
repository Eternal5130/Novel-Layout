from __future__ import annotations

import re


_FIRST_NUM_UNIT = r"第[\s　]*(?:1|一|壹)[\s　]*[章节回话幕折]"

_FIRST_CHAPTER_PATTERNS = (
    re.compile(
        rf"^[\s　]*(?:"
        rf"(?:正文[\s　:：·]*)?{_FIRST_NUM_UNIT}|"
        rf"【[\s　]*{_FIRST_NUM_UNIT}[\s　]*】|"
        rf"（[\s　]*{_FIRST_NUM_UNIT}[\s　]*）|"
        rf"\([\s　]*{_FIRST_NUM_UNIT}[\s　]*\)|"
        rf"\[[\s　]*{_FIRST_NUM_UNIT}[\s　]*\]"
        rf")",
        re.IGNORECASE,
    ),
    re.compile(r"^[\s　]*1[\s　]*[.．、·:：,_—-]"),
    re.compile(
        r"^[\s　]*(?:vol(?:ume)?[.、]?\s*\d+\s+)?(?:chapter|ch[.、]?|episode|ep[.、]?|part|section|act|no[.、]?)\s*1\b",
        re.IGNORECASE,
    ),
)


def is_first_chapter_title(title: str) -> bool:
    """Return whether a detected title marks the first numbered chapter."""
    stripped = title.strip()
    return any(pattern.search(stripped) for pattern in _FIRST_CHAPTER_PATTERNS)
