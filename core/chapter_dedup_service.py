from __future__ import annotations

import re

from core.chinese_numerals import replace_cn_numerals
from models.review_item import DetectionItem, DetectionKind

_PUNCT_RE = re.compile(r'[\s\u3000·•·\-—_《》【】（）()「」『』\[\]，,。.！!？?：:；;]+')


def _normalize_for_dedup(text: str) -> str:
    """Normalize a chapter title for duplicate comparison.

    - Convert Chinese numerals to Arabic integers (e.g. 第十一章 → 第11章)
    - Collapse punctuation and whitespace
    - Lowercase
    """
    text = replace_cn_numerals(text, allow_zero=True)
    text = _PUNCT_RE.sub('', text)
    return text.lower().strip()


def annotate_duplicates(items: list[DetectionItem]) -> list[DetectionItem]:
    """Annotate chapter DetectionItems that share a normalized title.

    Items with the same normalized title get their ``reason`` field updated
    with a warning listing the first duplicate's line number.
    Only CHAPTER items are considered; NOISE items are returned unchanged.
    """
    # Map normalized title -> list of (index_in_items, line_number).
    # Single pass with enumerate keeps this O(n); items.index() in a loop made it
    # O(detections²), which dominated scan/edit time on many-chapter novels.
    normalized: dict[str, list[tuple[int, int]]] = {}
    for idx, item in enumerate(items):
        if item.kind != DetectionKind.CHAPTER:
            continue
        key = _normalize_for_dedup(item.text)
        if not key:
            continue
        normalized.setdefault(key, []).append((idx, item.line_number))

    for key, occurrences in normalized.items():
        if len(occurrences) < 2:
            continue
        first_line = occurrences[0][1]
        for pos, (idx, line_number) in enumerate(occurrences):
            if pos == 0:
                others = [str(ln) for _, ln in occurrences[1:]]
                warning = f"⚠ 与第 {', '.join(others)} 行重复"
            else:
                warning = f"⚠ 与第 {first_line} 行重复"
            item = items[idx]
            base_reason = item.reason.split('  ⚠')[0]
            # strip any previous dedup annotation
            if '⚠' in base_reason:
                base_reason = base_reason[:base_reason.index('⚠')].strip()
            item.reason = f"{base_reason}  {warning}"

    return items
