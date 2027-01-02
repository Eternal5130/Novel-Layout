from __future__ import annotations

import re
from typing import Callable

from core.cancellation import OperationCancelled
from core.paragraph_builder import ParagraphBuilder
from core.paragraph_formatter import ParagraphFormatter
from core.safe_regex import RegexSafetyError, compile_keyword, compile_pattern
from core.text_normalizer import (
    apply_compiled_replace_rules,
    compile_replace_rules,
    normalize_for_noise_scan_with_map,
    normalize_line,
)
from models.document_state import DocumentState
from models.paragraph import ParagraphKind
from models.processed_document import InlineRemoval, LayoutOptions, ProcessedChapter, ProcessedDocument
from models.review_item import DetectionItem, DetectionKind, DetectionStatus
from models.rule_set import NoiseAction


class LayoutProcessor:
    """Clean, classify and apply the single fixed novel layout."""

    def apply(
        self,
        document: DocumentState,
        detections: list[DetectionItem],
        options: LayoutOptions,
        replace_rules: list | None = None,
        progress_cb: Callable[[int, int], None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> ProcessedDocument:
        cleaned_lines, removed_numbers, inline_removals = self._clean_lines(
            document, detections, options, replace_rules, progress_cb, should_cancel,
        )
        paragraphs = ParagraphBuilder().build(cleaned_lines, detections, should_cancel)
        lines, source_numbers = ParagraphFormatter().format(
            paragraphs, options.to_format_options(), should_cancel,
        )
        chapter_numbers = {
            number for paragraph in paragraphs if paragraph.kind == ParagraphKind.TITLE
            for number in paragraph.source_line_numbers
        }
        return ProcessedDocument(
            text="\n".join(lines),
            lines=lines,
            source_line_numbers=source_numbers,
            removed_line_numbers=removed_numbers,
            inline_removals=inline_removals,
            chapter_line_numbers=chapter_numbers,
            chapters=self._build_chapter_list(lines, source_numbers, chapter_numbers),
            paragraphs=paragraphs,
        )

    def _clean_lines(
        self,
        document: DocumentState,
        detections: list[DetectionItem],
        options: LayoutOptions,
        replace_rules: list | None,
        progress_cb: Callable[[int, int], None] | None,
        should_cancel: Callable[[], bool] | None,
    ) -> tuple[list[tuple[int, str]], set[int], list[InlineRemoval]]:
        """Stage one: confirmed noise removal and character-level cleanup."""
        if should_cancel is not None and should_cancel():
            raise OperationCancelled
        detected_chapter_line_numbers = {
            item.line_number for item in detections
            if item.kind == DetectionKind.CHAPTER and item.status != DetectionStatus.IGNORED
        }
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

        cleaned_lines: list[tuple[int, str]] = []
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

            cleaned_lines.append((line_number, raw_line))
        return cleaned_lines, removed_line_numbers, inline_removals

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
        raw_matches = [match.group(0) for match in compiled.finditer(candidate) if match.group(0)]
        removed: list[str] = []
        cleaned = candidate
        if raw_matches:
            cleaned = compiled.sub("", candidate)
            removed.extend(raw_matches)

        # Run the deobfuscated fallback on the remaining text as well so lines
        # mixing plain and obfuscated hits for the same rule are fully cleaned.
        norm_text, norm_spans = normalize_for_noise_scan_with_map(cleaned)
        if not norm_text or norm_text == cleaned:
            return (cleaned, removed) if removed else (raw_line, [])
        raw_spans: list[tuple[int, int]] = []
        for match in compiled.finditer(norm_text):
            if match.start() == match.end():
                continue
            raw_spans.append((norm_spans[match.start()][0], norm_spans[match.end() - 1][1]))
        if not raw_spans:
            return (cleaned, removed) if removed else (raw_line, [])

        merged: list[tuple[int, int]] = []
        for start, end in sorted(raw_spans):
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))

        removed.extend(cleaned[start:end] for start, end in merged)
        for start, end in reversed(merged):
            cleaned = cleaned[:start] + cleaned[end:]
        return cleaned, removed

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
                else len(lines)
            )

            preview_parts: list[str] = []
            for line in lines[output_line_index: next_output_index]:
                stripped = line.strip()
                if not stripped:
                    continue
                preview_parts.append(stripped)
                if len(preview_parts) >= 4 or sum(len(part) for part in preview_parts) >= 180:
                    break

            preview_text = "\n".join(preview_parts) if preview_parts else "（本章暂无正文预览）"
            content_text = "\n".join(lines[output_line_index: next_output_index]).strip()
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
