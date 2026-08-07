from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from core.chapter_title import is_first_chapter_title
from models.document_state import DocumentState
from models.review_item import DetectionItem, DetectionKind, DetectionStatus


@dataclass(slots=True)
class ChapterSection:
    title: str
    start_line: int
    end_line: int
    title_line_number: int | None
    body_line_numbers: Sequence[int]


class EditorService:
    def build_sections(
        self,
        document: DocumentState,
        detections: list[DetectionItem],
    ) -> list[ChapterSection]:
        chapter_items = sorted(
            [
                item
                for item in detections
                if item.kind == DetectionKind.CHAPTER and item.status != DetectionStatus.IGNORED
            ],
            key=lambda item: item.line_number,
        )

        if not chapter_items:
            return [
                ChapterSection(
                    title="全文",
                    start_line=1,
                    end_line=len(document.lines),
                    title_line_number=None,
                    body_line_numbers=self._body_line_numbers(document, 1, len(document.lines), None),
                )
            ]

        sections: list[ChapterSection] = []

        # Front matter can itself match chapter rules (for example "序章" or
        # "楔子"). The novel body starts at the first numbered chapter 1.
        first_main_index = next(
            (
                index
                for index, item in enumerate(chapter_items)
                if is_first_chapter_title(item.text)
            ),
            None,
        )
        if first_main_index is not None:
            chapter_items = chapter_items[first_main_index:]

        first_chapter_line = chapter_items[0].line_number
        has_front_matter = any(
            line.strip() for line in document.lines[: first_chapter_line - 1]
        )
        if has_front_matter:
            sections.append(
                ChapterSection(
                    title="前言",
                    start_line=1,
                    end_line=first_chapter_line - 1,
                    title_line_number=None,
                    body_line_numbers=self._body_line_numbers(
                        document, 1, first_chapter_line - 1, None
                    ),
                )
            )

        for index, item in enumerate(chapter_items):
            start_line = item.line_number
            end_line = (
                chapter_items[index + 1].line_number - 1
                if index + 1 < len(chapter_items)
                else len(document.lines)
            )
            sections.append(
                ChapterSection(
                    title=item.text.strip(),
                    start_line=start_line,
                    end_line=end_line,
                    title_line_number=item.line_number,
                    body_line_numbers=self._body_line_numbers(
                        document,
                        start_line,
                        end_line,
                        item.line_number,
                    ),
                )
            )

        return sections

    def section_for_line(
        self,
        sections: list[ChapterSection],
        line_number: int,
    ) -> ChapterSection | None:
        if not sections:
            return None
        for section in sections:
            if section.start_line <= line_number <= section.end_line:
                return section
        if line_number < sections[0].start_line:
            return sections[0]
        return sections[-1]

    def paragraph_line_for_focus(
        self,
        section: ChapterSection | None,
        focus_line: int,
    ) -> int | None:
        if section is None or not section.body_line_numbers:
            return None
        if focus_line in section.body_line_numbers:
            return focus_line
        for line_number in section.body_line_numbers:
            if line_number > focus_line:
                return line_number
        return section.body_line_numbers[0]

    def update_line(self, document: DocumentState, line_number: int, new_text: str) -> DocumentState:
        lines = list(document.lines)
        lines[line_number - 1] = new_text
        return document.with_lines(lines)

    def insert_line_after(
        self,
        document: DocumentState,
        line_number: int,
        new_text: str,
    ) -> tuple[DocumentState, int]:
        lines = list(document.lines)
        insert_index = max(0, min(line_number, len(lines)))
        lines.insert(insert_index, new_text)
        return document.with_lines(lines), insert_index + 1

    def delete_line(
        self,
        document: DocumentState,
        line_number: int,
    ) -> tuple[DocumentState, int]:
        lines = list(document.lines)
        if not (1 <= line_number <= len(lines)):
            return document, max(1, min(line_number, len(lines)))

        del lines[line_number - 1]
        focus_line = max(1, min(line_number, len(lines) if lines else 1))
        return document.with_lines(lines), focus_line

    def replace_range(
        self,
        document: DocumentState,
        start_line: int,
        end_line: int,
        new_text: str,
    ) -> DocumentState:
        """Replace the inclusive line span [start_line, end_line] with new_text.

        new_text is split on newlines into one-or-more replacement lines, so a
        whole chapter (title + body) can be rewritten in a single edit.
        """
        lines = list(document.lines)
        start_index = max(0, start_line - 1)
        end_index = max(start_index, min(len(lines), end_line))
        lines[start_index:end_index] = new_text.split("\n")
        return document.with_lines(lines)

    def delete_lines(
        self,
        document: DocumentState,
        line_numbers: set[int],
    ) -> tuple[DocumentState, int]:
        """Delete every 1-based line number in line_numbers at once.

        Returns the new document and a sensible focus line (the first deleted
        position, clamped into the shortened document).
        """
        targets = {ln for ln in line_numbers if 1 <= ln <= len(document.lines)}
        if not targets:
            return document, 1
        kept = [
            line
            for index, line in enumerate(document.lines, start=1)
            if index not in targets
        ]
        focus_line = max(1, min(min(targets), len(kept) if kept else 1))
        return document.with_lines(kept), focus_line

    def replace_in_section(
        self,
        document: DocumentState,
        section: ChapterSection,
        find_text: str,
        replace_text: str,
    ) -> tuple[DocumentState, int]:
        if not find_text:
            return document, 0

        lines = list(document.lines)
        replace_count = 0
        for index in range(section.start_line - 1, section.end_line):
            count = lines[index].count(find_text)
            if count == 0:
                continue
            lines[index] = lines[index].replace(find_text, replace_text)
            replace_count += count

        if replace_count == 0:
            return document, 0
        return document.with_lines(lines), replace_count

    def _body_line_numbers(
        self,
        document: DocumentState,
        start_line: int,
        end_line: int,
        title_line_number: int | None,
    ) -> Sequence[int]:
        # A range is iterable, supports O(1) membership (used by
        # paragraph_line_for_focus) and indexing, and — unlike list(range(...)) —
        # allocates nothing, so building sections for a 100k-line document no
        # longer materialises 100k ints on every scan/edit.
        return range(start_line, end_line + 1)
