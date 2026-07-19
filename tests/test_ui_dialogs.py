from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QDialogButtonBox, QLabel, QTableWidget

from models.ai_settings import AiSettings
from models.processed_document import InlineRemoval, ProcessedDocument
from models.review_item import DetectionItem, DetectionKind, DetectionStatus
from models.rule_set import NoiseAction, NoiseConfidence, ReplaceRule, RuleSet, ScanRule
from models.shortcut_settings import ShortcutSettings
from ui.ai_settings_dialog import AiSettingsDialog
from ui.chapter_edit_dialog import ChapterEditDialog
from ui.export_summary_dialog import ExportSummaryDialog
from ui.rule_manager_dialog import RuleManagerDialog
from ui.shortcut_settings_dialog import ShortcutSettingsDialog


def test_chapter_edit_dialog_saves_edited_text(qtbot) -> None:
    dialog = ChapterEditDialog("第一章", "原文")
    qtbot.addWidget(dialog)
    dialog.editor.setPlainText("修改后")

    with qtbot.waitSignal(dialog.accepted, timeout=1000):
        qtbot.mouseClick(dialog.save_button, Qt.LeftButton)

    assert dialog.edited_text() == "修改后"


def test_export_summary_lists_line_and_inline_removals(qtbot) -> None:
    processed = ProcessedDocument(
        text="正文",
        lines=["正文"],
        removed_line_numbers={2},
        inline_removals=[
            InlineRemoval(
                source_line_number=3,
                removed_text="广告",
                confidence=NoiseConfidence.HIGH,
                rule_description="片段规则",
            )
        ],
    )
    detections = [
        DetectionItem(
            kind=DetectionKind.NOISE,
            line_number=2,
            text="整行广告",
            reason="test",
            status=DetectionStatus.CONFIRMED,
            confidence=NoiseConfidence.HIGH,
            action=NoiseAction.REMOVE_LINE,
            rule_description="整行规则",
        ),
        DetectionItem(
            kind=DetectionKind.NOISE,
            line_number=4,
            text="待确认",
            reason="test",
        ),
    ]
    dialog = ExportSummaryDialog(
        processed_document=processed,
        detections=detections,
        source_line_count=4,
        source_word_count=20,
    )
    qtbot.addWidget(dialog)

    table = dialog.findChild(QTableWidget)
    labels = [label.text() for label in dialog.findChildren(QLabel)]

    assert table.rowCount() == 2
    assert table.item(0, 0).text() == "整行"
    assert table.item(1, 0).text() == "片段"
    assert any("仍有 1 条冗余" in text for text in labels)


def test_rule_manager_can_disable_reorder_delete_and_save(qtbot) -> None:
    dialog = RuleManagerDialog(
        RuleSet(
            chapter_rules=[
                ScanRule(kind="keyword", pattern="规则A"),
                ScanRule(kind="keyword", pattern="规则B"),
            ],
            noise_rules=[ScanRule(kind="keyword", pattern="广告")],
            replace_rules=[ReplaceRule(pattern="--", replacement="——")],
        )
    )
    qtbot.addWidget(dialog)
    chapter_tab = dialog._chapter_tab
    chapter_tab._table.item(0, 0).setCheckState(Qt.Unchecked)
    chapter_tab._table.selectRow(1)
    qtbot.mouseClick(chapter_tab._btn_up, Qt.LeftButton)
    chapter_tab._table.selectRow(1)
    qtbot.mouseClick(chapter_tab._btn_delete, Qt.LeftButton)

    buttons = dialog.findChild(QDialogButtonBox)
    with qtbot.waitSignal(dialog.accepted, timeout=1000):
        qtbot.mouseClick(buttons.button(QDialogButtonBox.Save), Qt.LeftButton)

    assert [rule.pattern for rule in dialog.rule_set.chapter_rules] == ["规则B"]


def test_shortcut_dialog_rejects_conflicts_and_saves_unique_bindings(qtbot, monkeypatch) -> None:
    dialog = ShortcutSettingsDialog(ShortcutSettings.with_defaults())
    qtbot.addWidget(dialog)
    warnings: list[str] = []
    monkeypatch.setattr(
        "ui.shortcut_settings_dialog.QMessageBox.warning",
        lambda _parent, _title, message: warnings.append(message),
    )
    dialog._editors["open"].setKeySequence(QKeySequence("Ctrl+O"))
    dialog._editors["scan"].setKeySequence(QKeySequence("Ctrl+O"))

    dialog._on_accept()
    assert warnings and dialog.result_settings() is None

    dialog._editors["scan"].setKeySequence(QKeySequence("F6"))
    dialog._on_accept()
    assert dialog.result_settings().get("scan") == "F6"


def test_ai_settings_dialog_collects_and_saves_without_network(qtbot) -> None:
    dialog = AiSettingsDialog(AiSettings())
    qtbot.addWidget(dialog)
    dialog.enabled_checkbox.setChecked(True)
    dialog.base_url_input.setText("https://api.example.com")
    dialog.model_combo.addItem("model")
    dialog.model_combo.setCurrentText("model")
    dialog.api_key_input.setText("token")
    dialog.temperature_input.setValue(0.5)

    dialog._on_save()
    result = dialog.result_settings()

    assert result.enabled is True
    assert result.base_url == "https://api.example.com"
    assert result.model == "model"
    assert result.api_key == "token"
    assert result.temperature == 0.5


def test_ai_settings_dialog_fetches_models_and_tests_connection_with_mock(
    qtbot,
    monkeypatch,
) -> None:
    dialog = AiSettingsDialog(AiSettings(base_url="api.example.com", model="old"))
    qtbot.addWidget(dialog)
    messages: list[str] = []
    calls: list[str] = []
    monkeypatch.setattr(
        "ui.ai_settings_dialog.AiRegexService.list_models",
        lambda _service: ["model-a", "model-b"],
    )
    monkeypatch.setattr(
        "ui.ai_settings_dialog.AiRegexService.test_connection",
        lambda _service: calls.append("tested"),
    )
    monkeypatch.setattr(
        "ui.ai_settings_dialog.QMessageBox.information",
        lambda _parent, _title, message: messages.append(message),
    )

    dialog.fetch_models_button.click()
    dialog.model_combo.setCurrentText("model-b")
    dialog.test_button.click()

    assert [dialog.model_combo.itemText(i) for i in range(dialog.model_combo.count())] == [
        "model-a",
        "model-b",
    ]
    assert calls == ["tested"]
    assert any("获取 2 个模型" in message for message in messages)
    assert any("成功调用 AI 接口" in message for message in messages)
