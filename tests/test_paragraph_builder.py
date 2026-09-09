from __future__ import annotations

import pytest

from core.cancellation import OperationCancelled
from core.paragraph_builder import ParagraphBuilder
from models.paragraph import Paragraph, ParagraphKind as Kind
from models.review_item import DetectionItem, DetectionKind, DetectionStatus


def _chapter(number, text, status=DetectionStatus.PENDING):
    return DetectionItem(DetectionKind.CHAPTER, number, text, "test", status=status)


def test_builder_classifies_front_matter_without_counting_it_as_a_chapter() -> None:
    detections = [_chapter(5, "第一章 开始"), _chapter(1, "序章")]
    paragraphs = ParagraphBuilder().build([
        (1, " 序章 "), (2, "说明"), (3, "  "), (5, "第一章 开始"), (6, "正文"),
    ], detections)
    assert paragraphs == [
        Paragraph(Kind.FRONT_MATTER, "序章", [1]), Paragraph(Kind.BODY, "说明", [2]),
        Paragraph(Kind.BLANK, "", [3]), Paragraph(Kind.TITLE, "第一章 开始", [5]),
        Paragraph(Kind.BODY, "正文", [6]),
    ]
    assert paragraphs[0].is_title
    assert not paragraphs[1].is_title


def test_builder_does_not_merge_hard_wraps_or_infer_unconfirmed_titles() -> None:
    paragraphs = ParagraphBuilder().build([
        (1, "上一行还未结束"), (2, "下一行也不会自动合并"), (3, "第一章 未识别"),
    ], [])
    assert len(paragraphs) == 3
    assert all(paragraph.kind == Kind.BODY for paragraph in paragraphs)
    assert [paragraph.source_line_numbers for paragraph in paragraphs] == [[1], [2], [3]]


def test_ignored_empty_and_removed_headings_do_not_become_titles() -> None:
    paragraphs = ParagraphBuilder().build(
        [(1, "序章"), (2, ""), (4, "正文")],
        [_chapter(1, "序章", DetectionStatus.IGNORED), _chapter(2, "第一章"), _chapter(3, "第二章")],
    )
    assert [paragraph.kind for paragraph in paragraphs] == [Kind.BODY, Kind.BLANK, Kind.BODY]


def test_without_an_explicit_first_chapter_all_detected_headings_stay_chapters() -> None:
    paragraphs = ParagraphBuilder().build([(1, "前言"), (2, "第五章")], [_chapter(1, "前言"), _chapter(2, "第五章")])
    assert [paragraph.kind for paragraph in paragraphs] == [Kind.TITLE, Kind.TITLE]


def test_empty_input_and_cancellation() -> None:
    assert ParagraphBuilder().build([], []) == []
    with pytest.raises(OperationCancelled):
        ParagraphBuilder().build([(1, "正文")], [], should_cancel=lambda: True)


def test_cancellation_is_checked_during_large_builds() -> None:
    checks = iter([False, True])
    with pytest.raises(OperationCancelled):
        ParagraphBuilder().build(((number, "正文") for number in range(1, 2001)), [], lambda: next(checks))
