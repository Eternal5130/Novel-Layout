from __future__ import annotations

import pytest

from core.cancellation import OperationCancelled
from core.noise_scan_service import NoiseScanService
from models.document_state import DocumentState
from models.rule_set import NoiseAction, NoiseConfidence, ScanRule


def _document(text: str) -> DocumentState:
    return DocumentState.from_text(text, source_path=None, encoding="UTF-8")


def test_default_rules_detect_urls_case_insensitively() -> None:
    items = NoiseScanService().detect(
        _document("正文\n访问 HTTPS://example.com\n镜像 WWW.example.com")
    )

    assert [(item.line_number, item.matched_text) for item in items] == [
        (2, "HTTPS://"),
        (3, "WWW."),
    ]


def test_returns_all_same_line_hits_in_rule_order_with_metadata() -> None:
    rules = [
        ScanRule(
            kind="keyword",
            pattern="广告A",
            description="广告 A",
            confidence="high",
            action="remove_match",
        ),
        ScanRule(kind="regex", pattern=r"广告B+", description="广告 B"),
    ]

    items = NoiseScanService(rules).detect_line_all(7, "  正文广告A中间广告BBB结束  ")

    assert [item.matched_text for item in items] == ["广告A", "广告BBB"]
    assert [item.rule_index for item in items] == [0, 1]
    assert items[0].text == "正文广告A中间广告BBB结束"
    assert items[0].confidence is NoiseConfidence.HIGH
    assert items[0].action is NoiseAction.REMOVE_MATCH
    assert items[0].reason == "匹配冗余内容规则：广告 A"


def test_ignores_disabled_empty_and_unsafe_rules() -> None:
    service = NoiseScanService(
        [
            ScanRule(kind="keyword", pattern="广告", enabled=False),
            ScanRule(kind="regex", pattern=""),
            ScanRule(kind="regex", pattern=r"(a+)+$"),
        ]
    )

    assert service.detect_line_all(1, "广告 aaaaa") == []
    assert service.detect_line(1, "广告 aaaaa") is None


def test_reports_progress_and_honors_cancellation() -> None:
    document = _document("\n".join(["正文"] * 1000))
    progress: list[tuple[int, int]] = []
    service = NoiseScanService([])

    service.detect(document, progress_cb=lambda current, total: progress.append((current, total)))
    assert progress == [(1000, 1000)]

    with pytest.raises(OperationCancelled):
        service.detect(document, should_cancel=lambda: True)
