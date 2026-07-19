from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from models.processed_document import ProcessedDocument
from models.review_item import DetectionItem, DetectionKind, DetectionStatus
from models.rule_set import NoiseAction


class ExportSummaryDialog(QDialog):
    """Show the effective deletion set immediately before a TXT export."""

    MAX_PREVIEW_ROWS = 50

    def __init__(
        self,
        *,
        processed_document: ProcessedDocument,
        detections: Iterable[DetectionItem],
        source_line_count: int,
        source_word_count: int,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("导出前检查")
        self.setMinimumSize(760, 520)

        confirmed_noise = [
            item
            for item in detections
            if item.kind == DetectionKind.NOISE and item.status == DetectionStatus.CONFIRMED
        ]
        pending_noise = sum(
            1
            for item in detections
            if item.kind == DetectionKind.NOISE and item.status == DetectionStatus.PENDING
        )
        ignored_noise = sum(
            1
            for item in detections
            if item.kind == DetectionKind.NOISE and item.status == DetectionStatus.IGNORED
        )
        line_removals = [
            item for item in confirmed_noise if item.action == NoiseAction.REMOVE_LINE
        ]

        layout = QVBoxLayout(self)
        intro = QLabel(
            "请在写入文件前核对本次实际删除内容。返回复核不会改变原文和识别状态。",
            self,
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        form.addRow("原文：", QLabel(f"{source_line_count:,} 行 | {source_word_count:,} 字", self))
        form.addRow(
            "整理后：",
            QLabel(
                f"{len(processed_document.lines):,} 行 | {sum(len(line.strip()) for line in processed_document.lines):,} 字 | {len(processed_document.chapters)} 章",
                self,
            ),
        )
        form.addRow("删除整行：", QLabel(f"{len(processed_document.removed_line_numbers):,} 行", self))
        form.addRow(
            "删除片段：",
            QLabel(
                f"{len(processed_document.inline_removals):,} 个命中 | {len({item.source_line_number for item in processed_document.inline_removals}):,} 行",
                self,
            ),
        )
        form.addRow("待处理冗余：", QLabel(f"{pending_noise:,} 条", self))
        form.addRow("已忽略冗余：", QLabel(f"{ignored_noise:,} 条", self))
        layout.addLayout(form)

        if pending_noise:
            warning = QLabel(
                f"仍有 {pending_noise} 条冗余识别结果未确认。它们不会被删除，但建议先返回复核。",
                self,
            )
            warning.setWordWrap(True)
            warning.setStyleSheet("color: #b45309;")
            layout.addWidget(warning)

        table = QTableWidget(0, 5, self)
        table.setHorizontalHeaderLabels(["方式", "原文行", "删除内容", "可信度", "规则"])
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setAlternatingRowColors(True)
        table.setWordWrap(False)
        table.horizontalHeader().setStretchLastSection(True)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)

        rows: list[tuple[str, int, str, str, str]] = []
        for item in sorted(line_removals, key=lambda value: value.line_number):
            rows.append(("整行", item.line_number, item.text, item.confidence.label, item.rule_description))
        for item in processed_document.inline_removals:
            rows.append(("片段", item.source_line_number, item.removed_text, item.confidence.label, item.rule_description))

        for mode, line_number, removed_text, confidence, description in rows[: self.MAX_PREVIEW_ROWS]:
            row = table.rowCount()
            table.insertRow(row)
            values = [mode, str(line_number), removed_text, confidence, description]
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setToolTip(value)
                if column in (0, 1, 3):
                    cell.setTextAlignment(Qt.AlignCenter)
                table.setItem(row, column, cell)

        if len(rows) > self.MAX_PREVIEW_ROWS:
            table.setToolTip(f"共 {len(rows)} 条，本表显示前 {self.MAX_PREVIEW_ROWS} 条。")
        layout.addWidget(table, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        buttons.button(QDialogButtonBox.Ok).setText("继续导出")
        buttons.button(QDialogButtonBox.Cancel).setText("返回复核")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
