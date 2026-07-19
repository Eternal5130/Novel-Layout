from __future__ import annotations

import threading

from core.editor_service import EditorService
from models.ai_settings import AiSettings
from models.document_state import DocumentState
from models.processed_document import LayoutOptions
from models.rule_set import RuleSet, ScanRule
from ui.tasks import AiRegexTask, DiagnosticTask, LayoutTask, ScanTask


def _document(text: str) -> DocumentState:
    return DocumentState.from_text(text, source_path=None, encoding="UTF-8")


def test_scan_task_emits_document_and_sorted_detections(qtbot) -> None:
    task = ScanTask(
        document=_document("广告\n第一章 起点"),
        detect_chapter=True,
        detect_noise=True,
        chapter_rules=[ScanRule(kind="regex", pattern=r"^第一章")],
        noise_rules=[ScanRule(kind="keyword", pattern="广告")],
    )

    with qtbot.waitSignal(task.signals.finished, timeout=1000) as blocker:
        task.run()

    document, detections = blocker.args
    assert document.lines == ["广告", "第一章 起点"]
    assert [(item.line_number, item.kind.value) for item in detections] == [
        (1, "noise"),
        (2, "chapter"),
    ]


def test_scan_task_emits_error_without_document(qtbot) -> None:
    task = ScanTask(document=None, detect_chapter=False, detect_noise=False)

    with qtbot.waitSignal(task.signals.error, timeout=1000) as blocker:
        task.run()

    assert "没有可扫描的文档" in blocker.args[0]


def test_cancelled_scan_task_emits_no_result(qtbot) -> None:
    cancel_event = threading.Event()
    cancel_event.set()
    task = ScanTask(
        document=_document("\n".join(["正文"] * 1000)),
        detect_chapter=True,
        detect_noise=False,
        chapter_rules=[],
        cancel_event=cancel_event,
    )
    emissions: list[str] = []
    task.signals.finished.connect(lambda *_args: emissions.append("finished"))
    task.signals.error.connect(lambda *_args: emissions.append("error"))

    task.run()
    qtbot.wait(10)

    assert emissions == []


def test_layout_task_emits_processed_document(qtbot) -> None:
    task = LayoutTask(
        document=_document("正文"),
        detections=[],
        options=LayoutOptions(normalize_indent=False),
    )

    with qtbot.waitSignal(task.signals.finished, timeout=1000) as blocker:
        task.run()

    assert blocker.args[0].text == "正文"


def test_ai_task_uses_service_and_emits_rules(qtbot, monkeypatch) -> None:
    expected = [object()]
    monkeypatch.setattr(
        "ui.tasks.AiRegexService.generate_rules",
        lambda *_args, **_kwargs: expected,
    )
    task = AiRegexTask(
        document=_document("广告"),
        settings=AiSettings(),
        rule_type="noise",
        selected_line_numbers=[1],
        existing_rules=[],
    )

    with qtbot.waitSignal(task.signals.finished, timeout=1000) as blocker:
        task.run()

    assert blocker.args[0] == expected


def test_diagnostic_task_runs_all_diagnostic_groups(qtbot) -> None:
    document = _document("正文")
    sections = EditorService().build_sections(document, [])
    task = DiagnosticTask(
        document=document,
        detections=[],
        sections=sections,
        rule_set=RuleSet(),
    )

    with qtbot.waitSignal(task.signals.finished, timeout=1000) as blocker:
        task.run()

    assert any(item.title == "未识别到章节结构" for item in blocker.args[0])
