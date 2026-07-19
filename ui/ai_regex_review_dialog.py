from __future__ import annotations

from dataclasses import dataclass
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from core.ai_regex_service import GeneratedRegexRule
from core.safe_regex import RegexSafetyError, compile_pattern, validate_pattern
from models.document_state import DocumentState
from models.rule_set import ReplaceRule, ScanRule


@dataclass(slots=True)
class _RuleEvaluation:
    valid: bool
    blocked: bool
    risky: bool
    message: str
    matched_lines: list[int]
    covered_samples: set[int]


class AiRegexReviewDialog(QDialog):
    def __init__(
        self,
        *,
        rules: list[GeneratedRegexRule],
        rule_type: str,
        document: DocumentState,
        selected_line_numbers: list[int],
        chapter_line_numbers: set[int],
        noise_line_numbers: set[int],
        replacement_samples: list[tuple[str, str]] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("AI生成规则")
        self.setMinimumSize(900, 620)

        self._rule_type = rule_type
        self._document = document
        self._selected_line_numbers = sorted(
            {n for n in selected_line_numbers if 1 <= n <= len(document.lines)}
        )
        self._chapter_line_numbers = set(chapter_line_numbers)
        self._noise_line_numbers = set(noise_line_numbers)
        self._replacement_samples = replacement_samples or []
        self._evaluations: list[_RuleEvaluation] = []
        self._accepted_rules: list[ScanRule] = []
        self._updating = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        summary = QLabel(
            f"AI 根据 {len(self._selected_line_numbers)} 条样例生成了 {len(rules)} 条{self._rule_type_label()}。"
            "保存前请检查全文命中预览。"
        )
        summary.setWordWrap(True)
        layout.addWidget(summary)

        self.rule_table = QTableWidget(self)
        self.rule_table.setColumnCount(6)
        self.rule_table.setHorizontalHeaderLabels(["保存", "规则名", "正则", "替换为", "说明", "状态"])
        self.rule_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.rule_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.rule_table.verticalHeader().setVisible(False)
        self.rule_table.horizontalHeader().setStretchLastSection(False)
        self.rule_table.setColumnWidth(0, 54)
        self.rule_table.setColumnWidth(1, 150)
        self.rule_table.setColumnWidth(2, 330)
        self.rule_table.setColumnWidth(3, 160)
        self.rule_table.setColumnWidth(4, 220)
        self.rule_table.setColumnWidth(5, 170)
        self.rule_table.setColumnHidden(3, self._rule_type != "replace")
        layout.addWidget(self.rule_table, 1)

        self.preview = QPlainTextEdit(self)
        self.preview.setReadOnly(True)
        self.preview.setMinimumHeight(220)
        layout.addWidget(self.preview, 1)

        button_row = QHBoxLayout()
        self.retest_button = QPushButton("重新测试", self)
        self.retest_button.clicked.connect(self.retest)
        button_row.addWidget(self.retest_button)
        button_row.addStretch(1)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel, self)
        buttons.button(QDialogButtonBox.Save).setText("保存规则")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        button_row.addWidget(buttons)
        layout.addLayout(button_row)

        self._populate(rules)
        self.rule_table.cellChanged.connect(lambda *_args: self.retest())
        self.retest()

    @property
    def accepted_rules(self) -> list:
        return list(self._accepted_rules)

    def _populate(self, rules: list[GeneratedRegexRule]) -> None:
        self._updating = True
        self.rule_table.setRowCount(len(rules))
        for row, rule in enumerate(rules):
            check_item = QTableWidgetItem("")
            check_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
            check_item.setCheckState(Qt.Checked)
            self.rule_table.setItem(row, 0, check_item)

            self.rule_table.setItem(row, 1, QTableWidgetItem(rule.name))
            self.rule_table.setItem(row, 2, QTableWidgetItem(rule.pattern))
            self.rule_table.setItem(row, 3, QTableWidgetItem(rule.replacement))
            self.rule_table.setItem(row, 4, QTableWidgetItem(rule.description))

            status_item = QTableWidgetItem("")
            status_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.rule_table.setItem(row, 5, status_item)
        self._updating = False

    def retest(self) -> None:
        if self._updating:
            return

        self._evaluations = []
        selected_coverage: set[int] = set()
        union_matches: set[int] = set()

        self._updating = True
        for row in range(self.rule_table.rowCount()):
            pattern = self._text(row, 2)
            if self._rule_type == "replace":
                evaluation = self._evaluate_replace_pattern(pattern, self._replacement_text(row))
            else:
                evaluation = self._evaluate_pattern(pattern)
            self._evaluations.append(evaluation)
            selected_coverage.update(evaluation.covered_samples)
            union_matches.update(evaluation.matched_lines)
            self.rule_table.item(row, 5).setText(evaluation.message)
        self._updating = False

        if self._rule_type == "replace":
            self.preview.setPlainText(self._build_replace_preview_text(selected_coverage, sorted(union_matches)))
        else:
            self.preview.setPlainText(self._build_preview_text(selected_coverage, sorted(union_matches)))

    def _evaluate_pattern(self, pattern: str) -> _RuleEvaluation:
        pattern = pattern.strip()
        if not pattern:
            return _RuleEvaluation(False, True, False, "空正则", [], set())

        safety_message = self._safety_block_reason(pattern)
        if safety_message:
            return _RuleEvaluation(False, True, False, safety_message, [], set())

        try:
            compiled = compile_pattern(pattern, re.IGNORECASE)
        except RegexSafetyError as exc:
            return _RuleEvaluation(False, True, False, str(exc), [], set())

        covered = {
            line_number
            for line_number in self._selected_line_numbers
            if compiled.search(self._document.lines[line_number - 1].strip())
        }

        matched_lines: list[int] = []
        for line_number, line in enumerate(self._document.lines, start=1):
            stripped = line.strip()
            if stripped and compiled.search(stripped):
                matched_lines.append(line_number)

        risks: list[str] = []
        if not covered:
            risks.append("未覆盖样例")
        if self._rule_type == "noise" and any(line_number in self._chapter_line_numbers for line_number in matched_lines):
            risks.append("命中章节")
        if self._rule_type == "chapter" and any(line_number in self._noise_line_numbers for line_number in matched_lines):
            risks.append("命中冗余")
        if any(len(self._document.lines[line_number - 1].strip()) >= 120 for line_number in matched_lines):
            risks.append("命中长正文")
        broad_limit = max(30, int(len(self._document.lines) * 0.05))
        if len(matched_lines) > broad_limit:
            risks.append("命中过多")

        if risks:
            return _RuleEvaluation(
                True,
                False,
                True,
                f"风险：{'、'.join(risks)} | 命中 {len(matched_lines)}",
                matched_lines,
                covered,
            )
        return _RuleEvaluation(True, False, False, f"有效 | 命中 {len(matched_lines)}", matched_lines, covered)

    def _evaluate_replace_pattern(self, pattern: str, replacement: str) -> _RuleEvaluation:
        pattern = pattern.strip()
        if not pattern:
            return _RuleEvaluation(False, True, False, "空正则", [], set())

        safety_message = self._safety_block_reason(pattern)
        if safety_message:
            return _RuleEvaluation(False, True, False, safety_message, [], set())

        try:
            compiled = compile_pattern(pattern, re.IGNORECASE)
        except RegexSafetyError as exc:
            return _RuleEvaluation(False, True, False, str(exc), [], set())
        if compiled.search("") is not None:
            return _RuleEvaluation(False, True, False, "可匹配空文本，已拦截", [], set())

        covered: set[int] = set()
        for index, (before, expected_after) in enumerate(self._replacement_samples, start=1):
            try:
                actual_after = compiled.sub(replacement, before)
            except re.error as exc:
                return _RuleEvaluation(False, True, False, f"替换失败：{exc}", [], set())
            if actual_after == expected_after:
                covered.add(index)

        matched_lines: list[int] = []
        empty_line_risk = False
        try:
            for line_number, line in enumerate(self._document.lines, start=1):
                changed = compiled.sub(replacement, line)
                if changed != line:
                    matched_lines.append(line_number)
                    if line.strip() and not changed.strip():
                        empty_line_risk = True
        except re.error as exc:
            return _RuleEvaluation(False, True, False, f"替换失败：{exc}", [], set())

        risks: list[str] = []
        if len(covered) < len(self._replacement_samples):
            risks.append("样例未完全转换")
        if any(line_number in self._chapter_line_numbers for line_number in matched_lines):
            risks.append("改动章节")
        if any(line_number in self._noise_line_numbers for line_number in matched_lines):
            risks.append("改动冗余")
        if any(len(self._document.lines[line_number - 1].strip()) >= 120 for line_number in matched_lines):
            risks.append("改动长正文")
        if empty_line_risk:
            risks.append("产生空行")
        broad_limit = max(30, int(len(self._document.lines) * 0.05))
        if len(matched_lines) > broad_limit:
            risks.append("改动过多")

        if risks:
            return _RuleEvaluation(
                True,
                False,
                True,
                f"风险：{'、'.join(risks)} | 改动 {len(matched_lines)}",
                matched_lines,
                covered,
            )
        return _RuleEvaluation(True, False, False, f"有效 | 改动 {len(matched_lines)}", matched_lines, covered)

    @staticmethod
    def _safety_block_reason(pattern: str) -> str:
        compact = pattern.strip()
        if compact in {".*", ".+", "^.*$", "^.+$", ".*$", "^.*", ".{0,}", "^.{0,}$"}:
            return "过宽，已拦截"
        return validate_pattern(compact) or ""

    def _build_preview_text(self, covered_samples: set[int], union_matches: list[int]) -> str:
        lines: list[str] = []
        lines.append("样例覆盖")
        for line_number in self._selected_line_numbers:
            mark = "OK" if line_number in covered_samples else "未覆盖"
            text = self._document.lines[line_number - 1].strip()
            lines.append(f"{mark}  第 {line_number} 行：{text}")

        lines.append("")
        lines.append(f"全文命中{self._rule_type_label()}：{len(union_matches)} 行")
        for line_number in union_matches[:30]:
            text = self._document.lines[line_number - 1].strip()
            lines.append(f"第 {line_number} 行：{text}")
        if len(union_matches) > 30:
            lines.append(f"... 还有 {len(union_matches) - 30} 行未显示")

        lines.append("")
        lines.append("规则明细")
        for index, evaluation in enumerate(self._evaluations, start=1):
            lines.append(f"{index}. {evaluation.message}")
        return "\n".join(lines)

    def _build_replace_preview_text(self, covered_samples: set[int], union_matches: list[int]) -> str:
        lines: list[str] = []
        lines.append("样例转换")
        for index, (before, expected_after) in enumerate(self._replacement_samples, start=1):
            mark = "OK" if index in covered_samples else "未完成"
            lines.append(f"{mark}  样例 {index}")
            lines.append(f"  原文本：{before}")
            lines.append(f"  期望：{expected_after}")

        lines.append("")
        lines.append(f"全文替换预览：{len(union_matches)} 行会变化")
        preview_count = 0
        for line_number in union_matches:
            original = self._document.lines[line_number - 1]
            changed = self._apply_replace_preview(original)
            if changed == original:
                continue
            lines.append(f"第 {line_number} 行")
            lines.append(f"  替换前：{original.strip()}")
            lines.append(f"  替换后：{changed.strip()}")
            preview_count += 1
            if preview_count >= 20:
                break
        if len(union_matches) > preview_count:
            lines.append(f"... 还有 {len(union_matches) - preview_count} 行未显示")

        lines.append("")
        lines.append("规则明细")
        for index, evaluation in enumerate(self._evaluations, start=1):
            lines.append(f"{index}. {evaluation.message}")
        return "\n".join(lines)

    def _apply_replace_preview(self, text: str) -> str:
        changed = text
        for row in range(self.rule_table.rowCount()):
            pattern = self._text(row, 2)
            if not pattern or self._safety_block_reason(pattern):
                continue
            try:
                changed = compile_pattern(pattern, re.IGNORECASE).sub(
                    self._replacement_text(row), changed
                )
            except (RegexSafetyError, re.error):
                continue
        return changed

    def _on_save(self) -> None:
        self.retest()

        selected_rows = [
            row
            for row in range(self.rule_table.rowCount())
            if self.rule_table.item(row, 0).checkState() == Qt.Checked
        ]
        if not selected_rows:
            QMessageBox.information(self, "未选择规则", "请至少勾选一条要保存的正则。")
            return

        blocked = [row for row in selected_rows if self._evaluations[row].blocked]
        if blocked:
            QMessageBox.warning(self, "规则不可保存", "勾选的规则里有编译失败或高风险正则，请先修改。")
            return

        risky = [row for row in selected_rows if self._evaluations[row].risky]
        if risky:
            confirm = QMessageBox.question(
                self,
                "存在风险提示",
                "勾选的规则存在风险提示，仍要保存吗？",
            )
            if confirm != QMessageBox.Yes:
                return

        if self._rule_type == "replace":
            self._accepted_rules = [
                ReplaceRule(
                    pattern=self._text(row, 2),
                    replacement=self._replacement_text(row),
                    enabled=True,
                    built_in=False,
                    description=self._description_for_row(row),
                )
                for row in selected_rows
            ]
        else:
            self._accepted_rules = [
                ScanRule(
                    kind="regex",
                    pattern=self._text(row, 2),
                    enabled=True,
                    built_in=False,
                    description=self._description_for_row(row),
                )
                for row in selected_rows
            ]
        self.accept()

    def _description_for_row(self, row: int) -> str:
        return self._text(row, 4)

    def _rule_type_label(self) -> str:
        if self._rule_type == "chapter":
            return "章节标题规则"
        if self._rule_type == "replace":
            return "替换规则"
        return "冗余内容规则"

    def _text(self, row: int, column: int) -> str:
        item = self.rule_table.item(row, column)
        return item.text().strip() if item is not None else ""

    def _replacement_text(self, row: int) -> str:
        item = self.rule_table.item(row, 3)
        return item.text() if item is not None else ""
