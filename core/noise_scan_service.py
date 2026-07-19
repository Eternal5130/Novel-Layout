from __future__ import annotations

from dataclasses import dataclass
from typing import Callable
import re

from core.cancellation import OperationCancelled
from models.review_item import DetectionItem, DetectionKind
from models.document_state import DocumentState
from models.rule_set import ScanRule


_BUILTIN_PATTERNS = (
    re.compile(r"https?://", re.IGNORECASE),
    re.compile(r"\bwww\.", re.IGNORECASE),
)


@dataclass(slots=True)
class _CompiledScanRule:
    pattern: re.Pattern
    index: int
    rule: ScanRule


class NoiseScanService:
    def __init__(self, rules: list[ScanRule] | None = None) -> None:
        if rules is None:
            self._patterns = tuple(
                _CompiledScanRule(
                    pattern=pattern,
                    index=index,
                    rule=ScanRule(
                        kind="regex",
                        pattern=pattern.pattern,
                        description="内置冗余规则",
                    ),
                )
                for index, pattern in enumerate(_BUILTIN_PATTERNS)
            )
        else:
            self._patterns = tuple(self._compile(rules))

    @staticmethod
    def _compile(rules: list[ScanRule]) -> list[_CompiledScanRule]:
        patterns: list[_CompiledScanRule] = []
        for index, rule in enumerate(rules):
            if not rule.enabled or not rule.pattern:
                continue
            if rule.kind == "keyword":
                patterns.append(
                    _CompiledScanRule(
                        pattern=re.compile(re.escape(rule.pattern), re.IGNORECASE),
                        index=index,
                        rule=rule,
                    )
                )
            else:
                try:
                    patterns.append(
                        _CompiledScanRule(
                            pattern=re.compile(rule.pattern, re.IGNORECASE),
                            index=index,
                            rule=rule,
                        )
                    )
                except re.error:
                    pass
        return patterns

    def detect(
        self,
        document: DocumentState,
        progress_cb: Callable[[int, int], None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> list[DetectionItem]:
        results: list[DetectionItem] = []
        total = len(document.lines)
        for line_number, line in enumerate(document.lines, start=1):
            if line_number % 1000 == 0:
                if should_cancel is not None and should_cancel():
                    raise OperationCancelled
                if progress_cb is not None:
                    progress_cb(line_number, total)
            item = self.detect_line(line_number, line)
            if item is not None:
                results.append(item)
        return results

    def detect_line(self, line_number: int, text: str) -> DetectionItem | None:
        """Scan a single line; mirrors detect() so incremental edits match a full scan."""
        stripped = text.strip()
        if not stripped:
            return None
        for compiled in self._patterns:
            match = compiled.pattern.search(stripped)
            if not match:
                continue
            return DetectionItem(
                kind=DetectionKind.NOISE,
                line_number=line_number,
                text=stripped,
                reason=self._match_reason(compiled),
                rule_index=compiled.index,
                rule_kind=compiled.rule.kind,
                rule_pattern=compiled.rule.pattern,
                rule_description=compiled.rule.description,
                matched_text=match.group(0),
                confidence=compiled.rule.confidence,
                action=compiled.rule.action,
            )
        return None

    @staticmethod
    def _match_reason(compiled: _CompiledScanRule) -> str:
        description = compiled.rule.description.strip()
        if description:
            return f"匹配冗余内容规则：{description}"
        return f"匹配冗余内容规则 #{compiled.index + 1}"
