from __future__ import annotations

from dataclasses import dataclass
from typing import Callable
import re

from core.cancellation import OperationCancelled
from core.safe_regex import RegexSafetyError, compile_keyword, compile_pattern
from core.text_normalizer import _SCAN_INVISIBLE_CHARS, _SCAN_SPACE_CHARS
from models.review_item import DetectionItem, DetectionKind
from models.document_state import DocumentState
from models.rule_set import ScanRule


@dataclass(slots=True)
class _CompiledScanRule:
    pattern: re.Pattern
    index: int
    rule: ScanRule


# 章节标题行的长度上限，超过即跳过，避免把正文长句误判为标题。
# 规则正则本身已以 ^ 锚定，长度只是廉价预筛；取 100 以容纳带长副标题的
# 网文标题（如「第123章 这是一个很长的副标题……」），同时仍能挡住整段正文。
MAX_CHAPTER_TITLE_LENGTH = 100
_STRIP_SCAN_TABLE = {
    **{ord(ch): None for ch in _SCAN_INVISIBLE_CHARS},
    **{ord(ch): " " for ch in _SCAN_SPACE_CHARS},
}


class ChapterScanService:
    def __init__(self, rules: list[ScanRule]) -> None:
        self._patterns = tuple(self._compile(rules))

    @staticmethod
    def _compile(rules: list[ScanRule]) -> list[_CompiledScanRule]:
        patterns: list[_CompiledScanRule] = []
        for index, rule in enumerate(rules):
            if not rule.enabled or not rule.pattern:
                continue
            if rule.kind == "keyword":
                try:
                    patterns.append(
                        _CompiledScanRule(
                            pattern=compile_keyword(rule.pattern, re.IGNORECASE),
                            index=index,
                            rule=rule,
                        )
                    )
                except RegexSafetyError:
                    pass
            else:
                try:
                    patterns.append(
                        _CompiledScanRule(
                            pattern=compile_pattern(rule.pattern, re.IGNORECASE),
                            index=index,
                            rule=rule,
                        )
                    )
                except RegexSafetyError:
                    pass
        return patterns

    def detect(
        self,
        document: DocumentState,
        hints: list[DetectionItem] | None = None,
        progress_cb: Callable[[int, int], None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> list[DetectionItem]:
        hints_by_line = {
            item.line_number: item
            for item in (hints or [])
            if 1 <= item.line_number <= len(document.lines)
        }
        results: list[DetectionItem] = []
        total = len(document.lines)
        for line_number, line in enumerate(document.lines, start=1):
            if line_number % 1000 == 0:
                if should_cancel is not None and should_cancel():
                    raise OperationCancelled
                if progress_cb is not None:
                    progress_cb(line_number, total)
            item = hints_by_line.get(line_number) or self.detect_line(line_number, line)
            if item is not None:
                results.append(item)
        return results

    def detect_line(self, line_number: int, text: str) -> DetectionItem | None:
        """Scan a single line; mirrors detect() so incremental edits match a full scan."""
        stripped = text.strip()
        if not stripped:
            return None
        clean: str | None = None
        if len(stripped) > MAX_CHAPTER_TITLE_LENGTH:
            clean = self._strip_scan_invisibles(stripped)
            if not clean or len(clean) > MAX_CHAPTER_TITLE_LENGTH:
                return None
            target_first = clean
        else:
            target_first = stripped
        for compiled in self._patterns:
            match = compiled.pattern.match(target_first)
            if not match and target_first is stripped:
                if clean is None:
                    clean = self._strip_scan_invisibles(stripped)
                if clean and clean != stripped:
                    match = compiled.pattern.match(clean)
            if not match:
                continue
            return DetectionItem(
                kind=DetectionKind.CHAPTER,
                line_number=line_number,
                text=stripped,
                reason=self._match_reason(compiled),
                rule_index=compiled.index,
                rule_kind=compiled.rule.kind,
                rule_pattern=compiled.rule.pattern,
                rule_description=compiled.rule.description,
                matched_text=match.group(0),
            )
        return None

    @staticmethod
    def _strip_scan_invisibles(text: str) -> str:
        return text.translate(_STRIP_SCAN_TABLE).strip()

    @staticmethod
    def _match_reason(compiled: _CompiledScanRule) -> str:
        description = compiled.rule.description.strip()
        if description:
            return f"匹配章节标题规则：{description}"
        return f"匹配章节标题规则 #{compiled.index + 1}"
