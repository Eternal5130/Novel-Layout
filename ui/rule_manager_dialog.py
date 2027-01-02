from __future__ import annotations

import json
import re

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QComboBox,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
    QMessageBox,
)

from core.chapter_scan_service import MAX_CHAPTER_TITLE_LENGTH
from core.rule_store import RuleStore
from models.rule_set import NoiseAction, NoiseConfidence, ReplaceRule, RuleSet, ScanRule
from core.safe_regex import RegexSafetyError, compile_keyword, compile_pattern
from ui import tokens

_PREVIEW_LIMIT = 50
# Reuse ChapterScanService's exact limit so live preview matches full scans.
_CHAPTER_MAX_LEN = MAX_CHAPTER_TITLE_LENGTH
_ERROR_COLOR = tokens.ERROR


_COL_ENABLED = 0
_COL_KIND = 1
_COL_PATTERN = 2
_COL_DESC = 3
_COL_CONFIDENCE = 4
_COL_ACTION = 5
_HEADERS = ["启用", "类型", "规则内容", "说明", "可信度", "处理方式"]

_TABLE_STYLE = tokens.table_qss("QTableWidget", tokens.RULE_TABLE_HEADER_QSS)


class _EditRuleDialog(QDialog):
    """Dialog to add or edit a rule, with a live preview of current-text hits."""

    def __init__(
        self,
        rule: ScanRule | None = None,
        mode: str = "match",
        sample_lines: list[str] | None = None,
        creating: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("新增规则" if rule is None or creating else "编辑规则")
        self.setMinimumWidth(460)
        self._mode = mode  # "match" = 章节标题（行首匹配），"search" = 冗余内容（任意位置）
        self._sample_lines = sample_lines or []

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self._kind_combo = QComboBox()
        self._kind_combo.addItem("正则表达式", "regex")
        self._kind_combo.addItem("关键词", "keyword")
        form.addRow("类型：", self._kind_combo)

        self._pattern_edit = QLineEdit()
        self._pattern_edit.setPlaceholderText("输入正则表达式或关键词")
        form.addRow("内容：", self._pattern_edit)

        self._desc_edit = QLineEdit()
        self._desc_edit.setPlaceholderText("可选说明")
        form.addRow("说明：", self._desc_edit)

        self._confidence_combo: QComboBox | None = None
        self._action_combo: QComboBox | None = None
        if self._mode == "search":
            self._confidence_combo = QComboBox()
            self._confidence_combo.addItem("高可信度", NoiseConfidence.HIGH.value)
            self._confidence_combo.addItem("中可信度", NoiseConfidence.MEDIUM.value)
            self._confidence_combo.addItem("低可信度", NoiseConfidence.LOW.value)
            form.addRow("可信度：", self._confidence_combo)

            self._action_combo = QComboBox()
            self._action_combo.addItem(NoiseAction.REMOVE_LINE.label, NoiseAction.REMOVE_LINE.value)
            self._action_combo.addItem(NoiseAction.REMOVE_MATCH.label, NoiseAction.REMOVE_MATCH.value)
            form.addRow("处理方式：", self._action_combo)

        layout.addLayout(form)

        self._preview_status = QLabel("")
        self._preview_status.setWordWrap(True)
        layout.addWidget(self._preview_status)

        self._preview_box = QPlainTextEdit()
        self._preview_box.setReadOnly(True)
        self._preview_box.setPlaceholderText("命中预览")
        self._preview_box.setMinimumHeight(140)
        layout.addWidget(self._preview_box)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("确认")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        if rule is not None:
            idx = self._kind_combo.findData(rule.kind)
            if idx >= 0:
                self._kind_combo.setCurrentIndex(idx)
            self._pattern_edit.setText(rule.pattern)
            self._desc_edit.setText(rule.description)
            if self._confidence_combo is not None:
                idx = self._confidence_combo.findData(rule.confidence.value)
                self._confidence_combo.setCurrentIndex(max(0, idx))
            if self._action_combo is not None:
                idx = self._action_combo.findData(rule.action.value)
                self._action_combo.setCurrentIndex(max(0, idx))

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(250)
        self._preview_timer.timeout.connect(self._update_preview)
        self._pattern_edit.textChanged.connect(self._preview_timer.start)
        self._kind_combo.currentIndexChanged.connect(self._preview_timer.start)
        if self._action_combo is not None:
            self._action_combo.currentIndexChanged.connect(self._preview_timer.start)
        self._update_preview()

    def _update_preview(self) -> None:
        pattern_text = self._pattern_edit.text()
        if not pattern_text:
            self._preview_status.setStyleSheet(f"color: {tokens.TEXT_SECONDARY};")
            self._preview_status.setText("输入内容后可在这里预览命中行。")
            self._preview_box.setPlainText("")
            return
        if not self._sample_lines:
            self._preview_status.setStyleSheet(f"color: {tokens.TEXT_SECONDARY};")
            self._preview_status.setText("打开文件后可在这里预览命中行。")
            self._preview_box.setPlainText("")
            return
        kind = self._kind_combo.currentData()
        try:
            compiled = (
                compile_keyword(pattern_text, re.IGNORECASE)
                if kind == "keyword"
                else compile_pattern(pattern_text, re.IGNORECASE)
            )
        except RegexSafetyError as exc:
            self._preview_status.setStyleSheet(f"color: {_ERROR_COLOR};")
            self._preview_status.setText(f"正则编译失败：{exc}")
            self._preview_box.setPlainText("")
            return

        hits: list[str] = []
        total = 0
        for line in self._sample_lines:
            stripped = line.strip()
            if not stripped:
                continue
            if self._mode == "match":
                if len(stripped) > _CHAPTER_MAX_LEN:
                    continue
                matched = compiled.match(stripped) is not None
            else:
                matched = compiled.search(stripped) is not None
            if matched:
                total += 1
                if len(hits) < _PREVIEW_LIMIT:
                    if self._action_combo is not None and self._action_combo.currentData() == NoiseAction.REMOVE_MATCH.value:
                        changed = compiled.sub("", stripped)
                        hits.append(f"{stripped}  →  {changed}")
                    else:
                        hits.append(stripped)

        self._preview_status.setStyleSheet(f"color: {tokens.TEXT_SECONDARY};")
        if total == 0:
            self._preview_status.setText("当前文本中没有命中行。")
        elif total > len(hits):
            self._preview_status.setText(f"命中 {total} 行（显示前 {len(hits)} 条）")
        else:
            self._preview_status.setText(f"命中 {total} 行")
        self._preview_box.setPlainText("\n".join(hits))

    def _on_accept(self) -> None:
        if not self._pattern_edit.text().strip():
            QMessageBox.warning(self, "提示", "规则内容不能为空。")
            return
        if self._kind_combo.currentData() == "regex":
            try:
                compile_pattern(self._pattern_edit.text().strip(), re.IGNORECASE)
            except RegexSafetyError as exc:
                QMessageBox.warning(self, "正则不安全", str(exc))
                return
        self.accept()

    def get_rule(self, original: ScanRule | None = None) -> ScanRule:
        confidence = (
            self._confidence_combo.currentData()
            if self._confidence_combo is not None
            else (original.confidence if original else NoiseConfidence.MEDIUM)
        )
        action = (
            self._action_combo.currentData()
            if self._action_combo is not None
            else (original.action if original else NoiseAction.REMOVE_LINE)
        )
        return ScanRule(
            kind=self._kind_combo.currentData(),
            pattern=self._pattern_edit.text().strip(),
            enabled=original.enabled if original else True,
            built_in=False,
            description=self._desc_edit.text().strip(),
            confidence=confidence,
            action=action,
        )


class _RuleTab(QWidget):
    """A tab containing one QTableWidget for a list of rules plus action buttons."""

    def __init__(
        self,
        rules: list[ScanRule],
        mode: str = "match",
        sample_lines: list[str] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._mode = mode
        self._sample_lines = sample_lines or []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)

        # Table
        self._table = QTableWidget(0, len(_HEADERS))
        self._table.setHorizontalHeaderLabels(_HEADERS)
        self._table.horizontalHeader().setSectionResizeMode(_COL_ENABLED, QHeaderView.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(_COL_KIND, QHeaderView.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(_COL_PATTERN, QHeaderView.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(_COL_DESC, QHeaderView.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(_COL_CONFIDENCE, QHeaderView.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(_COL_ACTION, QHeaderView.ResizeToContents)
        if self._mode != "search":
            self._table.setColumnHidden(_COL_CONFIDENCE, True)
            self._table.setColumnHidden(_COL_ACTION, True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.setAlternatingRowColors(True)
        self._table.itemSelectionChanged.connect(self._on_selection_changed)
        self._table.doubleClicked.connect(self._edit_rule)
        self._table.setStyleSheet(_TABLE_STYLE)
        layout.addWidget(self._table, 1)

        # Buttons
        btn_layout = QVBoxLayout()
        btn_layout.setAlignment(Qt.AlignTop)
        btn_layout.setSpacing(6)

        self._btn_add = QPushButton("新增")
        self._btn_edit = QPushButton("编辑")
        self._btn_delete = QPushButton("删除")
        self._btn_up = QPushButton("上移")
        self._btn_down = QPushButton("下移")

        self._btn_add.clicked.connect(self._add_rule)
        self._btn_edit.clicked.connect(self._edit_rule)
        self._btn_delete.clicked.connect(self._delete_rule)
        self._btn_up.clicked.connect(self._move_up)
        self._btn_down.clicked.connect(self._move_down)

        for btn in (self._btn_add, self._btn_edit, self._btn_delete, self._btn_up, self._btn_down):
            btn.setFixedWidth(64)
            btn_layout.addWidget(btn)

        layout.addLayout(btn_layout)

        self._populate(rules)
        self._on_selection_changed()

    def set_rules(self, rules: list[ScanRule]) -> None:
        self._populate(rules)
        self._on_selection_changed()

    def append_rules_dedup(self, rules: list[ScanRule]) -> int:
        existing = {
            (
                self._table.item(r, _COL_KIND).data(Qt.UserRole)
                if self._table.item(r, _COL_KIND)
                else "regex",
                self._table.item(r, _COL_PATTERN).text()
                if self._table.item(r, _COL_PATTERN)
                else "",
            )
            for r in range(self._table.rowCount())
        }
        added = 0
        for rule in rules:
            key = (rule.kind, rule.pattern)
            if key not in existing:
                self._append_row(rule)
                existing.add(key)
                added += 1
        if added > 0:
            self._table.selectRow(self._table.rowCount() - 1)
            self._on_selection_changed()
        return added

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------

    def get_rules(self) -> list[ScanRule]:
        """Read current table state back into ScanRule list."""
        rules: list[ScanRule] = []
        for row in range(self._table.rowCount()):
            enabled_item = self._table.item(row, _COL_ENABLED)
            enabled = enabled_item.checkState() == Qt.Checked if enabled_item else True
            kind_raw = self._table.item(row, _COL_KIND).data(Qt.UserRole) if self._table.item(row, _COL_KIND) else "regex"
            pattern = self._table.item(row, _COL_PATTERN).text() if self._table.item(row, _COL_PATTERN) else ""
            desc = self._table.item(row, _COL_DESC).text() if self._table.item(row, _COL_DESC) else ""
            confidence = self._table.item(row, _COL_CONFIDENCE).data(Qt.UserRole)
            action = self._table.item(row, _COL_ACTION).data(Qt.UserRole)
            rules.append(
                ScanRule(
                    kind=kind_raw,
                    pattern=pattern,
                    enabled=enabled,
                    built_in=False,
                    description=desc,
                    confidence=confidence or NoiseConfidence.MEDIUM,
                    action=action or NoiseAction.REMOVE_LINE,
                )
            )
        return rules

    def add_suggested_rule(self, rule: ScanRule) -> None:
        dialog = _EditRuleDialog(
            rule=rule,
            mode=self._mode,
            sample_lines=self._sample_lines,
            creating=True,
            parent=self,
        )
        if dialog.exec() == QDialog.Accepted:
            self._append_row(dialog.get_rule(rule))
            self._table.selectRow(self._table.rowCount() - 1)
            self._on_selection_changed()

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _populate(self, rules: list[ScanRule]) -> None:
        self._table.setRowCount(0)
        for rule in rules:
            self._append_row(rule)

    def _append_row(self, rule: ScanRule) -> None:
        row = self._table.rowCount()
        self._table.insertRow(row)
        self._set_row(row, rule)

    def _set_row(self, row: int, rule: ScanRule) -> None:
        # Enabled checkbox
        enabled_item = QTableWidgetItem()
        enabled_item.setCheckState(Qt.Checked if rule.enabled else Qt.Unchecked)
        enabled_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
        enabled_item.setTextAlignment(Qt.AlignCenter)
        self._table.setItem(row, _COL_ENABLED, enabled_item)

        # Kind — store raw value in UserRole for get_rules()
        kind_label = "正则" if rule.kind == "regex" else "关键词"
        kind_item = QTableWidgetItem(kind_label)
        kind_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        kind_item.setTextAlignment(Qt.AlignCenter)
        kind_item.setData(Qt.UserRole, rule.kind)
        self._table.setItem(row, _COL_KIND, kind_item)

        # Pattern
        pattern_item = QTableWidgetItem(rule.pattern)
        pattern_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        self._table.setItem(row, _COL_PATTERN, pattern_item)

        # Description
        desc_item = QTableWidgetItem(rule.description)
        desc_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        self._table.setItem(row, _COL_DESC, desc_item)

        confidence_item = QTableWidgetItem(rule.confidence.label)
        confidence_item.setData(Qt.UserRole, rule.confidence.value)
        confidence_item.setTextAlignment(Qt.AlignCenter)
        confidence_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        self._table.setItem(row, _COL_CONFIDENCE, confidence_item)

        action_item = QTableWidgetItem(rule.action.label)
        action_item.setData(Qt.UserRole, rule.action.value)
        action_item.setTextAlignment(Qt.AlignCenter)
        action_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        self._table.setItem(row, _COL_ACTION, action_item)

    def _current_row(self) -> int:
        rows = self._table.selectionModel().selectedRows()
        return rows[0].row() if rows else -1

    def _rule_at(self, row: int) -> ScanRule:
        enabled_item = self._table.item(row, _COL_ENABLED)
        enabled = enabled_item.checkState() == Qt.Checked if enabled_item else True
        kind_raw = self._table.item(row, _COL_KIND).data(Qt.UserRole) if self._table.item(row, _COL_KIND) else "regex"
        pattern = self._table.item(row, _COL_PATTERN).text() if self._table.item(row, _COL_PATTERN) else ""
        desc = self._table.item(row, _COL_DESC).text() if self._table.item(row, _COL_DESC) else ""
        confidence = self._table.item(row, _COL_CONFIDENCE).data(Qt.UserRole)
        action = self._table.item(row, _COL_ACTION).data(Qt.UserRole)
        return ScanRule(
            kind=kind_raw,
            pattern=pattern,
            enabled=enabled,
            built_in=False,
            description=desc,
            confidence=confidence or NoiseConfidence.MEDIUM,
            action=action or NoiseAction.REMOVE_LINE,
        )

    def _on_selection_changed(self) -> None:
        row = self._current_row()
        has_sel = row >= 0
        self._btn_edit.setEnabled(has_sel)
        self._btn_delete.setEnabled(has_sel)
        self._btn_up.setEnabled(has_sel and row > 0)
        self._btn_down.setEnabled(has_sel and row < self._table.rowCount() - 1)

    def _add_rule(self) -> None:
        dlg = _EditRuleDialog(mode=self._mode, sample_lines=self._sample_lines, parent=self)
        if dlg.exec() == QDialog.Accepted:
            self._append_row(dlg.get_rule())
            self._table.selectRow(self._table.rowCount() - 1)
            self._on_selection_changed()

    def _edit_rule(self) -> None:
        row = self._current_row()
        if row < 0:
            return
        original = self._rule_at(row)
        dlg = _EditRuleDialog(rule=original, mode=self._mode, sample_lines=self._sample_lines, parent=self)
        if dlg.exec() == QDialog.Accepted:
            self._set_row(row, dlg.get_rule(original))
            self._table.selectRow(row)

    def _delete_rule(self) -> None:
        row = self._current_row()
        if row < 0:
            return
        self._table.removeRow(row)
        self._on_selection_changed()

    def _move_up(self) -> None:
        row = self._current_row()
        if row <= 0:
            return
        self._swap_rows(row, row - 1)
        self._table.selectRow(row - 1)

    def _move_down(self) -> None:
        row = self._current_row()
        if row < 0 or row >= self._table.rowCount() - 1:
            return
        self._swap_rows(row, row + 1)
        self._table.selectRow(row + 1)

    def _swap_rows(self, a: int, b: int) -> None:
        rules = self.get_rules()
        rules[a], rules[b] = rules[b], rules[a]
        self._table.setRowCount(0)
        for rule in rules:
            self._append_row(rule)


_REPLACE_COL_ENABLED = 0
_REPLACE_COL_PATTERN = 1
_REPLACE_COL_REPLACEMENT = 2
_REPLACE_COL_DESC = 3
_REPLACE_HEADERS = ["启用", "匹配正则", "替换为", "说明"]


class _EditReplaceRuleDialog(QDialog):
    def __init__(
        self,
        rule: ReplaceRule | None = None,
        sample_lines: list[str] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("编辑替换规则" if rule else "新增替换规则")
        self.setMinimumWidth(520)
        self._sample_lines = sample_lines or []

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self._pattern_edit = QLineEdit()
        self._pattern_edit.setPlaceholderText("正则表达式，如 --")
        form.addRow("匹配正则：", self._pattern_edit)

        self._replacement_edit = QLineEdit()
        self._replacement_edit.setPlaceholderText("替换为，支持反向引用如 \\1")
        form.addRow("替换为：", self._replacement_edit)

        self._desc_edit = QLineEdit()
        self._desc_edit.setPlaceholderText("可选说明")
        form.addRow("说明：", self._desc_edit)

        layout.addLayout(form)

        self._preview_status = QLabel("")
        self._preview_status.setWordWrap(True)
        layout.addWidget(self._preview_status)

        self._preview_box = QPlainTextEdit()
        self._preview_box.setReadOnly(True)
        self._preview_box.setPlaceholderText("替换预览（原文本 → 替换后）")
        self._preview_box.setMinimumHeight(140)
        layout.addWidget(self._preview_box)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("确认")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        if rule is not None:
            self._pattern_edit.setText(rule.pattern)
            self._replacement_edit.setText(rule.replacement)
            self._desc_edit.setText(rule.description)

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(250)
        self._preview_timer.timeout.connect(self._update_preview)
        self._pattern_edit.textChanged.connect(self._preview_timer.start)
        self._replacement_edit.textChanged.connect(self._preview_timer.start)
        self._update_preview()

    def _update_preview(self) -> None:
        pattern_text = self._pattern_edit.text()
        replacement = self._replacement_edit.text()
        if not pattern_text:
            self._preview_status.setStyleSheet(f"color: {tokens.TEXT_SECONDARY};")
            self._preview_status.setText("输入匹配正则后可在这里预览替换效果。")
            self._preview_box.setPlainText("")
            return
        if not self._sample_lines:
            self._preview_status.setStyleSheet(f"color: {tokens.TEXT_SECONDARY};")
            self._preview_status.setText("打开文件后可在这里预览替换效果。")
            self._preview_box.setPlainText("")
            return
        try:
            compiled = compile_pattern(pattern_text, re.IGNORECASE)
        except RegexSafetyError as exc:
            self._preview_status.setStyleSheet(f"color: {_ERROR_COLOR};")
            self._preview_status.setText(f"正则编译失败：{exc}")
            self._preview_box.setPlainText("")
            return

        hits: list[str] = []
        total = 0
        for line in self._sample_lines:
            try:
                changed = compiled.sub(replacement, line)
            except re.error as exc:
                self._preview_status.setStyleSheet(f"color: {_ERROR_COLOR};")
                self._preview_status.setText(f"替换内容有误：{exc}")
                self._preview_box.setPlainText("")
                return
            if changed == line:
                continue
            total += 1
            if len(hits) < _PREVIEW_LIMIT:
                hits.append(f"{line.strip()}  →  {changed.strip()}")

        self._preview_status.setStyleSheet(f"color: {tokens.TEXT_SECONDARY};")
        if total == 0:
            self._preview_status.setText("当前文本中没有可替换的行。")
        elif total > len(hits):
            self._preview_status.setText(f"改动 {total} 行（显示前 {len(hits)} 条）")
        else:
            self._preview_status.setText(f"改动 {total} 行")
        self._preview_box.setPlainText("\n".join(hits))

    def _on_accept(self) -> None:
        if not self._pattern_edit.text().strip():
            QMessageBox.warning(self, "提示", "匹配正则不能为空。")
            return
        try:
            compile_pattern(self._pattern_edit.text().strip(), re.IGNORECASE)
        except RegexSafetyError as exc:
            QMessageBox.warning(self, "正则不安全", str(exc))
            return
        self.accept()

    def get_rule(self, original: ReplaceRule | None = None) -> ReplaceRule:
        return ReplaceRule(
            pattern=self._pattern_edit.text().strip(),
            replacement=self._replacement_edit.text(),
            enabled=original.enabled if original else True,
            built_in=False,
            description=self._desc_edit.text().strip(),
        )


class _ReplaceRuleTab(QWidget):
    def __init__(
        self,
        rules: list[ReplaceRule],
        sample_lines: list[str] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._sample_lines = sample_lines or []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)

        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(_REPLACE_HEADERS)
        self._table.horizontalHeader().setSectionResizeMode(_REPLACE_COL_ENABLED, QHeaderView.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(_REPLACE_COL_PATTERN, QHeaderView.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(_REPLACE_COL_REPLACEMENT, QHeaderView.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(_REPLACE_COL_DESC, QHeaderView.ResizeToContents)
        self._table.horizontalHeader().setMinimumSectionSize(90)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.setAlternatingRowColors(True)
        self._table.itemSelectionChanged.connect(self._on_selection_changed)
        self._table.doubleClicked.connect(self._edit_rule)
        self._table.setStyleSheet(_TABLE_STYLE)
        layout.addWidget(self._table, 1)

        btn_layout = QVBoxLayout()
        btn_layout.setAlignment(Qt.AlignTop)
        btn_layout.setSpacing(6)

        self._btn_add = QPushButton("新增")
        self._btn_edit = QPushButton("编辑")
        self._btn_delete = QPushButton("删除")
        self._btn_up = QPushButton("上移")
        self._btn_down = QPushButton("下移")

        self._btn_add.clicked.connect(self._add_rule)
        self._btn_edit.clicked.connect(self._edit_rule)
        self._btn_delete.clicked.connect(self._delete_rule)
        self._btn_up.clicked.connect(self._move_up)
        self._btn_down.clicked.connect(self._move_down)

        for btn in (self._btn_add, self._btn_edit, self._btn_delete, self._btn_up, self._btn_down):
            btn.setFixedWidth(64)
            btn_layout.addWidget(btn)

        layout.addLayout(btn_layout)
        self._populate(rules)
        self._on_selection_changed()

    def get_rules(self) -> list[ReplaceRule]:
        rules: list[ReplaceRule] = []
        for row in range(self._table.rowCount()):
            enabled_item = self._table.item(row, _REPLACE_COL_ENABLED)
            enabled = enabled_item.checkState() == Qt.Checked if enabled_item else True
            pattern = self._table.item(row, _REPLACE_COL_PATTERN).text() if self._table.item(row, _REPLACE_COL_PATTERN) else ""
            replacement = self._table.item(row, _REPLACE_COL_REPLACEMENT).text() if self._table.item(row, _REPLACE_COL_REPLACEMENT) else ""
            desc = self._table.item(row, _REPLACE_COL_DESC).text() if self._table.item(row, _REPLACE_COL_DESC) else ""
            rules.append(ReplaceRule(pattern=pattern, replacement=replacement, enabled=enabled, built_in=False, description=desc))
        return rules

    def _populate(self, rules: list[ReplaceRule]) -> None:
        self._table.setRowCount(0)
        for rule in rules:
            self._append_row(rule)

    def _append_row(self, rule: ReplaceRule) -> None:
        row = self._table.rowCount()
        self._table.insertRow(row)
        self._set_row(row, rule)

    def _set_row(self, row: int, rule: ReplaceRule) -> None:
        enabled_item = QTableWidgetItem()
        enabled_item.setCheckState(Qt.Checked if rule.enabled else Qt.Unchecked)
        enabled_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
        enabled_item.setTextAlignment(Qt.AlignCenter)
        self._table.setItem(row, _REPLACE_COL_ENABLED, enabled_item)

        pattern_item = QTableWidgetItem(rule.pattern)
        pattern_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        self._table.setItem(row, _REPLACE_COL_PATTERN, pattern_item)

        replacement_item = QTableWidgetItem(rule.replacement)
        replacement_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        self._table.setItem(row, _REPLACE_COL_REPLACEMENT, replacement_item)

        desc_item = QTableWidgetItem(rule.description)
        desc_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        self._table.setItem(row, _REPLACE_COL_DESC, desc_item)

    def _rule_at(self, row: int) -> ReplaceRule:
        enabled_item = self._table.item(row, _REPLACE_COL_ENABLED)
        enabled = enabled_item.checkState() == Qt.Checked if enabled_item else True
        pattern = self._table.item(row, _REPLACE_COL_PATTERN).text() if self._table.item(row, _REPLACE_COL_PATTERN) else ""
        replacement = self._table.item(row, _REPLACE_COL_REPLACEMENT).text() if self._table.item(row, _REPLACE_COL_REPLACEMENT) else ""
        desc = self._table.item(row, _REPLACE_COL_DESC).text() if self._table.item(row, _REPLACE_COL_DESC) else ""
        return ReplaceRule(pattern=pattern, replacement=replacement, enabled=enabled, built_in=False, description=desc)

    def _current_row(self) -> int:
        rows = self._table.selectionModel().selectedRows()
        return rows[0].row() if rows else -1

    def _on_selection_changed(self) -> None:
        row = self._current_row()
        has_sel = row >= 0
        self._btn_edit.setEnabled(has_sel)
        self._btn_delete.setEnabled(has_sel)
        self._btn_up.setEnabled(has_sel and row > 0)
        self._btn_down.setEnabled(has_sel and row < self._table.rowCount() - 1)

    def _add_rule(self) -> None:
        dlg = _EditReplaceRuleDialog(sample_lines=self._sample_lines, parent=self)
        if dlg.exec() == QDialog.Accepted:
            self._append_row(dlg.get_rule())
            self._table.selectRow(self._table.rowCount() - 1)
            self._on_selection_changed()

    def _edit_rule(self) -> None:
        row = self._current_row()
        if row < 0:
            return
        original = self._rule_at(row)
        dlg = _EditReplaceRuleDialog(rule=original, sample_lines=self._sample_lines, parent=self)
        if dlg.exec() == QDialog.Accepted:
            self._set_row(row, dlg.get_rule(original))
            self._table.selectRow(row)

    def _delete_rule(self) -> None:
        row = self._current_row()
        if row < 0:
            return
        self._table.removeRow(row)
        self._on_selection_changed()

    def _move_up(self) -> None:
        row = self._current_row()
        if row <= 0:
            return
        self._swap_rows(row, row - 1)
        self._table.selectRow(row - 1)

    def _move_down(self) -> None:
        row = self._current_row()
        if row < 0 or row >= self._table.rowCount() - 1:
            return
        self._swap_rows(row, row + 1)
        self._table.selectRow(row + 1)

    def _swap_rows(self, a: int, b: int) -> None:
        rules = self.get_rules()
        rules[a], rules[b] = rules[b], rules[a]
        self._table.setRowCount(0)
        for rule in rules:
            self._append_row(rule)

    def set_rules(self, rules: list[ReplaceRule]) -> None:
        self._populate(rules)
        self._on_selection_changed()

    def append_rules_dedup(self, rules: list[ReplaceRule]) -> int:
        existing = {
            self._table.item(r, _REPLACE_COL_PATTERN).text()
            if self._table.item(r, _REPLACE_COL_PATTERN)
            else ""
            for r in range(self._table.rowCount())
        }
        added = 0
        for rule in rules:
            if rule.pattern not in existing:
                self._append_row(rule)
                existing.add(rule.pattern)
                added += 1
        if added > 0:
            self._table.selectRow(self._table.rowCount() - 1)
            self._on_selection_changed()
        return added


class RuleManagerDialog(QDialog):

    def __init__(
        self,
        rule_set: RuleSet,
        sample_lines: list[str] | None = None,
        suggested_noise_rule: ScanRule | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("规则管理")
        self.setMinimumSize(700, 460)
        self._rule_set = rule_set

        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        # Tabs
        self._tabs = QTabWidget()
        self._chapter_tab = _RuleTab(rule_set.chapter_rules, mode="match", sample_lines=sample_lines)
        self._noise_tab = _RuleTab(rule_set.noise_rules, mode="search", sample_lines=sample_lines)
        self._replace_tab = _ReplaceRuleTab(rule_set.replace_rules, sample_lines=sample_lines)
        self._tabs.addTab(self._chapter_tab, "章节标题规则")
        self._tabs.addTab(self._noise_tab, "冗余内容规则")
        self._tabs.addTab(self._replace_tab, "替换规则")
        layout.addWidget(self._tabs, 1)

        # Bottom row with Import, Export and standard dialog buttons
        bottom_row = QHBoxLayout()
        self._import_button = QPushButton("导入规则...")
        self._import_button.setToolTip("从 JSON 文件导入规则")
        self._import_button.clicked.connect(self._on_import)
        bottom_row.addWidget(self._import_button)

        self._export_button = QPushButton("导出规则...")
        self._export_button.setToolTip("将当前所有规则导出为 JSON 文件备份")
        self._export_button.clicked.connect(self._on_export)
        bottom_row.addWidget(self._export_button)

        bottom_row.addStretch(1)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("保存")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        bottom_row.addWidget(buttons)

        layout.addLayout(bottom_row)

        if suggested_noise_rule is not None:
            QTimer.singleShot(0, lambda: self._open_suggested_noise_rule(suggested_noise_rule))

    @property
    def rule_set(self) -> RuleSet:
        return self._rule_set

    def _on_export(self) -> None:
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "导出规则",
            "novel_layout_rules.json",
            "JSON 文件 (*.json)",
        )
        if not file_path:
            return
        rules = RuleSet(
            chapter_rules=self._chapter_tab.get_rules(),
            noise_rules=self._noise_tab.get_rules(),
            replace_rules=self._replace_tab.get_rules(),
        )
        try:
            RuleStore().export_to_file(file_path, rules)
            QMessageBox.information(self, "导出成功", f"规则已成功导出至：\n{file_path}")
        except Exception as exc:
            QMessageBox.critical(self, "导出失败", f"写入文件时出错：\n{exc}")

    def _on_import(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "导入规则",
            "",
            "JSON 文件 (*.json)",
        )
        if not file_path:
            return
        try:
            imported = RuleStore().import_from_file(file_path)
        except Exception as exc:
            QMessageBox.critical(self, "导入失败", f"读取或解析规则文件失败：\n{exc}")
            return
        total_count = len(imported.chapter_rules) + len(imported.noise_rules) + len(imported.replace_rules)
        if total_count == 0:
            QMessageBox.warning(self, "导入提示", "文件中未找到有效的规则数据。")
            return

        reply = QMessageBox.question(
            self,
            "导入方式选择",
            f"找到 {total_count} 条规则。\n\n"
            "点击【Yes / 是】覆盖当前全部规则；\n"
            "点击【No / 否】增量追加（自动跳过重复规则）。",
            QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
            QMessageBox.No,
        )
        if reply == QMessageBox.Cancel:
            return

        if reply == QMessageBox.Yes:
            self._chapter_tab.set_rules(imported.chapter_rules)
            self._noise_tab.set_rules(imported.noise_rules)
            self._replace_tab.set_rules(imported.replace_rules)
            QMessageBox.information(self, "导入完成", f"已成功覆盖导入 {total_count} 条规则。\n点击“保存”以生效应用。")
        else:
            added_ch = self._chapter_tab.append_rules_dedup(imported.chapter_rules)
            added_no = self._noise_tab.append_rules_dedup(imported.noise_rules)
            added_re = self._replace_tab.append_rules_dedup(imported.replace_rules)
            total_added = added_ch + added_no + added_re
            QMessageBox.information(
                self,
                "导入完成",
                f"增量导入完成，共新增 {total_added} 条规则（跳过已存在的规则）。\n点击“保存”以生效应用。",
            )

    def _on_save(self) -> None:
        self._rule_set = RuleSet(
            chapter_rules=self._chapter_tab.get_rules(),
            noise_rules=self._noise_tab.get_rules(),
            replace_rules=self._replace_tab.get_rules(),
        )
        self.accept()

    def _open_suggested_noise_rule(self, rule: ScanRule) -> None:
        self._tabs.setCurrentWidget(self._noise_tab)
        self._noise_tab.add_suggested_rule(rule)
