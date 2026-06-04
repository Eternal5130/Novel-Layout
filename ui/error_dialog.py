from __future__ import annotations

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QPlainTextEdit, QVBoxLayout


def show_scrollable_error(parent, title: str, message: str) -> None:
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.resize(720, 460)

    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(16, 16, 16, 16)
    layout.setSpacing(10)

    label = QLabel(title, dialog)
    label.setWordWrap(True)
    layout.addWidget(label)

    detail = QPlainTextEdit(dialog)
    detail.setReadOnly(True)
    detail.setPlainText(message)
    layout.addWidget(detail, 1)

    buttons = QDialogButtonBox(QDialogButtonBox.Ok, dialog)
    buttons.accepted.connect(dialog.accept)
    layout.addWidget(buttons)

    dialog.exec()
