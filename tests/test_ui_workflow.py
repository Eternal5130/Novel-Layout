from __future__ import annotations

from pathlib import Path
import threading

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog

from models.review_item import DetectionKind, DetectionStatus


class _AcceptedExportSummary:
    def __init__(self, **_kwargs) -> None:
        pass

    def exec(self) -> int:
        return QDialog.Accepted


def _wait_for_idle(qtbot, window) -> None:
    qtbot.waitUntil(lambda: not window._busy, timeout=5000)


def _open_text_through_action(qtbot, monkeypatch, window, path: Path) -> None:
    monkeypatch.setattr(
        "ui.app_window.QFileDialog.getOpenFileName",
        lambda *_args, **_kwargs: (str(path), "文本文件 (*.txt)"),
    )
    window.open_action.trigger()
    _wait_for_idle(qtbot, window)


def test_main_window_open_scan_confirm_layout_and_export(
    qtbot,
    monkeypatch,
    app_window,
    tmp_path,
) -> None:
    source = tmp_path / "workflow.txt"
    source.write_text(
        "第一章 起点\n她走进街角\n访问 https://example.com\n第二章 归途\n她回到旧港",
        encoding="utf-8",
    )
    output = tmp_path / "workflow_整理后.txt"

    _open_text_through_action(qtbot, monkeypatch, app_window, source)

    assert app_window.document_state.source_path == source
    assert app_window.file_label.text() == "当前文件：workflow.txt"
    assert app_window.chapter_count == 2
    assert app_window.noise_count == 1
    assert app_window.scan_action.isEnabled()
    assert app_window.apply_action.isEnabled()

    noise_source_row = next(
        index
        for index, item in enumerate(app_window.detections)
        if item.kind is DetectionKind.NOISE
    )
    source_index = app_window.detection_table_model.index(noise_source_row, 0)
    proxy_index = app_window.detection_filter_proxy_model.mapFromSource(source_index)
    app_window.detection_table.selectRow(proxy_index.row())
    qtbot.mouseClick(app_window.confirm_button, Qt.LeftButton)

    noise = app_window.detections[noise_source_row]
    assert noise.status is DetectionStatus.CONFIRMED

    app_window.apply_action.trigger()
    _wait_for_idle(qtbot, app_window)

    assert app_window.processed_document is not None
    assert "https://example.com" not in app_window.processed_document.text
    assert app_window.export_action.isEnabled()
    assert app_window.result_chapter_list.count() == 2

    monkeypatch.setattr("ui.app_window.ExportSummaryDialog", _AcceptedExportSummary)
    monkeypatch.setattr(
        "ui.app_window.QFileDialog.getSaveFileName",
        lambda *_args, **_kwargs: (str(output), "文本文件 (*.txt)"),
    )
    app_window.export_action.trigger()

    assert output.read_text(encoding="utf-8") == app_window.processed_document.text
    assert "已导出整理结果" in app_window.statusBar().currentMessage()


def test_front_matter_is_grouped_before_first_chapter(
    qtbot,
    monkeypatch,
    app_window,
    tmp_path,
) -> None:
    source = tmp_path / "front-matter.txt"
    source.write_text(
        "序章\n开场说明\n第一章 起点\n她走进街角\n第二章 归途\n她回到旧港",
        encoding="utf-8",
    )

    _open_text_through_action(qtbot, monkeypatch, app_window, source)

    assert [section.title for section in app_window.chapter_sections] == [
        "前言",
        "第一章 起点",
        "第二章 归途",
    ]
    assert [
        app_window.chapter_list.item(row).data(Qt.UserRole + 1)
        for row in range(app_window.chapter_list.count())
    ] == ["前言", "第一章 起点", "第二章 归途"]

    app_window.apply_action.trigger()
    _wait_for_idle(qtbot, app_window)

    assert [chapter.title for chapter in app_window.processed_document.chapters] == [
        "第一章 起点",
        "第二章 归途",
    ]
    assert [
        app_window.result_chapter_list.item(row).data(Qt.UserRole + 1)
        for row in range(app_window.result_chapter_list.count())
    ] == ["前言", "第一章 起点", "第二章 归途"]


def test_open_failure_returns_window_to_idle(qtbot, monkeypatch, app_window, tmp_path) -> None:
    source = tmp_path / "invalid.txt"
    source.write_bytes(b"\x81\x30\x81")
    errors: list[tuple[str, str]] = []
    monkeypatch.setattr(
        "ui.app_window.QMessageBox.critical",
        lambda _parent, title, message: errors.append((title, message)),
    )

    _open_text_through_action(qtbot, monkeypatch, app_window, source)

    assert errors
    assert errors[0][0] == "处理失败"
    assert "Unable to decode file" in errors[0][1]
    assert not app_window._busy
    assert app_window.open_action.isEnabled()


def test_opens_epub_through_main_window_action(qtbot, monkeypatch, app_window) -> None:
    sample = Path(__file__).resolve().parent.parent / "samples" / "05_EPUB读取_章节目录.epub"

    _open_text_through_action(qtbot, monkeypatch, app_window, sample)

    assert app_window.document_state.source_path == sample
    assert app_window.document_state.encoding == "UTF-8"
    assert app_window.chapter_count == 2
    assert [
        item.text for item in app_window.detections if item.kind is DetectionKind.CHAPTER
    ] == ["第一章 晨雾", "第二章 归途"]


def test_cancel_button_sets_event_and_restores_controls(qtbot, app_window) -> None:
    cancel_event = threading.Event()
    app_window._current_cancel_event = cancel_event
    app_window._set_busy(True, "处理中")

    qtbot.mouseClick(app_window.cancel_button, Qt.LeftButton)

    assert cancel_event.is_set()
    assert not app_window._busy
    assert app_window.open_action.isEnabled()
    assert app_window.statusBar().currentMessage() == "已取消当前操作。"


def test_diagnostics_tab_runs_background_analysis(qtbot, app_window, tmp_path) -> None:
    source = tmp_path / "diagnostics.txt"
    source.write_text("第一章 起点\n她走进街角", encoding="utf-8")
    app_window._open_path(source)
    _wait_for_idle(qtbot, app_window)

    app_window.preview_tabs.setCurrentWidget(app_window.diagnostics_tab)
    qtbot.waitUntil(
        lambda: not app_window._diag_tasks and not app_window._diagnostics_stale,
        timeout=5000,
    )

    assert app_window.diagnostics_summary_label.text() != "诊断分析中…"
    assert app_window.diagnostics_table.rowCount() == len(app_window.diagnostic_items)


def test_export_write_error_is_reported(qtbot, monkeypatch, app_window, tmp_path) -> None:
    source = tmp_path / "source.txt"
    source.write_text("第一章 起点\n正文", encoding="utf-8")
    _open_text_through_action(qtbot, monkeypatch, app_window, source)
    app_window.apply_action.trigger()
    _wait_for_idle(qtbot, app_window)

    errors: list[tuple[str, str]] = []
    monkeypatch.setattr("ui.app_window.ExportSummaryDialog", _AcceptedExportSummary)
    monkeypatch.setattr(
        "ui.app_window.QFileDialog.getSaveFileName",
        lambda *_args, **_kwargs: (str(tmp_path), "文本文件 (*.txt)"),
    )
    monkeypatch.setattr(
        "ui.app_window.show_scrollable_error",
        lambda _parent, title, message: errors.append((title, message)),
    )

    app_window.export_action.trigger()

    assert errors and errors[0][0] == "导出失败"
    assert "导出失败" in app_window.statusBar().currentMessage()
