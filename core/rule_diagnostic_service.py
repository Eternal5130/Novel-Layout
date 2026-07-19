from __future__ import annotations

from collections import defaultdict
import re

from core.safe_regex import RegexSafetyError, compile_pattern
from models.diagnostic_item import DiagnosticCategory, DiagnosticItem, DiagnosticSeverity
from models.document_state import DocumentState
from models.review_item import DetectionItem, DetectionKind
from models.rule_set import ReplaceRule, RuleSet, ScanRule


class RuleDiagnosticService:
    LONG_LINE_LIMIT = 120

    def diagnose(
        self,
        *,
        document: DocumentState,
        detections: list[DetectionItem],
        rule_set: RuleSet,
    ) -> list[DiagnosticItem]:
        items: list[DiagnosticItem] = []
        items.extend(self._invalid_scan_rules("章节规则", rule_set.chapter_rules))
        items.extend(self._invalid_scan_rules("冗余规则", rule_set.noise_rules))
        items.extend(self._invalid_replace_rules(rule_set.replace_rules))
        items.extend(self._duplicate_scan_rules("章节规则", rule_set.chapter_rules))
        items.extend(self._duplicate_scan_rules("冗余规则", rule_set.noise_rules))
        items.extend(self._scan_rule_hit_health(document, detections, rule_set))
        items.extend(self._replace_rule_health(document, detections, rule_set.replace_rules))
        return items

    def _invalid_scan_rules(self, label: str, rules: list[ScanRule]) -> list[DiagnosticItem]:
        items: list[DiagnosticItem] = []
        for index, rule in enumerate(rules):
            if not rule.enabled or rule.kind != "regex" or not rule.pattern:
                continue
            try:
                compile_pattern(rule.pattern, re.IGNORECASE)
            except RegexSafetyError as exc:
                items.append(
                    DiagnosticItem(
                        category=DiagnosticCategory.RULE,
                        severity=DiagnosticSeverity.ERROR,
                        title=f"{label} #{index + 1} 无法编译",
                        message=f"正则编译失败：{exc}",
                        suggestion="编辑或禁用这条规则。",
                        detail=rule.pattern,
                    )
                )
        return items

    def _invalid_replace_rules(self, rules: list[ReplaceRule]) -> list[DiagnosticItem]:
        items: list[DiagnosticItem] = []
        for index, rule in enumerate(rules):
            if not rule.enabled or not rule.pattern:
                continue
            try:
                compile_pattern(rule.pattern, re.IGNORECASE)
            except RegexSafetyError as exc:
                items.append(
                    DiagnosticItem(
                        category=DiagnosticCategory.RULE,
                        severity=DiagnosticSeverity.ERROR,
                        title=f"替换规则 #{index + 1} 无法编译",
                        message=f"正则编译失败：{exc}",
                        suggestion="编辑或禁用这条替换规则。",
                        detail=f"{rule.pattern} -> {rule.replacement}",
                    )
                )
        return items

    def _duplicate_scan_rules(self, label: str, rules: list[ScanRule]) -> list[DiagnosticItem]:
        seen: dict[tuple[str, str], int] = {}
        items: list[DiagnosticItem] = []
        for index, rule in enumerate(rules):
            if not rule.enabled or not rule.pattern:
                continue
            key = (rule.kind, rule.pattern)
            previous = seen.get(key)
            if previous is not None:
                items.append(
                    DiagnosticItem(
                        category=DiagnosticCategory.RULE,
                        severity=DiagnosticSeverity.WARNING,
                        title=f"{label}重复",
                        message=f"规则 #{previous + 1} 与 #{index + 1} 内容完全相同。",
                        suggestion="保留其中一条即可，避免命中解释和维护成本变复杂。",
                        detail=rule.pattern,
                    )
                )
            else:
                seen[key] = index
        return items

    def _scan_rule_hit_health(
        self,
        document: DocumentState,
        detections: list[DetectionItem],
        rule_set: RuleSet,
    ) -> list[DiagnosticItem]:
        items: list[DiagnosticItem] = []
        hits: dict[tuple[DetectionKind, int], list[DetectionItem]] = defaultdict(list)
        for item in detections:
            if item.rule_index is not None:
                hits[(item.kind, item.rule_index)].append(item)

        total_lines = max(1, len(document.lines))
        broad_limit = max(30, int(total_lines * 0.05))
        items.extend(
            self._scan_rule_group_health(
                label="章节规则",
                kind=DetectionKind.CHAPTER,
                rules=rule_set.chapter_rules,
                hits=hits,
                broad_limit=broad_limit,
                check_long_body=False,
            )
        )
        items.extend(
            self._scan_rule_group_health(
                label="冗余规则",
                kind=DetectionKind.NOISE,
                rules=rule_set.noise_rules,
                hits=hits,
                broad_limit=broad_limit,
                check_long_body=True,
            )
        )
        return items

    def _scan_rule_group_health(
        self,
        *,
        label: str,
        kind: DetectionKind,
        rules: list[ScanRule],
        hits: dict[tuple[DetectionKind, int], list[DetectionItem]],
        broad_limit: int,
        check_long_body: bool,
    ) -> list[DiagnosticItem]:
        items: list[DiagnosticItem] = []
        zero_hit_rules: list[tuple[int, ScanRule]] = []
        for index, rule in enumerate(rules):
            if not rule.enabled or not rule.pattern:
                continue
            rule_hits = hits.get((kind, index), [])
            rule_name = rule.description.strip() or rule.pattern
            if not rule_hits:
                zero_hit_rules.append((index, rule))
                continue

            if len(rule_hits) > broad_limit:
                items.append(
                    DiagnosticItem(
                        category=DiagnosticCategory.RULE,
                        severity=DiagnosticSeverity.WARNING,
                        title=f"{label}命中过多：{rule_name}",
                        message=f"规则 #{index + 1} 命中 {len(rule_hits)} 行，超过当前文档的宽泛阈值 {broad_limit}。",
                        suggestion="检查规则是否过宽，尤其是未锚定行首行尾的正则。",
                        line_number=rule_hits[0].line_number,
                        related_lines=[item.line_number for item in rule_hits[:20]],
                        detail=rule.pattern,
                    )
                )

            if check_long_body:
                long_hits = [item for item in rule_hits if len(item.text.strip()) >= self.LONG_LINE_LIMIT]
                if long_hits:
                    items.append(
                        DiagnosticItem(
                            category=DiagnosticCategory.RULE,
                            severity=DiagnosticSeverity.WARNING,
                            title=f"冗余规则命中长正文：{rule_name}",
                            message=f"规则 #{index + 1} 命中 {len(long_hits)} 条长正文，可能存在误删风险。",
                            suggestion="检查这些行，必要时收窄规则或不要批量确认。",
                            line_number=long_hits[0].line_number,
                            related_lines=[item.line_number for item in long_hits[:20]],
                            detail=rule.pattern,
                        )
                    )
        if zero_hit_rules:
            detail = "\n".join(
                f"#{index + 1} {rule.description or rule.pattern}: {rule.pattern}"
                for index, rule in zero_hit_rules[:30]
            )
            items.append(
                DiagnosticItem(
                    category=DiagnosticCategory.RULE,
                    severity=DiagnosticSeverity.INFO,
                    title=f"{label}零命中规则",
                    message=f"本次扫描中有 {len(zero_hit_rules)} 条启用规则没有命中。",
                    suggestion="如果这些规则长期零命中，可考虑移动到备用规则或禁用。",
                    detail=detail,
                )
            )
        return items

    def _replace_rule_health(
        self,
        document: DocumentState,
        detections: list[DetectionItem],
        rules: list[ReplaceRule],
    ) -> list[DiagnosticItem]:
        items: list[DiagnosticItem] = []
        chapter_lines = {
            item.line_number for item in detections if item.kind == DetectionKind.CHAPTER
        }
        total_lines = max(1, len(document.lines))
        broad_limit = max(30, int(total_lines * 0.08))
        zero_change_rules: list[tuple[int, ReplaceRule]] = []

        for index, rule in enumerate(rules):
            if not rule.enabled or not rule.pattern:
                continue
            try:
                compiled = compile_pattern(rule.pattern, re.IGNORECASE)
            except RegexSafetyError:
                continue

            changed_lines: list[int] = []
            changed_chapters: list[int] = []
            long_changes: list[int] = []
            for line_number, line in enumerate(document.lines, start=1):
                try:
                    changed = compiled.sub(rule.replacement, line)
                except re.error:
                    continue
                if changed == line:
                    continue
                changed_lines.append(line_number)
                if line_number in chapter_lines:
                    changed_chapters.append(line_number)
                if len(line.strip()) >= self.LONG_LINE_LIMIT:
                    long_changes.append(line_number)

            if not changed_lines:
                zero_change_rules.append((index, rule))
                continue

            risks: list[str] = []
            if len(changed_lines) > broad_limit:
                risks.append(f"改动 {len(changed_lines)} 行")
            if changed_chapters:
                risks.append(f"改动 {len(changed_chapters)} 个章节标题")
            if long_changes:
                risks.append(f"改动 {len(long_changes)} 条长正文")
            if risks:
                items.append(
                    DiagnosticItem(
                        category=DiagnosticCategory.RULE,
                        severity=DiagnosticSeverity.WARNING,
                        title=f"替换规则需复核：{rule.description or rule.pattern}",
                        message="、".join(risks),
                        suggestion="导出前建议抽查命中行，确认替换没有改变正文语义。",
                        line_number=changed_lines[0],
                        related_lines=changed_lines[:20],
                        detail=f"{rule.pattern} -> {rule.replacement}",
                    )
                )
        if zero_change_rules:
            detail = "\n".join(
                f"#{index + 1} {rule.description or rule.pattern}: {rule.pattern} -> {rule.replacement}"
                for index, rule in zero_change_rules[:30]
            )
            items.append(
                DiagnosticItem(
                    category=DiagnosticCategory.RULE,
                    severity=DiagnosticSeverity.INFO,
                    title="替换规则零改动",
                    message=f"本次整理中有 {len(zero_change_rules)} 条启用替换规则不会改动任何行。",
                    suggestion="如果这些规则长期无改动，可考虑禁用。",
                    detail=detail,
                )
            )
        return items
