from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator

import opencc

from core.cancellation import OperationCancelled
from core.chapter_normalizer import force_prefix_numbering, normalize_chapter
from models.format_options import NOVEL_INDENT, FormatOptions
from models.paragraph import Paragraph, ParagraphKind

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


class ParagraphFormatter:
    """Format paragraphs into output lines without mutating the input model."""

    def format(
        self,
        paragraphs: list[Paragraph],
        options: FormatOptions,
        should_cancel: Callable[[], bool] | None = None,
    ) -> tuple[list[str], list[int | None]]:
        if should_cancel is not None and should_cancel():
            raise OperationCancelled
        lines, source_numbers = self._layout_blank_lines(
            self._format_paragraphs(paragraphs, options, should_cancel),
        )
        if options.convert_chinese in ("s2t", "t2s"):
            converter = opencc.OpenCC(options.convert_chinese)
            for index, line in enumerate(lines):
                if index % 1000 == 0 and should_cancel is not None and should_cancel():
                    raise OperationCancelled
                lines[index] = converter.convert(line)
        return lines, source_numbers

    def _format_paragraphs(
        self,
        paragraphs: list[Paragraph],
        options: FormatOptions,
        should_cancel: Callable[[], bool] | None,
    ) -> Iterator[Paragraph]:
        chapter_seq = 0
        for index, paragraph in enumerate(paragraphs, start=1):
            if index % 1000 == 0 and should_cancel is not None and should_cancel():
                raise OperationCancelled
            if paragraph.kind == ParagraphKind.BLANK:
                yield paragraph
                continue

            text = paragraph.text.strip()
            if not text:
                yield Paragraph(ParagraphKind.BLANK, "", paragraph.source_line_numbers.copy())
                continue
            if paragraph.is_title:
                if paragraph.kind == ParagraphKind.TITLE:
                    chapter_seq += 1
                    if options.normalize_chapter_title:
                        if options.force_normalize:
                            text = normalize_chapter(text)
                            if options.renumber_chapters:
                                text = self._renumber_title(text, chapter_seq)
                        else:
                            text = self._normalize_chapter_title(text, chapter_seq, options.renumber_chapters)
                    if options.renumber_chapters and options.force_prefix_numbering:
                        text = force_prefix_numbering(text, chapter_seq)
                yield Paragraph(paragraph.kind, text, paragraph.source_line_numbers.copy())
                continue

            yield Paragraph(ParagraphKind.BODY, NOVEL_INDENT + text, paragraph.source_line_numbers.copy())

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
    def _layout_blank_lines(
        paragraphs: Iterable[Paragraph],
    ) -> tuple[list[str], list[int | None]]:
        """No body blanks; exactly one shared blank next to a heading.

        Reuse the first source blank when available. Generated blanks map to
        None, never to content. Leading/trailing blanks are not emitted.
        """
        lines: list[str] = []
        source_numbers: list[int | None] = []
        pending_blank_number: int | None = None
        has_pending_blank = False
        previous: Paragraph | None = None
        for paragraph in paragraphs:
            if paragraph.kind == ParagraphKind.BLANK:
                if not has_pending_blank:
                    pending_blank_number = paragraph.source_line_numbers[0] if paragraph.source_line_numbers else None
                    has_pending_blank = True
                continue
            if previous is not None and (paragraph.is_title or previous.is_title):
                lines.append("")
                source_numbers.append(pending_blank_number)
            lines.append(paragraph.text)
            source_numbers.append(paragraph.source_line_numbers[0] if paragraph.source_line_numbers else None)
            pending_blank_number = None
            has_pending_blank = False
            previous = paragraph
        return lines, source_numbers
