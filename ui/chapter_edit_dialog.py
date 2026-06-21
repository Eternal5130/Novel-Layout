from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from ui import tokens


class ChapterEditDialog(QDialog):
    """Edit a whole chapter/section as free multi-line text.

    The text is the section's raw lines joined with newlines (title + body).
    On save, the caller replaces the original line span with edited_text().
    """

    def __init__(self, title: str, text: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("整段编辑")
        self.resize(720, 600)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        header = QLabel(f"正在编辑：{title}")
        header.setWordWrap(True)
        header.setStyleSheet("font-weight: 700; font-size: 14px;")
        layout.addWidget(header)

        hint = QLabel(
            "整段（含标题行）作为多行文本编辑，保存后整体替换。每一行对应原文一行；"
            "可自由增删行、合并段落。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(tokens.HINT_LABEL_QSS)
        layout.addWidget(hint)

        self.editor = QPlainTextEdit(self)
        self.editor.setPlainText(text)
        layout.addWidget(self.editor, 1)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        self.cancel_button = QPushButton("取消")
        self.cancel_button.clicked.connect(self.reject)
        button_row.addWidget(self.cancel_button)
        self.save_button = QPushButton("保存整段")
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self.accept)
        button_row.addWidget(self.save_button)
        layout.addLayout(button_row)

    def edited_text(self) -> str:
        return self.editor.toPlainText()
