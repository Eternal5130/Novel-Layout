from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core.ai_regex_service import (
    DEFAULT_RULE_TYPE_INSTRUCTIONS,
    DEFAULT_SYSTEM_PROMPT,
    AiRegexError,
    AiRegexService,
)
from models.ai_settings import AiSettings
from ui import tokens
from ui.error_dialog import show_scrollable_error


class AiSettingsDialog(QDialog):
    """Configure the optional OpenAI-compatible AI regex generator."""

    def __init__(self, settings: AiSettings, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("AI 设置")
        self.resize(620, 560)
        self._result: AiSettings | None = None
        self._chunk_size = settings.chunk_size

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        self.tabs = QTabWidget(self)
        self.tabs.addTab(self._build_connection_tab(settings), "连接设置")
        self.tabs.addTab(self._build_prompt_tab(settings), "提示词")
        layout.addWidget(self.tabs, 1)

        button_row = QHBoxLayout()
        self.test_button = QPushButton("测试连接")
        self.test_button.clicked.connect(self._test_connection)
        button_row.addWidget(self.test_button)
        button_row.addStretch(1)
        self.cancel_button = QPushButton("取消")
        self.cancel_button.clicked.connect(self.reject)
        button_row.addWidget(self.cancel_button)
        self.save_button = QPushButton("保存")
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self._on_save)
        button_row.addWidget(self.save_button)
        layout.addLayout(button_row)

        self._update_url_preview()

    # ------------------------------------------------------------------ tabs

    def _build_connection_tab(self, settings: AiSettings) -> QWidget:
        tab = QWidget(self)
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(4, 8, 4, 4)
        layout.setSpacing(10)

        self.enabled_checkbox = QCheckBox("启用 AI生成规则")
        self.enabled_checkbox.setChecked(settings.enabled)
        layout.addWidget(self.enabled_checkbox)

        form = QFormLayout()
        form.setSpacing(8)

        self.base_url_input = QLineEdit(settings.base_url)
        self.base_url_input.setPlaceholderText("https://api.deepseek.com")
        self.base_url_input.textChanged.connect(self._update_url_preview)
        form.addRow("接口地址", self.base_url_input)

        self.url_preview_label = QLabel(tab)
        self.url_preview_label.setWordWrap(True)
        self.url_preview_label.setStyleSheet(tokens.HINT_LABEL_QSS)
        form.addRow("", self.url_preview_label)

        self.api_key_input = QLineEdit(settings.api_key)
        self.api_key_input.setPlaceholderText("sk-...")
        form.addRow("API Key", self.api_key_input)

        self.model_combo = QComboBox(tab)
        self.model_combo.setMinimumWidth(260)
        if settings.model:
            self.model_combo.addItem(settings.model)
            self.model_combo.setCurrentText(settings.model)
        self.fetch_models_button = QPushButton("获取模型", tab)
        self.fetch_models_button.clicked.connect(self._fetch_models)
        model_row = QHBoxLayout()
        model_row.addWidget(self.model_combo, 1)
        model_row.addWidget(self.fetch_models_button)
        form.addRow("模型", model_row)

        self.temperature_input = QDoubleSpinBox()
        self.temperature_input.setRange(0.0, 2.0)
        self.temperature_input.setSingleStep(0.1)
        self.temperature_input.setValue(settings.temperature)
        form.addRow("temperature", self.temperature_input)

        layout.addLayout(form)

        layout.addWidget(QLabel("额外提示（可选，追加到系统提示词末尾）"))
        self.extra_input = QPlainTextEdit(settings.extra_instructions)
        self.extra_input.setPlaceholderText("例如：也删除“作者的话”整段、保留所有对话内容……")
        self.extra_input.setMaximumHeight(90)
        layout.addWidget(self.extra_input)

        privacy = QLabel(
            "⚠ 启用后，执行「AI生成规则」会将你在原文中选中的样例及少量上下文发送到配置的接口。"
            "请确认服务方与隐私可接受；API Key 以明文保存在本机配置文件中。"
        )
        privacy.setWordWrap(True)
        privacy.setStyleSheet(f"color: {tokens.WARN_TEXT}; font-size: 12px;")
        layout.addWidget(privacy)
        layout.addStretch(1)
        return tab

    def _build_prompt_tab(self, settings: AiSettings) -> QWidget:
        tab = QWidget(self)
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(4, 8, 4, 4)
        layout.setSpacing(8)

        hint = QLabel(
            "自定义提示词供高级用户调整 AI 生成规则的行为。留空即使用内置默认（占位符显示默认内容）。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(tokens.HINT_LABEL_QSS)
        layout.addWidget(hint)

        self.system_prompt_input = self._add_prompt_field(
            layout,
            title="系统提示词",
            value=settings.system_prompt,
            default_text=DEFAULT_SYSTEM_PROMPT,
            height=140,
        )
        self.chapter_instruction_input = self._add_prompt_field(
            layout,
            title="章节标题规则指令",
            value=settings.chapter_instruction,
            default_text=DEFAULT_RULE_TYPE_INSTRUCTIONS["chapter"],
            height=80,
        )
        self.noise_instruction_input = self._add_prompt_field(
            layout,
            title="冗余内容规则指令",
            value=settings.noise_instruction,
            default_text=DEFAULT_RULE_TYPE_INSTRUCTIONS["noise"],
            height=80,
        )
        self.replace_instruction_input = self._add_prompt_field(
            layout,
            title="替换规则指令",
            value=settings.replace_instruction,
            default_text=DEFAULT_RULE_TYPE_INSTRUCTIONS["replace"],
            height=80,
        )

        restore_row = QHBoxLayout()
        restore_row.addStretch(1)
        restore_all_button = QPushButton("全部恢复默认", tab)
        restore_all_button.clicked.connect(self._restore_all_prompts)
        restore_row.addWidget(restore_all_button)
        layout.addLayout(restore_row)
        layout.addStretch(1)
        return tab

    def _add_prompt_field(
        self,
        layout: QVBoxLayout,
        *,
        title: str,
        value: str,
        default_text: str,
        height: int,
    ) -> QPlainTextEdit:
        header = QHBoxLayout()
        header.addWidget(QLabel(title))
        header.addStretch(1)
        restore_button = QPushButton("恢复默认")
        header.addWidget(restore_button)
        layout.addLayout(header)

        editor = QPlainTextEdit(value)
        editor.setPlaceholderText(default_text)
        editor.setMaximumHeight(height)
        layout.addWidget(editor)

        # Restoring the default is just clearing the field (empty == default).
        restore_button.clicked.connect(editor.clear)
        return editor

    def _restore_all_prompts(self) -> None:
        self.system_prompt_input.clear()
        self.chapter_instruction_input.clear()
        self.noise_instruction_input.clear()
        self.replace_instruction_input.clear()

    # ------------------------------------------------------------- collectors

    def _collect(self) -> AiSettings:
        return AiSettings(
            enabled=self.enabled_checkbox.isChecked(),
            base_url=self.base_url_input.text().strip(),
            api_key=self.api_key_input.text().strip(),
            model=self.model_combo.currentText().strip(),
            chunk_size=self._chunk_size,
            temperature=self.temperature_input.value(),
            extra_instructions=self.extra_input.toPlainText().strip(),
            system_prompt=self.system_prompt_input.toPlainText().strip(),
            chapter_instruction=self.chapter_instruction_input.toPlainText().strip(),
            noise_instruction=self.noise_instruction_input.toPlainText().strip(),
            replace_instruction=self.replace_instruction_input.toPlainText().strip(),
        )

    def _settings_for_model_fetch(self) -> AiSettings:
        return self._collect()

    def _update_url_preview(self) -> None:
        settings = self._settings_for_model_fetch()
        url = AiRegexService(settings).chat_completions_url()
        if url:
            self.url_preview_label.setText(f"完整对话地址：{url}")
        else:
            self.url_preview_label.setText("完整对话地址：-")

    def _fetch_models(self) -> None:
        settings = self._settings_for_model_fetch()
        if not settings.base_url.strip():
            QMessageBox.information(self, "信息不全", "请先填写接口地址。")
            return

        current_model = settings.model
        self.fetch_models_button.setEnabled(False)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            models = AiRegexService(settings).list_models()
        except AiRegexError as exc:
            QApplication.restoreOverrideCursor()
            self.fetch_models_button.setEnabled(True)
            show_scrollable_error(self, "获取模型失败", str(exc))
            return
        except Exception as exc:  # pragma: no cover - defensive
            QApplication.restoreOverrideCursor()
            self.fetch_models_button.setEnabled(True)
            show_scrollable_error(self, "获取模型失败", str(exc))
            return
        QApplication.restoreOverrideCursor()
        self.fetch_models_button.setEnabled(True)

        self.model_combo.clear()
        self.model_combo.addItems(models)
        if current_model and current_model in models:
            self.model_combo.setCurrentText(current_model)
        elif models:
            self.model_combo.setCurrentIndex(0)
        QMessageBox.information(self, "获取成功", f"已获取 {len(models)} 个模型。")

    def _test_connection(self) -> None:
        settings = self._collect()
        if not settings.is_configured():
            QMessageBox.information(self, "信息不全", "请先填写接口地址和模型名。")
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            AiRegexService(settings).test_connection()
        except AiRegexError as exc:
            QApplication.restoreOverrideCursor()
            show_scrollable_error(self, "连接失败", str(exc))
            return
        except Exception as exc:  # pragma: no cover - defensive
            QApplication.restoreOverrideCursor()
            show_scrollable_error(self, "连接失败", str(exc))
            return
        QApplication.restoreOverrideCursor()
        QMessageBox.information(self, "连接成功", "已成功调用 AI 接口。")

    def _on_save(self) -> None:
        settings = self._collect()
        if settings.enabled and not settings.is_configured():
            QMessageBox.information(self, "信息不全", "启用前请填写接口地址和模型名。")
            return
        self._result = settings
        self.accept()

    def result_settings(self) -> AiSettings | None:
        return self._result
