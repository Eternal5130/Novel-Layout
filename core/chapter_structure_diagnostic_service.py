from __future__ import annotations

import re
from statistics import median

from core.editor_service import ChapterSection
from models.diagnostic_item import DiagnosticCategory, DiagnosticItem, DiagnosticSeverity
from models.document_state import DocumentState
from models.review_item import DetectionItem, DetectionKind, DetectionStatus

_CN_DIGIT_MAP = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
    "百": 100,
    "千": 1000,
    "万": 10000,
    "壹": 1,
    "贰": 2,
    "叁": 3,
    "肆": 4,
    "伍": 5,
    "陆": 6,
    "柒": 7,
    "捌": 8,
    "玖": 9,
    "拾": 10,
    "佰": 100,
    "仟": 1000,
}

_NUMBER_PATTERNS = (
    re.compile(r"第([零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟\d]{1,8})[章节回]"),
    re.compile(r"^[\s　]*(\d{1,5})[\s　]*[.．、:：,_—-]"),
    re.compile(r"^[\s　]*(?:chapter|episode|part|section|no[.、]?)\s*(\d{1,5})\b", re.IGNORECASE),
)

_WEAK_TITLE_PATTERNS = (
    re.compile(r"^[\s　]*(?:序章|楔子|引子|尾声|终章|番外|后记|前言)(?:[\s　:：·、._—-].*)?$"),
    re.compile(r"^[\s　]*[一二两三四五六七八九十百千万]{1,6}[、.．][\s　]*.{1,24}$"),
    re.compile(r"^[\s　]*(?:chapter|episode|part|section)\s*\d{1,5}\s+.{0,30}$", re.IGNORECASE),
)


class ChapterStructureDiagnosticService:
    def diagnose(
        self,
        *,
        document: DocumentState,
        detections: list[DetectionItem],
        sections: list[ChapterSection],
    ) -> list[DiagnosticItem]:
        chapter_items = [
            item
            for item in sorted(detections, key=lambda d: d.line_number)
            if item.kind == DetectionKind.CHAPTER and item.status != DetectionStatus.IGNORED
        ]
        items: list[DiagnosticItem] = []
        if not chapter_items:
            if document.lines:
                items.append(
                    DiagnosticItem(
                        category=DiagnosticCategory.CHAPTER,
                        severity=DiagnosticSeverity.WARNING,
                        title="未识别到章节结构",
                        message="当前文档没有可用章节，后续只能按全文处理。",
                        suggestion="检查章节规则，或在原文中选择标题样例生成章节规则。",
                    )
                )
            return items

        items.extend(self._number_sequence_issues(chapter_items))
        items.extend(self._duplicate_number_issues(chapter_items))
        items.extend(self._section_length_issues(document, sections))
        items.extend(self._consecutive_title_issues(document, sections))
        items.extend(self._missed_title_candidates(document, chapter_items))
        return items

    def _number_sequence_issues(self, chapters: list[DetectionItem]) -> list[DiagnosticItem]:
        numbered = [
            (item, number)
            for item in chapters
            if (number := self._extract_number(item.text)) is not None
        ]
        if len(numbered) < 3:
            return []

        items: list[DiagnosticItem] = []
        for (prev_item, prev_num), (item, num) in zip(numbered, numbered[1:]):
            if num == prev_num:
                continue
            if num < prev_num and not self._looks_like_special_boundary(item.text):
                items.append(
                    DiagnosticItem(
                        category=DiagnosticCategory.CHAPTER,
                        severity=DiagnosticSeverity.WARNING,
                        title="章节编号倒退",
                        message=f"{prev_item.text} 之后出现 {item.text}。",
                        suggestion="检查是否进入番外/新卷重编号，或是否存在误识别章节。",
                        line_number=item.line_number,
                        related_lines=[prev_item.line_number, item.line_number],
                    )
                )
            elif num - prev_num > 1 and num - prev_num <= 50:
                items.append(
                    DiagnosticItem(
                        category=DiagnosticCategory.CHAPTER,
                        severity=DiagnosticSeverity.ERROR,
                        title="疑似缺章",
                        message=f"{prev_item.text} 之后直接进入 {item.text}，中间跳过 {num - prev_num - 1} 个编号。",
                        suggestion="检查原文是否缺章，或中间章节标题是否未被规则识别。",
                        line_number=item.line_number,
                        related_lines=[prev_item.line_number, item.line_number],
                    )
                )
        return items

    def _duplicate_number_issues(self, chapters: list[DetectionItem]) -> list[DiagnosticItem]:
        by_number: dict[int, list[DetectionItem]] = {}
        for item in chapters:
            number = self._extract_number(item.text)
            if number is None:
                continue
            by_number.setdefault(number, []).append(item)

        items: list[DiagnosticItem] = []
        for number, group in by_number.items():
            if len(group) < 2:
                continue
            items.append(
                DiagnosticItem(
                    category=DiagnosticCategory.CHAPTER,
                    severity=DiagnosticSeverity.WARNING,
                    title=f"章节编号重复：第 {number} 章",
                    message=f"同一章节编号出现 {len(group)} 次。",
                    suggestion="检查是否重复正文，或是否进入新卷后重新编号。",
                    line_number=group[0].line_number,
                    related_lines=[item.line_number for item in group],
                )
            )
        return items

    def _section_length_issues(
        self,
        document: DocumentState,
        sections: list[ChapterSection],
    ) -> list[DiagnosticItem]:
        real_sections = [section for section in sections if section.title_line_number is not None]
        counts = [self._section_word_count(document, section) for section in real_sections]
        nonzero_counts = [count for count in counts if count > 0]
        if not nonzero_counts:
            return []

        mid = median(nonzero_counts)
        short_limit = max(80, int(mid * 0.15))
        long_limit = max(5000, int(mid * 3.5))
        items: list[DiagnosticItem] = []
        for section, count in zip(real_sections, counts):
            if count == 0:
                items.append(
                    DiagnosticItem(
                        category=DiagnosticCategory.CHAPTER,
                        severity=DiagnosticSeverity.ERROR,
                        title="空章节",
                        message=f"{section.title} 没有正文内容。",
                        suggestion="检查是否连续章节标题，或正文是否被误删。",
                        line_number=section.title_line_number,
                    )
                )
            elif mid >= 500 and count < short_limit:
                items.append(
                    DiagnosticItem(
                        category=DiagnosticCategory.CHAPTER,
                        severity=DiagnosticSeverity.WARNING,
                        title="章节正文异常短",
                        message=f"{section.title} 仅 {count} 字，全书章节中位数约 {int(mid)} 字。",
                        suggestion="检查是否误把小标题识别为章节，或正文是否缺失。",
                        line_number=section.title_line_number,
                    )
                )
            elif count > long_limit:
                items.append(
                    DiagnosticItem(
                        category=DiagnosticCategory.CHAPTER,
                        severity=DiagnosticSeverity.WARNING,
                        title="章节正文异常长",
                        message=f"{section.title} 约 {count} 字，显著高于全书章节中位数 {int(mid)} 字。",
                        suggestion="检查本章内部是否有未识别出的章节标题。",
                        line_number=section.title_line_number,
                    )
                )
        return items

    def _consecutive_title_issues(
        self,
        document: DocumentState,
        sections: list[ChapterSection],
    ) -> list[DiagnosticItem]:
        items: list[DiagnosticItem] = []
        for prev, current in zip(sections, sections[1:]):
            if prev.title_line_number is None or current.title_line_number is None:
                continue
            between = document.lines[prev.title_line_number: current.title_line_number - 1]
            if any(line.strip() for line in between):
                continue
            items.append(
                DiagnosticItem(
                    category=DiagnosticCategory.CHAPTER,
                    severity=DiagnosticSeverity.WARNING,
                    title="连续章节标题",
                    message=f"{prev.title} 与 {current.title} 之间没有正文。",
                    suggestion="检查其中一行是否应作为卷名、副标题或普通正文。",
                    line_number=current.title_line_number,
                    related_lines=[prev.title_line_number, current.title_line_number],
                )
            )
        return items

    def _missed_title_candidates(
        self,
        document: DocumentState,
        chapters: list[DetectionItem],
    ) -> list[DiagnosticItem]:
        chapter_lines = {item.line_number for item in chapters}
        candidates: list[DiagnosticItem] = []
        for line_number, line in enumerate(document.lines, start=1):
            if line_number in chapter_lines:
                continue
            stripped = line.strip()
            if not stripped or len(stripped) > 36:
                continue
            if not self._is_isolated_line(document.lines, line_number):
                continue
            if not any(pattern.match(stripped) for pattern in _WEAK_TITLE_PATTERNS):
                continue
            candidates.append(
                DiagnosticItem(
                    category=DiagnosticCategory.CHAPTER,
                    severity=DiagnosticSeverity.INFO,
                    title="疑似未识别章节",
                    message=f"第 {line_number} 行“{stripped}”看起来像章节标题，但当前没有被识别。",
                    suggestion="可确认是否需要新增章节规则，或手动编辑标题格式。",
                    line_number=line_number,
                    detail=stripped,
                )
            )
            if len(candidates) >= 30:
                break
        return candidates

    @staticmethod
    def _extract_number(title: str) -> int | None:
        for pattern in _NUMBER_PATTERNS:
            match = pattern.search(title.strip())
            if not match:
                continue
            raw = match.group(1)
            if raw.isdigit():
                return int(raw)
            return ChapterStructureDiagnosticService._cn2int(raw)
        return None

    @staticmethod
    def _cn2int(raw: str) -> int | None:
        if not raw or not all(ch in _CN_DIGIT_MAP for ch in raw):
            return None
        total = 0
        section = 0
        for ch in raw:
            value = _CN_DIGIT_MAP[ch]
            if value < 10:
                section = section * 10 + value
            else:
                if section == 0:
                    section = 1
                total += section * value
                section = 0
        total += section
        return total if total > 0 else None

    @staticmethod
    def _looks_like_special_boundary(title: str) -> bool:
        return any(token in title for token in ("番外", "外传", "新卷", "卷", "部", "序章", "楔子"))

    @staticmethod
    def _section_word_count(document: DocumentState, section: ChapterSection) -> int:
        count = 0
        for line_number in section.body_line_numbers:
            if line_number == section.title_line_number:
                continue
            if 1 <= line_number <= len(document.lines):
                count += len(document.lines[line_number - 1].strip())
        return count

    @staticmethod
    def _is_isolated_line(lines: list[str], line_number: int) -> bool:
        index = line_number - 1
        prev_blank = index == 0 or not lines[index - 1].strip()
        next_blank = index >= len(lines) - 1 or not lines[index + 1].strip()
        return prev_blank or next_blank
