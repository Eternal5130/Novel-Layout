from __future__ import annotations

import html
from html.entities import html5 as _HTML5_ENTITIES
import re
import unicodedata

from core.safe_regex import RegexSafetyError, compile_pattern

CompiledReplaceRule = tuple[re.Pattern, str]

_CJK_BLOCK = (
    '\u4e00-\u9fff'      # CJK Unified Ideographs
    '\u3400-\u4dbf'      # CJK Extension A
    '\uf900-\ufaff'      # CJK Compatibility Ideographs
    '\u3040-\u30ff'      # Hiragana + Katakana
    '\uff01-\uff60'      # Fullwidth Forms
)
_CJK_SPACE_RE = re.compile(
    rf'([{_CJK_BLOCK}])[ \t]+([{_CJK_BLOCK}])'
)
_CJK_CHARS_SET_RE = re.compile(rf'[{_CJK_BLOCK}]')
_HTML_ENTITY_RE = re.compile(r'&(?:#[0-9]+|#x[0-9a-fA-F]+|[a-zA-Z][a-zA-Z0-9]*);')
_SCAN_INVISIBLE_CHARS = frozenset(
    '\u200b\u200c\u200d\u200e\u200f\u00ad\u2028\u2029\ufeff'
    '\u180e\u034f'
    + ''.join(chr(code) for code in range(0x2060, 0x2070))
    + ''.join(chr(code) for code in range(0xFE00, 0xFE10))
)
_SCAN_SPACE_CHARS = frozenset(
    '\u00a0\u3000' + ''.join(chr(code) for code in range(0x2000, 0x200B))
)
# Unambiguous decorative digit symbols not folded by Unicode NFKC.
_DECORATIVE_DIGIT_MAP: dict[str, str] = {
    '\u24ff': '0',  # ⓿
    **{chr(0x2776 + i): str(i + 1) for i in range(10)},  # ❶..❿
    **{chr(0x2780 + i): str(i + 1) for i in range(10)},  # ➀..➉
    **{chr(0x278a + i): str(i + 1) for i in range(10)},  # ➊..➓
    **{chr(0x24f5 + i): str(i + 1) for i in range(10)},  # ⓵..⓾
}


def _strip_invisible(line: str) -> str:
    line = line.replace('\u00a0', ' ')  # no-break space → regular space
    line = re.sub(r'[\u200b\u200c\u200d\u200e\u200f\u00ad\u2028\u2029\ufeff]', '', line)
    return line


def normalize_for_noise_scan_with_map(
    raw: str,
) -> tuple[str, list[tuple[int, int]]]:
    """Build a deobfuscated scan copy alongside per-char ``(raw_start, raw_end)`` spans.

    Decodes HTML entities, strips zero-width/variation-selector characters,
    unifies exotic spaces, folds decorative digits not covered by NFKC (e.g.
    ``❶``/``⓿``), applies punctuation-preserving NFKC (so ``ｂｉｑｕｇｅ．ｃｏｍ``
    and ``⁷⁵⑨⑤`` become ASCII while Chinese brackets ``（）`` survive), and
    collapses horizontal spaces between CJK characters.
    """
    if not raw:
        return "", []

    # Stage 1: HTML entity decode with raw span tracking.
    decoded_chars: list[tuple[str, int, int]] = []
    cursor = 0
    for entity in _HTML_ENTITY_RE.finditer(raw):
        for idx in range(cursor, entity.start()):
            decoded_chars.append((raw[idx], idx, idx + 1))
        raw_entity = entity.group(0)
        if raw_entity[1] == '#' or raw_entity[1:] in _HTML5_ENTITIES:
            unescaped = html.unescape(raw_entity)
            for ch in unescaped:
                decoded_chars.append((ch, entity.start(), entity.end()))
        else:
            for idx in range(entity.start(), entity.end()):
                decoded_chars.append((raw[idx], idx, idx + 1))
        cursor = entity.end()
    for idx in range(cursor, len(raw)):
        decoded_chars.append((raw[idx], idx, idx + 1))

    # Stage 2: drop invisibles, normalize exotic spaces, fold decorative digits,
    # and apply NFKC to non-punctuation characters (keeping fullwidth punctuation
    # runs for the context-sensitive pass below).
    chars: list[str] = []
    spans: list[tuple[int, int]] = []
    for ch, raw_start, raw_end in decoded_chars:
        if ch in _SCAN_INVISIBLE_CHARS:
            continue
        if ch in _SCAN_SPACE_CHARS:
            chars.append(' ')
            spans.append((raw_start, raw_end))
            continue
        mapped_digit = _DECORATIVE_DIGIT_MAP.get(ch)
        if mapped_digit is not None:
            for digit_ch in mapped_digit:
                chars.append(digit_ch)
                spans.append((raw_start, raw_end))
            continue
        if _FULLWIDTH_PUNCT_RE.fullmatch(ch):
            chars.append(ch)
            spans.append((raw_start, raw_end))
            continue
        folded = unicodedata.normalize('NFKC', ch)
        for folded_ch in folded:
            if folded_ch in _SCAN_INVISIBLE_CHARS:
                continue
            chars.append(folded_ch)
            spans.append((raw_start, raw_end))

    if not chars:
        return "", []

    # Narrow fullwidth punctuation runs only when flanked by ASCII alphanumerics
    # (e.g. ｈｔｔｐ：／／example.com/path -> http://example.com/path), leaving
    # Chinese brackets like （...） intact for bracket-specific rules.
    text = ''.join(chars)
    narrowed_chars: list[str] = []
    narrowed_spans: list[tuple[int, int]] = []
    cursor = 0
    for match in _PUNCTUATION_RUN_RE.finditer(text):
        start, end = match.start(), match.end()
        narrowed_chars.extend(chars[cursor:start])
        narrowed_spans.extend(spans[cursor:start])
        previous = text[start - 1] if start else ''
        following = text[end] if end < len(text) else ''
        if _is_halfwidth_word_char(previous) and _is_halfwidth_word_char(following):
            for idx in range(start, end):
                folded = unicodedata.normalize('NFKC', chars[idx])
                for folded_ch in folded:
                    narrowed_chars.append(folded_ch)
                    narrowed_spans.append(spans[idx])
        else:
            narrowed_chars.extend(chars[start:end])
            narrowed_spans.extend(spans[start:end])
        cursor = end
    narrowed_chars.extend(chars[cursor:])
    narrowed_spans.extend(spans[cursor:])

    # Stage 3: collapse horizontal whitespace between CJK characters.
    kept_chars: list[str] = []
    kept_spans: list[tuple[int, int]] = []
    count = len(narrowed_chars)
    idx = 0
    while idx < count:
        ch = narrowed_chars[idx]
        if ch in (' ', '\t') and kept_chars and _CJK_CHARS_SET_RE.fullmatch(kept_chars[-1]):
            peek = idx
            while peek < count and narrowed_chars[peek] in (' ', '\t'):
                peek += 1
            if peek < count and _CJK_CHARS_SET_RE.fullmatch(narrowed_chars[peek]):
                idx = peek
                continue
        kept_chars.append(ch)
        kept_spans.append(narrowed_spans[idx])
        idx += 1

    # Stage 4: trim outer whitespace so anchored rules (^...$) match even when
    # raw text was wrapped in invisible chars or &nbsp;.
    left = 0
    right = len(kept_chars)
    while left < right and kept_chars[left].isspace():
        left += 1
    while right > left and kept_chars[right - 1].isspace():
        right -= 1
    return ''.join(kept_chars[left:right]), kept_spans[left:right]


def normalize_for_noise_scan(raw: str) -> str:
    """Return only the deobfuscated scan copy produced for noise matching."""
    text, _ = normalize_for_noise_scan_with_map(raw)
    return text


# Split around full-width ASCII punctuation before normalizing the other spans.
# No private-use placeholders: real PUA characters and arbitrarily long input
# must survive, and combining sequences within each span must still compose.
_FULLWIDTH_PUNCT_RE = re.compile(r"([！-／：-＠［-｀｛-～])")


# Treat neighbouring half-/full-width punctuation as one run. Looking at one
# character at a time corrupts 中文！！！ or ＊＊＊ by narrowing only the middle.
_PUNCTUATION_RUN_RE = re.compile(r"[!-/:-@\[-`{-~！-／：-＠［-｀｛-～]+")


def _is_halfwidth_word_char(ch: str) -> bool:
    return ch.isascii() and ch.isalnum()


def _nfkc_normalize(line: str) -> str:
    """Normalize letters/digits while preserving Chinese punctuation runs.

    A punctuation run is narrowed only between ASCII letters/digits, allowing
    full-width URLs to be cleaned without corrupting dialogue or scene dividers.
    Normalizing entire non-punctuation spans also preserves NFKC composition.
    """
    spans = _FULLWIDTH_PUNCT_RE.split(line)
    normalized = ''.join(
        span if index % 2 else unicodedata.normalize('NFKC', span)
        for index, span in enumerate(spans)
    )
    if len(spans) == 1:
        return normalized

    def normalize_ascii_run(match: re.Match) -> str:
        previous = normalized[match.start() - 1] if match.start() else ''
        following = normalized[match.end()] if match.end() < len(normalized) else ''
        if _is_halfwidth_word_char(previous) and _is_halfwidth_word_char(following):
            return unicodedata.normalize('NFKC', match.group())
        return match.group()

    return _PUNCTUATION_RUN_RE.sub(normalize_ascii_run, normalized)


def _decode_html_entities(line: str) -> str:
    """Decode &amp; &lt; &nbsp; &#160; etc."""
    return html.unescape(line)


def _remove_cjk_spaces(line: str) -> str:
    """Remove extraneous spaces/tabs between adjacent CJK characters."""
    prev = None
    while prev != line:
        prev = line
        line = _CJK_SPACE_RE.sub(r'\1\2', line)
    return line


def normalize_line(
    line: str,
    *,
    strip_invisible: bool = True,
    nfkc: bool = True,
    decode_html: bool = True,
    remove_cjk_spaces: bool = True,
) -> str:
    if decode_html:
        line = _decode_html_entities(line)
    if strip_invisible:
        line = _strip_invisible(line)
    if nfkc:
        line = _nfkc_normalize(line)
    if remove_cjk_spaces:
        line = _remove_cjk_spaces(line)
    return line


def compile_replace_rules(rules: list) -> list[CompiledReplaceRule]:
    """Validate and compile enabled replacement rules once per layout run."""
    compiled: list[CompiledReplaceRule] = []
    for rule in rules:
        if not rule.enabled:
            continue
        try:
            compiled.append(
                (compile_pattern(rule.pattern, re.IGNORECASE), rule.replacement)
            )
        except (RegexSafetyError, re.error):
            pass
    return compiled


def apply_compiled_replace_rules(
    line: str,
    rules: list[CompiledReplaceRule],
) -> str:
    for pattern, replacement in rules:
        try:
            line = pattern.sub(replacement, line)
        except re.error:
            pass
    return line


def apply_replace_rules(line: str, rules: list) -> str:
    """Apply replacement rules to one standalone line."""
    return apply_compiled_replace_rules(line, compile_replace_rules(rules))
