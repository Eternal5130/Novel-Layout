"""Punctuation unification for Chinese prose (layout stage).

Conservative half-width → full-width conversion. Only punctuation that clearly
belongs to Chinese text is touched; numbers, URLs and English fragments are left
alone. See docs/layout-design.md, 第一步.
"""
from __future__ import annotations

import re

# Characters that count as "Chinese context": ideographs, kana, CJK symbols and
# punctuation, full-width forms, curly quotes, ellipsis and em dash.
_CJK_CLASS = (
    '一-鿿'
    '㐀-䶿'
    '豈-﫿'
    '぀-ヿ'
    '　-〿'
    '！-｠'
    '‘’“”…—'
)
_CJK_RE = re.compile(f'[{_CJK_CLASS}]')

_SIMPLE_MAP = {
    ',': '，',   # ，
    ';': '；',   # ；
    ':': '：',   # ：
    '?': '？',   # ？
    '!': '！',   # ！
    '(': '（',   # （
    ')': '）',   # ）
}
_IDEOGRAPHIC_FULL_STOP = '。'  # 。

_TRAILING_SPACE_RE = re.compile(
    '(['
    + ''.join(_SIMPLE_MAP.values())
    + _IDEOGRAPHIC_FULL_STOP
    + '”’'
    + f'])[ ]+(?=[{_CJK_CLASS}])'
)


def _is_cjk(ch: str) -> bool:
    return bool(ch) and _CJK_RE.match(ch) is not None


def _is_ascii_alnum(ch: str) -> bool:
    return bool(ch) and ch.isascii() and ch.isalnum()


def _convert_quotes(text: str, straight: str, open_q: str, close_q: str) -> str:
    """Pair straight quotes into curly ones; leave the text alone if unbalanced."""
    positions = [i for i, ch in enumerate(text) if ch == straight]
    if not positions or len(positions) % 2:
        return text
    if straight == "'":
        # Apostrophes inside English words (don't, it's) are not quotes.
        for i in positions:
            prev_ch = text[i - 1] if i > 0 else ''
            next_ch = text[i + 1] if i + 1 < len(text) else ''
            if _is_ascii_alnum(prev_ch) and _is_ascii_alnum(next_ch):
                return text
    chars = list(text)
    for order, i in enumerate(positions):
        chars[i] = open_q if order % 2 == 0 else close_q
    return ''.join(chars)


def to_fullwidth_punctuation(text: str) -> str:
    """Convert half-width punctuation in Chinese context to full-width.

    Rules:
    - ``, ; : ? ! ( )`` become full-width when either neighbour is a CJK
      character. ``1,000`` / ``http://`` are untouched.
    - ``.`` becomes ``。`` only when preceded by CJK and not followed by an
      ASCII letter/digit or another dot, so ``3.14``, domain names and ``...``
      survive (the latter is handled by replace rules).
    - Balanced ``"`` / ``'`` pairs become ``“”`` / ``‘’``; unbalanced ones stay.
    - An ASCII space right after converted punctuation, before CJK, is dropped.
    - Lines without any CJK character are returned unchanged.
    """
    if not text or not _CJK_RE.search(text):
        return text

    out: list[str] = []
    n = len(text)
    for i, ch in enumerate(text):
        prev_ch = text[i - 1] if i > 0 else ''
        next_ch = text[i + 1] if i + 1 < n else ''
        if ch in _SIMPLE_MAP:
            if _is_cjk(prev_ch) or _is_cjk(next_ch):
                out.append(_SIMPLE_MAP[ch])
                continue
        elif ch == '.':
            if _is_cjk(prev_ch) and not _is_ascii_alnum(next_ch) and next_ch != '.':
                out.append(_IDEOGRAPHIC_FULL_STOP)
                continue
        out.append(ch)
    result = ''.join(out)

    result = _convert_quotes(result, '"', '“', '”')
    result = _convert_quotes(result, "'", '‘', '’')
    result = _TRAILING_SPACE_RE.sub(r'\1', result)
    return result
