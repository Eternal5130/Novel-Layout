from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Callable
import hashlib
import re

from core.cancellation import OperationCancelled
from core.editor_service import ChapterSection
from models.diagnostic_item import DiagnosticCategory, DiagnosticItem, DiagnosticSeverity
from models.document_state import DocumentState
from models.review_item import DetectionItem, DetectionKind, DetectionStatus

_PUNCT_RE = re.compile(r"[\s　，。！？、；：,.!?;:'\"“”‘’（）()\[\]【】《》<>·…—\-_/\\|]+")


@dataclass(slots=True)
class _ParagraphRecord:
    line_number: int
    section_title: str
    section_line: int | None
    text: str
    normalized: str
    digest: str
    simhash: int


class DuplicateContentDiagnosticService:
    MIN_PARAGRAPH_CHARS = 30
    MIN_NEAR_PARAGRAPH_CHARS = 60
    MAX_ITEMS_PER_KIND = 30

    def diagnose(
        self,
        *,
        document: DocumentState,
        detections: list[DetectionItem],
        sections: list[ChapterSection],
        should_cancel: Callable[[], bool] | None = None,
        record_cache: dict[str, tuple[str, str, int] | None] | None = None,
    ) -> list[DiagnosticItem]:
        records = self._paragraph_records(document, detections, sections, should_cancel, record_cache)
        items: list[DiagnosticItem] = []
        items.extend(self._duplicate_chapters(sections, records))
        items.extend(self._exact_duplicate_paragraphs(records))
        items.extend(self._near_duplicate_paragraphs(records))
        items.extend(self._frequent_short_lines(document, detections, sections))
        return items

    def _paragraph_records(
        self,
        document: DocumentState,
        detections: list[DetectionItem],
        sections: list[ChapterSection],
        should_cancel: Callable[[], bool] | None = None,
        record_cache: dict[str, tuple[str, str, int] | None] | None = None,
    ) -> list[_ParagraphRecord]:
        excluded_lines = {
            item.line_number
            for item in detections
            if (
                item.kind == DetectionKind.NOISE
                and item.status == DetectionStatus.CONFIRMED
            )
            or item.kind == DetectionKind.CHAPTER
        }
        section_by_line: dict[int, ChapterSection] = {}
        for section in sections:
            for line_number in section.body_line_numbers:
                section_by_line[line_number] = section

        records: list[_ParagraphRecord] = []
        for line_number, line in enumerate(document.lines, start=1):
            if should_cancel is not None and line_number % 2000 == 0 and should_cancel():
                raise OperationCancelled
            if line_number in excluded_lines:
                continue
            text = line.strip()
            # The whole record payload (normalize regex + digest + simhash, the
            # last hashing every 4-gram) is a pure function of the stripped line,
            # so cache it by raw line text. A re-run after an edit then does only a
            # strip + dict hit for every unchanged line; just the edited
            # paragraph(s) are recomputed. ``None`` caches the "too short to score"
            # verdict so those lines also skip the regex on re-runs.
            if record_cache is not None:
                if text in record_cache:
                    cached = record_cache[text]
                    if cached is None:
                        continue
                    normalized, digest, simhash = cached
                else:
                    normalized = self._normalize(text)
                    if len(normalized) < self.MIN_PARAGRAPH_CHARS:
                        record_cache[text] = None
                        continue
                    cached = (normalized, self._digest(normalized), self._simhash(normalized))
                    record_cache[text] = cached
                    normalized, digest, simhash = cached
            else:
                normalized = self._normalize(text)
                if len(normalized) < self.MIN_PARAGRAPH_CHARS:
                    continue
                digest = self._digest(normalized)
                simhash = self._simhash(normalized)
            section = section_by_line.get(line_number)
            records.append(
                _ParagraphRecord(
                    line_number=line_number,
                    section_title=section.title if section is not None else "全文",
                    section_line=section.title_line_number if section is not None else None,
                    text=text,
                    normalized=normalized,
                    digest=digest,
                    simhash=simhash,
                )
            )
        return records

    def _duplicate_chapters(
        self,
        sections: list[ChapterSection],
        records: list[_ParagraphRecord],
    ) -> list[DiagnosticItem]:
        records_by_section: dict[int, list[_ParagraphRecord]] = defaultdict(list)
        for record in records:
            if record.section_line is not None:
                records_by_section[record.section_line].append(record)

        chapter_sets: list[tuple[ChapterSection, set[str]]] = []
        for section in sections:
            if section.title_line_number is None:
                continue
            digests = {record.digest for record in records_by_section.get(section.title_line_number, [])}
            if len(digests) >= 5:
                chapter_sets.append((section, digests))

        items: list[DiagnosticItem] = []
        for index, (left, left_set) in enumerate(chapter_sets):
            for right, right_set in chapter_sets[index + 1:]:
                smaller = min(len(left_set), len(right_set))
                larger = max(len(left_set), len(right_set))
                if smaller == 0 or smaller / larger < 0.6:
                    continue
                shared = len(left_set & right_set)
                similarity = shared / len(left_set | right_set)
                if similarity < 0.82:
                    continue
                items.append(
                    DiagnosticItem(
                        category=DiagnosticCategory.DUPLICATE,
                        severity=DiagnosticSeverity.ERROR,
                        title="疑似重复章节",
                        message=f"{left.title} 与 {right.title} 正文相似度约 {similarity:.0%}，共有 {shared} 个重复段落。",
                        suggestion="建议左右对照检查，通常保留前一章、处理后一章重复内容。",
                        line_number=right.title_line_number,
                        related_lines=[left.title_line_number or left.start_line, right.title_line_number or right.start_line],
                    )
                )
                if len(items) >= self.MAX_ITEMS_PER_KIND:
                    return items
        return items

    def _exact_duplicate_paragraphs(self, records: list[_ParagraphRecord]) -> list[DiagnosticItem]:
        by_digest: dict[str, list[_ParagraphRecord]] = defaultdict(list)
        for record in records:
            by_digest[record.digest].append(record)

        items: list[DiagnosticItem] = []
        for group in by_digest.values():
            if len(group) < 2:
                continue
            group = sorted(group, key=lambda item: item.line_number)
            if len(group) > 12:
                items.append(
                    DiagnosticItem(
                        category=DiagnosticCategory.DUPLICATE,
                        severity=DiagnosticSeverity.INFO,
                        title="高频重复段落",
                        message=f"同一段落出现 {len(group)} 次，可能是页脚、水印或固定提示。",
                        suggestion="如果确认是冗余内容，可添加冗余规则；如果是口头禅/格式句，可忽略。",
                        line_number=group[0].line_number,
                        related_lines=[record.line_number for record in group[:20]],
                        detail=group[0].text[:180],
                        suggested_rule_pattern=self._exact_line_pattern(group[0].text),
                        suggested_rule_description=f"高频重复内容建议（出现 {len(group)} 次）",
                    )
                )
            else:
                items.append(
                    DiagnosticItem(
                        category=DiagnosticCategory.DUPLICATE,
                        severity=DiagnosticSeverity.WARNING,
                        title="重复段落",
                        message=f"同一段正文出现 {len(group)} 次。",
                        suggestion="检查是否为重复粘贴；确认后可删除后出现的位置。",
                        line_number=group[1].line_number,
                        related_lines=[record.line_number for record in group],
                        detail=group[0].text[:180],
                    )
                )
            if len(items) >= self.MAX_ITEMS_PER_KIND:
                break
        return items

    def _frequent_short_lines(
        self,
        document: DocumentState,
        detections: list[DetectionItem],
        sections: list[ChapterSection],
    ) -> list[DiagnosticItem]:
        """Find repeated short prompts that paragraph scoring intentionally skips."""
        chapter_lines = {
            item.line_number
            for item in detections
            if item.kind == DetectionKind.CHAPTER
        }
        covered_noise_lines = {
            item.line_number
            for item in detections
            if item.kind == DetectionKind.NOISE
        }
        section_by_line: dict[int, int] = {}
        for section_index, section in enumerate(sections):
            for line_number in section.body_line_numbers:
                section_by_line[line_number] = section_index

        groups: dict[str, list[int]] = defaultdict(list)
        for line_number, line in enumerate(document.lines, start=1):
            if line_number in chapter_lines or line_number in covered_noise_lines:
                continue
            text = line.strip()
            normalized = self._normalize(text)
            if len(normalized) < 8 or len(normalized) >= self.MIN_PARAGRAPH_CHARS:
                continue
            groups[text].append(line_number)

        items: list[DiagnosticItem] = []
        for text, line_numbers in groups.items():
            if len(line_numbers) < 8:
                continue
            spread = len({section_by_line.get(line) for line in line_numbers})
            if len(sections) > 1 and spread < 4:
                continue
            if len(sections) <= 1 and len(line_numbers) < 12:
                continue
            items.append(
                DiagnosticItem(
                    category=DiagnosticCategory.DUPLICATE,
                    severity=DiagnosticSeverity.INFO,
                    title="高频重复提示语",
                    message=f"同一提示语出现 {len(line_numbers)} 次，分布在约 {spread} 个章节区段。",
                    suggestion="可生成精确整行冗余规则，保存前仍会显示完整命中预览。",
                    line_number=line_numbers[0],
                    related_lines=line_numbers[:20],
                    detail=text[:180],
                    suggested_rule_pattern=self._exact_line_pattern(text),
                    suggested_rule_description=f"高频重复提示语建议（出现 {len(line_numbers)} 次）",
                )
            )
            if len(items) >= self.MAX_ITEMS_PER_KIND:
                break
        return items

    @staticmethod
    def _exact_line_pattern(text: str) -> str:
        return rf"^\s*{re.escape(text)}\s*$"

    def _near_duplicate_paragraphs(self, records: list[_ParagraphRecord]) -> list[DiagnosticItem]:
        candidates = [
            record
            for record in records
            if len(record.normalized) >= self.MIN_NEAR_PARAGRAPH_CHARS
        ]
        buckets: dict[tuple[int, int], list[_ParagraphRecord]] = defaultdict(list)
        for record in candidates:
            for band in range(4):
                key = (band, (record.simhash >> (band * 16)) & 0xFFFF)
                buckets[key].append(record)

        seen_pairs: set[tuple[int, int]] = set()
        items: list[DiagnosticItem] = []
        for bucket_records in buckets.values():
            if len(bucket_records) < 2 or len(bucket_records) > 80:
                continue
            for left_index, left in enumerate(bucket_records):
                for right in bucket_records[left_index + 1:]:
                    if left.digest == right.digest:
                        continue
                    pair = tuple(sorted((left.line_number, right.line_number)))
                    if pair in seen_pairs:
                        continue
                    seen_pairs.add(pair)
                    length_ratio = min(len(left.normalized), len(right.normalized)) / max(
                        len(left.normalized), len(right.normalized)
                    )
                    if length_ratio < 0.75:
                        continue
                    distance = self._hamming(left.simhash, right.simhash)
                    if distance > 4:
                        continue
                    items.append(
                        DiagnosticItem(
                            category=DiagnosticCategory.DUPLICATE,
                            severity=DiagnosticSeverity.INFO,
                            title="近似重复段落",
                            message=f"第 {left.line_number} 行与第 {right.line_number} 行高度相似，simhash 距离 {distance}。",
                            suggestion="检查是否是轻微改字后的重复正文或防盗残留。",
                            line_number=right.line_number,
                            related_lines=[left.line_number, right.line_number],
                            detail=f"{left.text[:120]}\n---\n{right.text[:120]}",
                        )
                    )
                    if len(items) >= self.MAX_ITEMS_PER_KIND:
                        return items
        return items

    @staticmethod
    def _normalize(text: str) -> str:
        return _PUNCT_RE.sub("", text).lower()

    @staticmethod
    def _digest(text: str) -> str:
        return hashlib.sha1(text.encode("utf-8")).hexdigest()

    @staticmethod
    def _simhash(text: str) -> int:
        weights = [0] * 64
        grams = DuplicateContentDiagnosticService._char_grams(text)
        for gram in grams:
            value = int(hashlib.blake2b(gram.encode("utf-8"), digest_size=8).hexdigest(), 16)
            for bit in range(64):
                if value & (1 << bit):
                    weights[bit] += 1
                else:
                    weights[bit] -= 1
        result = 0
        for bit, weight in enumerate(weights):
            if weight > 0:
                result |= 1 << bit
        return result

    @staticmethod
    def _char_grams(text: str) -> list[str]:
        if len(text) <= 4:
            return [text]
        return [text[index: index + 4] for index in range(len(text) - 3)]

    @staticmethod
    def _hamming(left: int, right: int) -> int:
        return (left ^ right).bit_count()
