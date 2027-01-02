from __future__ import annotations

import re

from core.chinese_numerals import cn2int as _cn2int

_SPECIAL_KEYWORDS = (
    '序章', '楔子', '引子', '自序', '序言', '导言',
    '终章', '终幕', '大结局', '番外', '外传', '特别篇', '间章', '幕间', '后记', '前言',
)

_SPECIAL_PREFIX_RE = re.compile(
    r'^(?:'
    + '|'.join(_SPECIAL_KEYWORDS)
    + r')(?:$|[\s:：·、._—\-（(\[【\d零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟])'
)

_OPEN_TO_CLOSE = {"【": "】", "（": "）", "(": ")", "[": "]", "「": "」"}
_FULLWIDTH_DIGITS = str.maketrans('０１２３４５６７８９', '0123456789')

_CN_CHAR_CLASS = r'[零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟]+'

_PREFIX_NUMERAL_RE = re.compile(
    rf'(?<=第)({_CN_CHAR_CLASS})(?=[章节卷集部篇回话幕折])'
    rf'|(?<=卷之)({_CN_CHAR_CLASS})'
    rf'|(?<=^[卷章])({_CN_CHAR_CLASS})'
    rf'|(?<=^[【（(\[「])({_CN_CHAR_CLASS})(?=[】）)\]」])'
    rf'|^({_CN_CHAR_CLASS})(?=章?(?:[.．:：·、_—\-]|[ \t　]|$))'
)

_SPECIAL_HEADER_NUMERAL_RE = re.compile(
    rf'(?<=第)({_CN_CHAR_CLASS})(?=[章节卷集部篇回话幕折])'
    rf'|(?<=^番外篇)({_CN_CHAR_CLASS})'
    rf'|(?<=^番外)({_CN_CHAR_CLASS})'
    rf'|(?<=^外传)({_CN_CHAR_CLASS})'
    rf'|(?<=^特别篇)({_CN_CHAR_CLASS})'
    rf'|(?<=^间章)({_CN_CHAR_CLASS})'
    rf'|(?<=^幕间)({_CN_CHAR_CLASS})'
)

_LEADING_VOLUME_PREFIX_RE = re.compile(
    r'^(?:'
    r'vol(?:ume)?[.、]?\s*\d+\s+(?=(?:chapter|ch[.、]?|section|part|episode|ep[.、]?|act|extra|no[.、]?)\s*\d)|'
    r'第\d+[卷部]\s+(?=第\d+[章节回话幕折])'
    r')',
    re.IGNORECASE,
)

# Phase C core regex: grab the first arabic number, skip separators and at most
# one chapter-unit marker (including 话/幕/折 and closing bracket), then keep the
# remaining title text intact.
#
# "第5章 回声" should normalize to "第5章 回声", not "第5章 声".
# "【第1章】 初遇" should normalize to "第1章 初遇", not "第1章 】 初遇".
# "「三」破局" should normalize to "第3章 破局", not "第3章 」破局".
_EXTRACT_RE = re.compile(
    r'^.*?([0-9]+(?:\.[0-9]+)?)'
    r'(?:[.\s:\uff1a\u3001\-\u00b7]*)'
    r'(?:[\u8282\u7ae0\u5377\u96c6\u90e8\u7bc7\u56de\u8bdd\u5e55\u6298])?'
    r'(?:[\u3011\uff09)\]\u300d.\s:\uff1a\u3001\-\u00b7\uff01!\uff1f?]*)'
    r'(.*)$'
)


_PREFIX_NUMBERED_RE = re.compile(
    r'^(?:正文[ \t　:：·]*|[【（(\[][ \t　]*)?'
    r'第[零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟\d０-９]+'
    r'[章节卷集部篇回话幕折]'
)


def _convert_prefix_cn_numerals(text: str) -> str:
    """Convert Chinese numerals in leading chapter/volume tokens without touching subtitle prose."""
    def _replace(m: re.Match) -> str:
        raw = m.group(0)
        converted = _cn2int(raw)
        return str(converted) if converted is not None else raw

    return _PREFIX_NUMERAL_RE.sub(_replace, text)


def _convert_special_header_cn_numerals(text: str) -> str:
    """Convert Chinese numerals in special-section headers without mutating subtitle prose."""
    def _replace(m: re.Match) -> str:
        raw = m.group(0)
        converted = _cn2int(raw)
        return str(converted) if converted is not None else raw

    return _SPECIAL_HEADER_NUMERAL_RE.sub(_replace, text)


def _has_mismatched_leading_bracket(text: str) -> bool:
    expected_close = _OPEN_TO_CLOSE.get(text[:1])
    if expected_close is None:
        return False
    m = re.match(r'^.[ \t　]*(?:第?\d+[章节卷集部篇回话幕折]?)[ \t　]*([】）)\]」])', text)
    if m is None:
        return False
    return m.group(1) != expected_close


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

    folded_digits = text.translate(_FULLWIDTH_DIGITS)

    # Whitelist: only match anchored special-section prefixes and only convert header numerals
    if _SPECIAL_PREFIX_RE.match(folded_digits):
        return _convert_special_header_cn_numerals(folded_digits)

    # Phase B: convert chapter-number prefix Chinese numerals without mutating subtitle prose
    text_b = _convert_prefix_cn_numerals(folded_digits)
    if _has_mismatched_leading_bracket(text_b):
        return text

    # Phase C: strip leading volume prefix (e.g. "Vol.1 Chapter 3") then extract number + title
    extract_source = _LEADING_VOLUME_PREFIX_RE.sub('', text_b)
    m = _EXTRACT_RE.match(extract_source)
    if not m:
        return text_b  # fallback: return Phase-B result

    num = m.group(1)
    title = m.group(2).strip(' :\uff1a\u3001-')

    # Phase D: reconstruct
    if title:
        return f'\u7b2c{num}\u7ae0 {title}'
    return f'\u7b2c{num}\u7ae0'
