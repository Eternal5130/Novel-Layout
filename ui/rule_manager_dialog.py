from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QComboBox,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
    QMessageBox,
)

from models.rule_set import ReplaceRule, RuleSet, ScanRule
from ui import tokens


_COL_ENABLED = 0
_COL_KIND = 1
_COL_PATTERN = 2
_COL_DESC = 3
_HEADERS = ["启用", "类型", "规则内容", "说明"]

_TABLE_STYLE = f"""
    QTableWidget {{
        background: {tokens.BG_WHITE};
        alternate-background-color: {tokens.BG_ALT_ROW};
        color: {tokens.TEXT_PRIMARY};
        border: 1px solid {tokens.BORDER_LIGHT};
        border-radius: 8px;
        gridline-color: transparent;
        selection-background-color: {tokens.BG_SELECTED};
        selection-color: {tokens.TEXT_PRIMARY};
        outline: none;
    }}
    QTableWidget::item {{
        padding: 5px 10px;
        border: none;
        border-bottom: 1px solid {tokens.BORDER_MID};
    }}
    QTableWidget::item:hover {{
        background: {tokens.BG_HOVER};
        color: {tokens.TEXT_PRIMARY};
    }}
    QTableWidget::item:selected {{
        background: {tokens.BG_SELECTED};
        color: {tokens.TEXT_PRIMARY};
    }}
    QTableWidget::item:selected:hover {{
        background: {tokens.BG_SELECTED_HOVER};
        color: {tokens.TEXT_PRIMARY};
    }}
    QHeaderView::section {{
        background: {tokens.BG_ALT_ROW};
        color: {tokens.TEXT_SECONDARY};
        border: none;
        border-bottom: 1px solid {tokens.BORDER_LIGHT};
        padding: 5px 10px;
        font-weight: bold;
    }}
"""


class _EditRuleDialog(QDialog):
    """Dialog to add or edit a rule."""

    def __init__(self, rule: ScanRule | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("编辑规则" if rule else "新增规则")
        self.setMinimumWidth(420)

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

        layout.addLayout(form)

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

    def _on_accept(self) -> None:
        if not self._pattern_edit.text().strip():
            QMessageBox.warning(self, "提示", "规则内容不能为空。")
            return
        self.accept()

    def get_rule(self, original: ScanRule | None = None) -> ScanRule:
        return ScanRule(
            kind=self._kind_combo.currentData(),
            pattern=self._pattern_edit.text().strip(),
            enabled=original.enabled if original else True,
            built_in=False,
            description=self._desc_edit.text().strip(),
        )


class _RuleTab(QWidget):
    """A tab containing one QTableWidget for a list of rules plus action buttons."""

    def __init__(self, rules: list[ScanRule], parent: QWidget | None = None) -> None:
        super().__init__(parent)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)

        # Table
        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(_HEADERS)
        self._table.horizontalHeader().setSectionResizeMode(_COL_ENABLED, QHeaderView.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(_COL_KIND, QHeaderView.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(_COL_PATTERN, QHeaderView.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(_COL_DESC, QHeaderView.ResizeToContents)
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
            rules.append(ScanRule(kind=kind_raw, pattern=pattern, enabled=enabled, built_in=False, description=desc))
        return rules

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

    def _current_row(self) -> int:
        rows = self._table.selectionModel().selectedRows()
        return rows[0].row() if rows else -1

    def _rule_at(self, row: int) -> ScanRule:
        enabled_item = self._table.item(row, _COL_ENABLED)
        enabled = enabled_item.checkState() == Qt.Checked if enabled_item else True
        kind_raw = self._table.item(row, _COL_KIND).data(Qt.UserRole) if self._table.item(row, _COL_KIND) else "regex"
        pattern = self._table.item(row, _COL_PATTERN).text() if self._table.item(row, _COL_PATTERN) else ""
        desc = self._table.item(row, _COL_DESC).text() if self._table.item(row, _COL_DESC) else ""
        return ScanRule(kind=kind_raw, pattern=pattern, enabled=enabled, built_in=False, description=desc)

    def _on_selection_changed(self) -> None:
        row = self._current_row()
        has_sel = row >= 0
        self._btn_edit.setEnabled(has_sel)
        self._btn_delete.setEnabled(has_sel)
        self._btn_up.setEnabled(has_sel and row > 0)
        self._btn_down.setEnabled(has_sel and row < self._table.rowCount() - 1)

    def _add_rule(self) -> None:
        dlg = _EditRuleDialog(parent=self)
        if dlg.exec() == QDialog.Accepted:
            self._append_row(dlg.get_rule())
            self._table.selectRow(self._table.rowCount() - 1)
            self._on_selection_changed()

    def _edit_rule(self) -> None:
        row = self._current_row()
        if row < 0:
            return
        original = self._rule_at(row)
        dlg = _EditRuleDialog(rule=original, parent=self)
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
    def __init__(self, rule: ReplaceRule | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("编辑替换规则" if rule else "新增替换规则")
        self.setMinimumWidth(480)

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

    def _on_accept(self) -> None:
        if not self._pattern_edit.text().strip():
            QMessageBox.warning(self, "提示", "匹配正则不能为空。")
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
    def __init__(self, rules: list[ReplaceRule], parent: QWidget | None = None) -> None:
        super().__init__(parent)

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
        dlg = _EditReplaceRuleDialog(parent=self)
        if dlg.exec() == QDialog.Accepted:
            self._append_row(dlg.get_rule())
            self._table.selectRow(self._table.rowCount() - 1)
            self._on_selection_changed()

    def _edit_rule(self) -> None:
        row = self._current_row()
        if row < 0:
            return
        original = self._rule_at(row)
        dlg = _EditReplaceRuleDialog(rule=original, parent=self)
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


class RuleManagerDialog(QDialog):

    def __init__(self, rule_set: RuleSet, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("规则管理")
        self.setMinimumSize(700, 460)
        self._rule_set = rule_set

        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        # Tabs
        self._tabs = QTabWidget()
        self._chapter_tab = _RuleTab(rule_set.chapter_rules)
        self._noise_tab = _RuleTab(rule_set.noise_rules)
        self._replace_tab = _ReplaceRuleTab(rule_set.replace_rules)
        self._tabs.addTab(self._chapter_tab, "章节标题规则")
        self._tabs.addTab(self._noise_tab, "冗余内容规则")
        self._tabs.addTab(self._replace_tab, "替换规则")
        layout.addWidget(self._tabs, 1)

        # Buttons
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("保存")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @property
    def rule_set(self) -> RuleSet:
        return self._rule_set

    def _on_save(self) -> None:
        self._rule_set = RuleSet(
            chapter_rules=self._chapter_tab.get_rules(),
            noise_rules=self._noise_tab.get_rules(),
            replace_rules=self._replace_tab.get_rules(),
        )
        self.accept()
