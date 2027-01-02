from __future__ import annotations

import pytest

from core.cancellation import OperationCancelled
from core.chapter_scan_service import ChapterScanService
from models.document_state import DocumentState
from models.review_item import DetectionItem, DetectionKind
from models.rule_set import ScanRule


def _document(text: str) -> DocumentState:
    return DocumentState.from_text(text, source_path=None, encoding="UTF-8")


def test_detects_chapters_and_preserves_rule_metadata() -> None:
    rules = [
        ScanRule(
            kind="regex",
            pattern=r"^第[一二三\d]+章.{0,20}$",
            description="数字章节",
        ),
        ScanRule(kind="keyword", pattern="序章", description="固定标题"),
    ]

    items = ChapterScanService(rules).detect(
        _document(" 第一章 起点 \n这是一段正文。\n序章")
    )

    assert [(item.line_number, item.text) for item in items] == [
        (1, "第一章 起点"),
        (3, "序章"),
    ]
    assert items[0].rule_index == 0
    assert items[0].rule_pattern == rules[0].pattern
    assert items[0].matched_text == "第一章 起点"
    assert items[0].reason == "匹配章节标题规则：数字章节"


def test_skips_disabled_invalid_and_overlong_rules_or_lines() -> None:
    service = ChapterScanService(
        [
            ScanRule(kind="regex", pattern=r"(a+)+$"),
            ScanRule(kind="keyword", pattern="正文", enabled=False),
            ScanRule(kind="regex", pattern=r"^标题"),
        ]
    )

    assert service.detect_line(1, "正文") is None
    assert service.detect_line(2, "标题" + "长" * 100) is None


def test_valid_hint_overrides_rule_detection_on_the_same_line() -> None:
    hint = DetectionItem(
        kind=DetectionKind.CHAPTER,
        line_number=1,
        text="目录标题",
        reason="EPUB 目录结构",
    )
    service = ChapterScanService([ScanRule(kind="keyword", pattern="正文标题")])

    items = service.detect(_document("正文标题"), hints=[hint])

    assert items == [hint]


def test_reports_progress_and_honors_cancellation() -> None:
    document = _document("\n".join(["正文"] * 1000))
    progress: list[tuple[int, int]] = []
    service = ChapterScanService([])

    service.detect(document, progress_cb=lambda current, total: progress.append((current, total)))
    assert progress == [(1000, 1000)]

    with pytest.raises(OperationCancelled):
        service.detect(document, should_cancel=lambda: True)


def test_detect_line_strips_invisible_chars_on_fallback() -> None:
    service = ChapterScanService(
        [ScanRule(kind="regex", pattern=r"^第\d+章.+$", description="章节")]
    )

    hit = service.detect_line(1, "\u200b第10章章节名（1）\u200b")

    assert hit is not None
    assert hit.line_number == 1
    assert hit.matched_text == "第10章章节名（1）"


def test_detect_line_strips_invisible_chars_before_length_limit() -> None:
    service = ChapterScanService(
        [ScanRule(kind="regex", pattern=r"^第\d+章.+$", description="章节")]
    )
    raw = "\u200b" * 20 + "第10章 " + "题" * 80

    assert len(raw.strip()) > 100
    hit = service.detect_line(1, raw)
    assert hit is not None
    assert hit.matched_text == "第10章 " + "题" * 80


def test_rule_manager_chapter_max_len_matches_scan_service() -> None:
    from core.chapter_scan_service import MAX_CHAPTER_TITLE_LENGTH
    from ui.rule_manager_dialog import _CHAPTER_MAX_LEN

    assert _CHAPTER_MAX_LEN == MAX_CHAPTER_TITLE_LENGTH == 100
