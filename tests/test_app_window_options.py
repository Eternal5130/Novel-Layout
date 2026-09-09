from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

from models.document_state import DocumentState
from ui.app_window import AppWindow


LEGACY_LAYOUT = {
    "layout_preset": "web", "normalize_indent": False, "indent_text": "--",
    "indent_style": "halfwidth", "paragraph_spacing": "one",
    "title_blank_before": 0, "title_blank_after": 3,
    "punctuation": "fullwidth", "cleanup_blank_lines": False,
    "collapse_blank_lines": False, "split_long_lines": True, "split_threshold": 1,
}


def test_execute_action_keeps_original_user_facing_name(app_window) -> None:
    assert app_window.apply_action.text() == "\u6267\u884c\u6574\u7406"
    assert app_window.apply_action.shortcut().toString() == "Ctrl+R"


def test_old_layout_settings_are_ignored_without_resetting_independent_tools(app_window) -> None:
    app_window._apply_options({
        **LEGACY_LAYOUT, "layout_preset": "web",
        "strip_invisible": False, "decode_html": False, "remove_cjk_spaces": False,
        "detect_chapter": False, "auto_confirm_noise": True,
        "normalize_chapter_title": True, "renumber_chapters": True, "convert_chinese": "s2t",
    })
    data = app_window._collect_options()
    assert not LEGACY_LAYOUT.keys() & data.keys()
    assert not any(cb.isChecked() for cb in app_window._clean_detail_checkboxes())
    assert data["detect_chapter"] is False
    assert data["auto_confirm_noise"] is True
    assert data["normalize_chapter_title"] is True
    assert data["renumber_chapters"] is True
    assert data["convert_chinese"] == "s2t"


@pytest.mark.parametrize("preset", ["reader", "web", "keep", "custom", "invalid"])
def test_legacy_configuration_is_safe_on_startup_and_round_trip(
    qtbot, isolated_app_storage, preset
) -> None:
    path = isolated_app_storage / "view_settings.json"
    path.write_text(json.dumps({
        "options": {**LEGACY_LAYOUT, "layout_preset": preset, "decode_html": False, "convert_chinese": "t2s"},
        "preview_scale": 1.3,
    }), encoding="utf-8")
    window = AppWindow()
    qtbot.addWidget(window)
    expected = window._collect_options()
    assert not LEGACY_LAYOUT.keys() & expected.keys()
    assert expected["decode_html"] is False
    assert expected["convert_chinese"] == "t2s"
    window._persist_ui_state()
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["options"] == expected
    assert saved["preview_scale"] == 1.3
    restored = AppWindow()
    qtbot.addWidget(restored)
    assert restored._collect_options() == expected


def test_clean_master_and_busy_state_keep_content_controls_consistent(app_window) -> None:
    app_window.document_state = DocumentState.from_text("\u6b63\u6587", None, "UTF-8")
    app_window._on_clean_master_clicked()
    assert not any(cb.isChecked() for cb in app_window._clean_detail_checkboxes())
    app_window._set_busy(True, "\u5904\u7406\u4e2d")
    assert not app_window.apply_action.isEnabled()
    assert not app_window.chapter_format_combo.isEnabled()
    assert not app_window.convert_chinese_combo.isEnabled()
    app_window._set_busy(False, "\u5b8c\u6210")
    assert app_window.apply_action.isEnabled()
    assert app_window.chapter_format_combo.isEnabled()
    assert app_window.convert_chinese_combo.isEnabled()


def test_remaining_content_controls_are_labeled_and_keyboard_operable(app_window, qtbot) -> None:
    for control in (app_window.chapter_format_combo, app_window.convert_chinese_combo):
        assert control.accessibleName()
        assert any(label.buddy() is control for label in app_window.findChildren(QLabel))
        assert control.focusPolicy() != Qt.NoFocus
    app_window.convert_chinese_combo.setFocus()
    qtbot.keyClick(app_window.convert_chinese_combo, Qt.Key_Down)
    assert app_window.convert_chinese_combo.currentData() == "s2t"


def test_result_preview_preserves_visible_novel_indent(app_window) -> None:
    chapter = SimpleNamespace(
        title="\u7b2c\u4e00\u7ae0",
        output_line_index=0,
        content_text="\u7b2c\u4e00\u7ae0\n\u3000\u3000\u6b63\u6587\u9996\u53e5",
    )
    app_window._render_result_chapter_preview(chapter)
    assert "white-space: pre-wrap" in app_window._html_document(app_window._last_result_html_body)
    assert "\u3000\u3000\u6b63\u6587\u9996\u53e5" in app_window.result_chapter_preview.toPlainText()


@pytest.mark.parametrize("clean", [True, False])
def test_background_layout_ignores_legacy_punctuation_spacing_and_split_flags(app_window, qtbot, clean) -> None:
    dialogue = '\u5979\u8bf4\uff1a\u201c\u6b38\uff1f\u6211\uff1f\u201d\u4ed6\u8bf4\uff1a\u201c\u662f\u4f60\u3002\u201d\u96e8\u8fd8\u5728\u4e0b\u3002' * 40
    app_window.document_state = DocumentState.from_text('  \u7532,\u4e59\n\n' + dialogue + '\n\u4e19', None, "UTF-8")
    app_window.rule_set.replace_rules = []
    app_window._apply_options({
        **LEGACY_LAYOUT, "strip_invisible": clean, "decode_html": clean, "remove_cjk_spaces": clean,
    })
    app_window.apply_layout()
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)
    assert app_window.processed_document.lines == ["\u3000\u3000\u7532,\u4e59", "\u3000\u3000" + dialogue, "\u3000\u3000\u4e19"]
    assert app_window.processed_document.source_line_numbers == [1, 3, 4]
