from __future__ import annotations

from PySide6.QtWidgets import QDialog


class _AcceptedChapterEditor:
    def __init__(self, title: str, text: str, parent=None) -> None:
        self.title = title
        self.text = text

    def exec(self) -> int:
        return QDialog.Accepted

    def edited_text(self) -> str:
        return "第一章 起点\n修改后的正文"


def test_edit_section_then_undo_and_redo(qtbot, monkeypatch, app_window, tmp_path) -> None:
    source = tmp_path / "edit.txt"
    source.write_text("第一章 起点\n原始正文", encoding="utf-8")
    app_window._open_path(source)
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)
    original_lines = list(app_window.document_state.lines)
    app_window.current_paragraph_line = 2
    monkeypatch.setattr("ui.app_window.ChapterEditDialog", _AcceptedChapterEditor)

    app_window.edit_current_section()
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    assert app_window.document_state.lines == ["第一章 起点", "修改后的正文"]
    assert app_window.undo_action.isEnabled()

    app_window.undo_action.trigger()
    assert app_window.document_state.lines == original_lines
    assert app_window.redo_action.isEnabled()

    app_window.redo_action.trigger()
    assert app_window.document_state.lines == ["第一章 起点", "修改后的正文"]
