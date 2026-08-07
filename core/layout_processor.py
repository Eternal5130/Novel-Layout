from __future__ import annotations

import re
from typing import Callable

import opencc

from core.cancellation import OperationCancelled
from core.chapter_normalizer import force_prefix_numbering, normalize_chapter
from core.chapter_title import is_first_chapter_title
from core.safe_regex import RegexSafetyError, compile_keyword, compile_pattern
from core.text_normalizer import (
    apply_compiled_replace_rules,
    compile_replace_rules,
    normalize_line,
)
from models.document_state import DocumentState
from models.processed_document import InlineRemoval, LayoutOptions, ProcessedChapter, ProcessedDocument
from models.review_item import DetectionItem, DetectionKind, DetectionStatus
from models.rule_set import NoiseAction

_CN_DIGIT_MAP = {
    '零': 0, '〇': 0, '一': 1, '二': 2, '两': 2, '三': 3, '四': 4,
    '五': 5, '六': 6, '七': 7, '八': 8, '九': 9,
    '十': 10, '百': 100, '千': 1000, '万': 10000,
    '壹': 1, '贰': 2, '叁': 3, '肆': 4, '伍': 5,
    '陆': 6, '柒': 7, '捌': 8, '玖': 9, '拾': 10, '佰': 100, '仟': 1000,
}

_CHAPTER_PATTERN = re.compile(
    r'^(正文){0,1}'
    r'第'
    r'([零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟\d]{1,7})'
    r'([章节卷集部篇回])'
    r'(.*)$'
)

# Opening and closing quote characters used in Chinese fiction.
# Using unicode escapes to avoid encoding issues in source files.
# “=\u201c ‘=\u2018 「=\u300c 『=\u300e （=\uff08 《=\u300a 【=\u3010
_OPEN_QUOTES = set('\u201c\u2018\u300c\u300e\uff08(\u300a\u3010')
# ”=\u201d ’=\u2019 」=\u300d 』=\u300f ）=\uff09 》=\u300b 】=\u3011
_CLOSE_QUOTES_SET = set('\u201d\u2019\u300d\u300f\uff09)\u300b\u3011')
# Sentence-ending punctuation
_SENT_END_SET = set('\u3002\uff01\uff1f\u2026')


def _split_line_impl(line: str) -> list[str]:
    """Split a long line into sentences, respecting quoted speech boundaries.

    Rules:
    - Split after a run of sentence-ending punctuation + optional closing quotes,
      but only when quote depth is zero.
    - '。' always triggers a split at depth 0.
    - '？' / '！' / '…' only trigger a split when the next non-punctuation
      character is NOT a plain CJK character (to avoid splitting "欸？我？").
    """
    parts: list[str] = []
    depth = 0
    buf: list[str] = []
    i = 0
    n = len(line)

    def _is_cjk(ch: str) -> bool:
        cp = ord(ch)
        return 0x4E00 <= cp <= 0x9FFF or 0x3040 <= cp <= 0x30FF

    def _flush() -> None:
        seg = ''.join(buf).strip()
        if seg:
            parts.append(seg)
        buf.clear()

    while i < n:
        ch = line[i]

        if ch in _OPEN_QUOTES:
            depth += 1
            buf.append(ch)
            i += 1
            continue

        if ch in _CLOSE_QUOTES_SET:
            if depth > 0:
                depth -= 1
            buf.append(ch)
            i += 1
            if depth == 0:
                # consume any trailing sentence-end punct + closing quotes
                while i < n and (line[i] in _SENT_END_SET or line[i] in _CLOSE_QUOTES_SET):
                    buf.append(line[i])
                    if line[i] in _CLOSE_QUOTES_SET:
                        pass  # already at depth 0, just consume
                    i += 1
                _flush()
            continue

        if ch in _SENT_END_SET and depth == 0:
            buf.append(ch)
            i += 1
            # consume the rest of the punctuation run
            while i < n and line[i] in _SENT_END_SET:
                buf.append(line[i])
                i += 1
            # consume immediately-following closing quotes at depth 0
            while i < n and line[i] in _CLOSE_QUOTES_SET and depth == 0:
                buf.append(line[i])
                i += 1
            # Decide whether to split:
            # Always split after '。'; for '？！…' only split if NOT followed by a CJK char
            punct_run = ''.join(c for c in buf if c in _SENT_END_SET)
            next_ch = line[i] if i < n else ''
            is_soft_punct = all(c in '\uff1f\uff01\u2026' for c in punct_run)  # ？！…
            if not is_soft_punct or not next_ch or not _is_cjk(next_ch):
                _flush()
            # else: soft punct followed by CJK — do NOT split, keep buffering
            continue

        buf.append(ch)
        i += 1

    # flush remainder
    remainder = ''.join(buf).strip()
    if remainder:
        parts.append(remainder)

    return parts if len(parts) > 1 else [line]


def _cn2int(s: str) -> int | None:
    """Convert a Chinese numeral string to int. Returns None if not parseable."""
    if re.fullmatch(r'\d+', s):
        return int(s)
    if not all(c in _CN_DIGIT_MAP for c in s):
        return None

    # Standard left-to-right Chinese numeral parsing.
    # Works by accumulating a "section" value multiplied by the current unit.
    # E.g. 一百二十三 -> section=1 *100 + section=2 *10 + section=3 *1 = 123
    # 十二 -> (implicit 1) *10 + 2 = 12
    # 一十二 -> 1 *10 + 2 = 12
    result = 0
    section = 0  # digits accumulated before the next unit
    for ch in s:
        v = _CN_DIGIT_MAP[ch]
        if v < 10:
            section = section * 10 + v  # accumulate digit
        else:
            # v is a unit (10, 100, 1000, 10000)
            if section == 0:
                section = 1  # handle leading unit like 十二 (=12)
            result += section * v
            section = 0
    result += section  # remaining ones digit
    return result if result > 0 else None


class LayoutProcessor:
    DEFAULT_INDENT = "    "

    def apply(
        self,
        document: DocumentState,
        detections: list[DetectionItem],
        options: LayoutOptions,
        replace_rules: list | None = None,
        progress_cb: Callable[[int, int], None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> ProcessedDocument:
        chapter_items = sorted(
            (
                item
                for item in detections
                if item.kind == DetectionKind.CHAPTER
                and item.status != DetectionStatus.IGNORED
            ),
            key=lambda item: item.line_number,
        )
        detected_chapter_line_numbers = {item.line_number for item in chapter_items}
        first_main_index = next(
            (
                index
                for index, item in enumerate(chapter_items)
                if is_first_chapter_title(item.text)
            ),
            None,
        )
        main_chapter_items = (
            chapter_items[first_main_index:]
            if first_main_index is not None
            else chapter_items
        )
        chapter_line_numbers = {item.line_number for item in main_chapter_items}
        removed_line_numbers = {
            item.line_number
            for item in detections
            if (
                item.kind == DetectionKind.NOISE
                and item.status == DetectionStatus.CONFIRMED
                and item.action == NoiseAction.REMOVE_LINE
            )
        }
        inline_detections: dict[int, list[DetectionItem]] = {}
        for item in detections:
            if (
                item.kind == DetectionKind.NOISE
                and item.status == DetectionStatus.CONFIRMED
                and item.action == NoiseAction.REMOVE_MATCH
            ):
                inline_detections.setdefault(item.line_number, []).append(item)
        inline_removals: list[InlineRemoval] = []
        inline_pattern_cache: dict[tuple[str, str], re.Pattern | None] = {}
        compiled_replace_rules = compile_replace_rules(replace_rules or [])

        formatted_lines: list[str] = []
        source_line_numbers: list[int | None] = []

        chapter_seq = 0

        total_lines = len(document.lines)

        need_normalize = (
            options.decode_html_entities
            or options.strip_invisible_chars
            or options.nfkc_normalize
            or options.remove_cjk_spaces
        )

        for line_number, raw_line in enumerate(document.lines, start=1):
            if line_number % 1000 == 0:
                if should_cancel is not None and should_cancel():
                    raise OperationCancelled
                if progress_cb is not None:
                    progress_cb(line_number, total_lines)
            if line_number in removed_line_numbers:
                continue

            for inline_detection in inline_detections.get(line_number, []):
                raw_line, removed_matches = self._remove_noise_matches(
                    raw_line,
                    inline_detection,
                    inline_pattern_cache,
                )
                inline_removals.extend(
                    InlineRemoval(
                        source_line_number=line_number,
                        removed_text=removed_text,
                        confidence=inline_detection.confidence,
                        rule_description=inline_detection.rule_description,
                    )
                    for removed_text in removed_matches
                )

            is_detected_chapter_line = line_number in detected_chapter_line_numbers
            is_chapter_line = line_number in chapter_line_numbers
            if need_normalize:
                raw_line = normalize_line(
                    raw_line,
                    strip_invisible=options.strip_invisible_chars,
                    nfkc=options.nfkc_normalize,
                    decode_html=options.decode_html_entities,
                    # 章节标题里的空格是结构分隔符（"第一章 章节名"），不是正文里的乱空格，
                    # 故对标题行不做汉字间空格清理；正文行仍照常清理。
                    remove_cjk_spaces=(
                        options.remove_cjk_spaces and not is_detected_chapter_line
                    ),
                )

            if compiled_replace_rules:
                raw_line = apply_compiled_replace_rules(raw_line, compiled_replace_rules)

            stripped = raw_line.strip()
            if is_detected_chapter_line and stripped:
                title = stripped
                if is_chapter_line:
                    chapter_seq += 1
                if is_chapter_line and options.normalize_chapter_title:
                    if options.force_normalize:
                        title = normalize_chapter(title)
                        if options.renumber_chapters:
                            title = self._renumber_title(title, chapter_seq)
                    else:
                        title = self._normalize_chapter_title(title, chapter_seq, options.renumber_chapters)
                if (
                    is_chapter_line
                    and options.renumber_chapters
                    and options.force_prefix_numbering
                ):
                    title = force_prefix_numbering(title, chapter_seq)
                if formatted_lines and formatted_lines[-1] != "":
                    formatted_lines.append("")
                    source_line_numbers.append(None)
                formatted_lines.append(title)
                source_line_numbers.append(line_number)
                formatted_lines.append("")
                source_line_numbers.append(None)
                continue

            if not stripped:
                formatted_lines.append("")
                source_line_numbers.append(line_number)
                continue

            if options.split_long_lines and len(stripped) >= options.split_threshold:
                parts = self._split_line(stripped)
            else:
                parts = [stripped]

            for part in parts:
                if options.normalize_indent:
                    formatted_lines.append(f"{self.DEFAULT_INDENT}{part}")
                else:
                    formatted_lines.append(part)
                source_line_numbers.append(line_number)

        if options.collapse_blank_lines:
            formatted_lines, source_line_numbers = self._collapse_blank_lines(
                formatted_lines,
                source_line_numbers,
            )

        formatted_lines, source_line_numbers = self._strip_leading_trailing_blanks(
            formatted_lines,
            source_line_numbers,
        )

        if options.convert_chinese in ("s2t", "t2s"):
            converter = opencc.OpenCC("s2t" if options.convert_chinese == "s2t" else "t2s")
            formatted_lines = [converter.convert(line) for line in formatted_lines]

        text = "\n".join(formatted_lines)
        chapter_output_line_numbers: set[int] = set()
        for i, src in enumerate(source_line_numbers):
            if src in chapter_line_numbers:
                chapter_output_line_numbers.add(i)

        processed = ProcessedDocument(
            text=text,
            lines=formatted_lines,
            source_line_numbers=source_line_numbers,
            removed_line_numbers=removed_line_numbers,
            inline_removals=inline_removals,
            chapter_line_numbers=chapter_line_numbers,
        )
        processed.chapters = self._build_chapter_list(
            formatted_lines,
            source_line_numbers,
            chapter_line_numbers,
        )
        return processed

    @staticmethod
    def _remove_noise_matches(
        raw_line: str,
        detection: DetectionItem,
        pattern_cache: dict[tuple[str, str], re.Pattern | None],
    ) -> tuple[str, list[str]]:
        if not detection.rule_pattern:
            return raw_line, []
        key = (detection.rule_kind, detection.rule_pattern)
        if key not in pattern_cache:
            try:
                pattern_cache[key] = (
                    compile_keyword(detection.rule_pattern, re.IGNORECASE)
                    if detection.rule_kind == "keyword"
                    else compile_pattern(detection.rule_pattern, re.IGNORECASE)
                )
            except (RegexSafetyError, re.error):
                pattern_cache[key] = None
        compiled = pattern_cache[key]
        if compiled is None:
            return raw_line, []

        # Scanning is performed on stripped lines. Applying the same rule to the
        # stripped source keeps anchored rules consistent; layout strips outer
        # whitespace later in the pipeline as well.
        candidate = raw_line.strip()
        matches = [match.group(0) for match in compiled.finditer(candidate) if match.group(0)]
        if not matches:
            return raw_line, []
        return compiled.sub("", candidate), matches

    @staticmethod
    def _renumber_title(title: str, seq: int) -> str:
        """Replace the chapter number in a '第N章 ...' title with seq."""
        return re.sub(r'(?<=\u7b2c)\d+(?=[\u7ae0\u8282\u5377\u96c6\u90e8\u7bc7\u56de])', str(seq), title, count=1)
        # replaces the digit(s) between 第 and 章/节/卷/集/部/篇/回

    @staticmethod
    def _normalize_chapter_title(title: str, seq: int, renumber: bool) -> str:
        m = _CHAPTER_PATTERN.match(title)
        if not m:
            return title
        prefix = m.group(1) or ""
        num_str = m.group(2)
        unit = m.group(3)
        rest = m.group(4).strip()

        if renumber:
            num = seq
        else:
            num = _cn2int(num_str)
            if num is None:
                return title

        rebuilt = f"{prefix}第{num}{unit}"
        if rest:
            rebuilt += f" {rest}"
        return rebuilt

    @staticmethod
    def _split_line(line: str) -> list[str]:
        return _split_line_impl(line)

    @staticmethod
    def _collapse_blank_lines(
        lines: list[str],
        source_numbers: list[int | None],
    ) -> tuple[list[str], list[int | None]]:
        out_lines: list[str] = []
        out_nums: list[int | None] = []
        prev_blank = False
        for line, num in zip(lines, source_numbers):
            is_blank = not line.strip()
            if is_blank and prev_blank:
                continue
            out_lines.append(line)
            out_nums.append(num)
            prev_blank = is_blank
        return out_lines, out_nums

    @staticmethod
    def _strip_leading_trailing_blanks(
        lines: list[str],
        source_numbers: list[int | None],
    ) -> tuple[list[str], list[int | None]]:
        pairs = list(zip(lines, source_numbers))
        while pairs and not pairs[0][0].strip():
            pairs.pop(0)
        while pairs and not pairs[-1][0].strip():
            pairs.pop()
        if not pairs:
            return [], []
        out_lines, out_nums = zip(*pairs)
        return list(out_lines), list(out_nums)

    @staticmethod
    def _build_chapter_list(
        lines: list[str],
        source_line_numbers: list[int | None],
        chapter_line_numbers: set[int],
    ) -> list[ProcessedChapter]:
        chapter_positions: list[tuple[int, str, int | None]] = []
        for output_index, (line, source_line_number) in enumerate(zip(lines, source_line_numbers)):
            if source_line_number not in chapter_line_numbers:
                continue
            chapter_positions.append((output_index, line.strip(), source_line_number))

        chapters: list[ProcessedChapter] = []
        for index, (output_line_index, title, source_line_number) in enumerate(chapter_positions):
            next_output_index = (
                chapter_positions[index + 1][0]
                if index + 1 < len(chapter_positions)
                else len(lines) + 1
            )

            preview_parts: list[str] = []
            for line in lines[output_line_index: next_output_index - 1]:
                stripped = line.strip()
                if not stripped:
                    continue
                preview_parts.append(stripped)
                if len(preview_parts) >= 4 or sum(len(part) for part in preview_parts) >= 180:
                    break

            preview_text = "\n".join(preview_parts) if preview_parts else "（本章暂无正文预览）"
            content_text = "\n".join(lines[output_line_index: next_output_index - 1]).strip()
            if not content_text:
                content_text = "（本章暂无正文内容）"
            chapters.append(
                ProcessedChapter(
                    title=title,
                    output_line_index=output_line_index,
                    source_line_number=source_line_number,
                    preview_text=preview_text,
                    content_text=content_text,
                )
            )

        return chapters
