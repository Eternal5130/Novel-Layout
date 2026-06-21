from __future__ import annotations

from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QKeySequenceEdit,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from models.shortcut_settings import (
    DEFAULT_SHORTCUTS,
    SHORTCUT_DEFS,
    ShortcutSettings,
)
from ui import tokens
from ui import tokens


class ShortcutSettingsDialog(QDialog):
    """Let the user customize keyboard shortcuts for common actions."""

    def __init__(self, settings: ShortcutSettings, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("快捷键设置")
        self.resize(440, 480)
        self._result: ShortcutSettings | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        hint = QLabel(
            "点击对应输入框后按下想要的组合键即可修改。识别表格内的快捷键仅在选中识别结果列表时生效。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(tokens.HINT_LABEL_QSS)
        layout.addWidget(hint)

        form = QFormLayout()
        form.setSpacing(8)
        self._editors: dict[str, QKeySequenceEdit] = {}
        for action_id, label, _default in SHORTCUT_DEFS:
            editor = QKeySequenceEdit(QKeySequence(settings.get(action_id)), self)
            # Capture a single chord only — multi-key sequences would confuse
            # single-action shortcuts.
            editor.setMaximumSequenceLength(1)
            self._editors[action_id] = editor
            form.addRow(label, editor)
        layout.addLayout(form)

        reset_button = QPushButton("恢复默认", self)
        reset_button.clicked.connect(self._reset_defaults)
        layout.addWidget(reset_button)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel,
            self,
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _reset_defaults(self) -> None:
        for action_id, editor in self._editors.items():
            editor.setKeySequence(QKeySequence(DEFAULT_SHORTCUTS[action_id]))

    def _on_accept(self) -> None:
        bindings: dict[str, str] = {}
        seen: dict[str, str] = {}
        for action_id, editor in self._editors.items():
            seq = editor.keySequence().toString()
            if not seq:
                QMessageBox.warning(
                    self,
                    "快捷键不能为空",
                    "每个操作都需要绑定一个快捷键。请检查空白项。",
                )
                return
            if seq in seen:
                QMessageBox.warning(
                    self,
                    "快捷键冲突",
                    f"快捷键 {seq} 同时绑定到了多个操作，请改成不同的组合键。",
                )
                return
            seen[seq] = action_id
            bindings[action_id] = seq

        self._result = ShortcutSettings(bindings=bindings)
        self.accept()

    def result_settings(self) -> ShortcutSettings | None:
        return self._result
