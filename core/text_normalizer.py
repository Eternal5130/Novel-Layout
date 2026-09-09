from __future__ import annotations

import html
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


def _strip_invisible(line: str) -> str:
    line = line.replace('\u00a0', ' ')  # no-break space → regular space
    line = re.sub(r'[\u200b\u200c\u200d\u200e\u200f\u00ad\u2028\u2029\ufeff]', '', line)
    return line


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
