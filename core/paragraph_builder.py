from __future__ import annotations

from collections.abc import Callable, Iterable

from core.cancellation import OperationCancelled
from core.chapter_title import is_first_chapter_title
from models.paragraph import Paragraph, ParagraphKind
from models.review_item import DetectionItem, DetectionKind, DetectionStatus


class ParagraphBuilder:
    """Classify cleaned lines without rewriting text or merging hard wraps."""

    def build(
        self,
        cleaned_lines: Iterable[tuple[int, str]],
        detections: list[DetectionItem],
        should_cancel: Callable[[], bool] | None = None,
    ) -> list[Paragraph]:
        if should_cancel is not None and should_cancel():
            raise OperationCancelled
        chapters = sorted(
            (item for item in detections
             if item.kind == DetectionKind.CHAPTER and item.status != DetectionStatus.IGNORED),
            key=lambda item: item.line_number,
        )
        first_main = next(
            (index for index, item in enumerate(chapters) if is_first_chapter_title(item.text)),
            0,
        )
        detected_numbers = {item.line_number for item in chapters}
        main_numbers = {item.line_number for item in chapters[first_main:]}
        paragraphs: list[Paragraph] = []
        for index, (source_number, line) in enumerate(cleaned_lines, start=1):
            if index % 1000 == 0 and should_cancel is not None and should_cancel():
                raise OperationCancelled
            text = line.strip()
            if not text:
                kind = ParagraphKind.BLANK
            elif source_number in main_numbers:
                kind = ParagraphKind.TITLE
            elif source_number in detected_numbers:
                kind = ParagraphKind.FRONT_MATTER
            else:
                kind = ParagraphKind.BODY
            paragraphs.append(Paragraph(kind, text, [source_number]))
        return paragraphs
