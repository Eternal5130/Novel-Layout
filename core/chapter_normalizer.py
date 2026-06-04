from __future__ import annotations

import re

# Reuse the same map and converter already present in layout_processor.
# Importing them would create a circular dependency risk, so we duplicate
# the minimal subset needed here.
_CN_DIGIT_MAP = {
    '\u96f6': 0, '\u3007': 0,
    '\u4e00': 1, '\u4e8c': 2, '\u4e24': 2, '\u4e09': 3, '\u56db': 4,
    '\u4e94': 5, '\u516d': 6, '\u4e03': 7, '\u516b': 8, '\u4e5d': 9,
    '\u5341': 10, '\u767e': 100, '\u5343': 1000, '\u4e07': 10000,
    # 大写数字
    '\u58f9': 1, '\u8d30': 2, '\u53c1': 3, '\u8086': 4, '\u4f0d': 5,
    '\u9646': 6, '\u67d2': 7, '\u634c': 8, '\u7396': 9, '\u62fe': 10, '\u4f70': 100, '\u4edf': 1000,
}

_SPECIAL_KEYWORDS = ('\u5e8f\u7ae0', '\u6954\u5b50', '\u5f15\u5b50', '\u7ec8\u7ae0', '\u756a\u5916', '\u540e\u8bb0', '\u524d\u8a00')
# 序章 楔子 引子 终章 番外 后记 前言

# Matches a run of Chinese numeral characters
_CN_NUM_RE = re.compile(r'[\u96f6\u3007\u4e00\u4e8c\u4e24\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\u767e\u5343\u4e07\u58f9\u8d30\u53c1\u8086\u4f0d\u9646\u67d2\u634c\u7396\u62fe\u4f70\u4edf]+')

# Phase C core regex: grab the first arabic number, skip separators and at most
# one chapter-unit marker, then keep the remaining title text intact.
#
# "第5章 回声" should normalize to "第5章 回声", not "第5章 声".
_EXTRACT_RE = re.compile(
    r'^.*?([0-9]+(?:\.[0-9]+)?)'
    r'(?:[.\s:\uff1a\u3001\-]*)'
    r'(?:[\u8282\u7ae0\u5377\u96c6\u90e8\u7bc7\u56de])?'
    r'(?:[.\s:\uff1a\u3001\-]*)'
    r'(.*)$'
)


def _cn2int(s: str) -> int | None:
    """Convert a Chinese numeral string to int. Returns None if not parseable."""
    if not all(c in _CN_DIGIT_MAP for c in s):
        return None
    result = 0
    section = 0
    for ch in s:
        v = _CN_DIGIT_MAP[ch]
        if v < 10:
            section = section * 10 + v
        else:
            if section == 0:
                section = 1
            result += section * v
            section = 0
    result += section
    return result if result > 0 else None


def _convert_cn_numerals(text: str) -> str:
    """Replace embedded Chinese numeral runs with their arabic equivalents."""
    def _replace(m: re.Match) -> str:
        converted = _cn2int(m.group())
        return str(converted) if converted is not None else m.group()
    return _CN_NUM_RE.sub(_replace, text)


_PREFIX_NUMBERED_RE = re.compile(r'^\u7b2c\d+[\u7ae0\u8282\u5377\u96c6\u90e8\u7bc7\u56de]')


def force_prefix_numbering(title: str, index: int) -> str:
    """Prepend '第{index}章 ' to a chapter title, keeping the original text intact.

    If the title already starts with a '第N章/节/卷/...' token, return it unchanged
    to avoid stacking prefixes.
    """
    stripped = title.strip()
    if not stripped:
        return stripped
    if _PREFIX_NUMBERED_RE.match(stripped):
        return stripped
    return f'\u7b2c{index}\u7ae0 {stripped}'


def normalize_chapter(raw_line: str) -> str:
    """
    Force-normalize a chapter title to the canonical form '第N章 Title'.

    Pipeline:
      Phase B  – replace Chinese numerals with arabic digits
      Phase C  – extract chapter number and title text via internal regex
      Phase D  – reassemble as '第{num}章 {title}' or '第{num}章'

    Special-keyword lines (序章, 楔子, …) only undergo Phase B (numeral
    conversion) and are returned without structural reformatting, preserving
    their original meaning (e.g. '番外 第一话' → '番外 第1话').
    """
    text = raw_line.strip()
    if not text:
        return text

    is_keyword = any(kw in text for kw in _SPECIAL_KEYWORDS)

    # Phase B: Chinese numerals → arabic (always)
    text_b = _convert_cn_numerals(text)

    # Whitelist: return after Phase B without restructuring
    if is_keyword:
        return text_b

    # Phase C: extract number + title
    m = _EXTRACT_RE.match(text_b)
    if not m:
        return text_b  # fallback: return Phase-B result

    num = m.group(1)
    title = m.group(2).strip(' :\uff1a\u3001-')

    # Phase D: reconstruct
    if title:
        return f'\u7b2c{num}\u7ae0 {title}'
    return f'\u7b2c{num}\u7ae0'
