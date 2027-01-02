from __future__ import annotations

from dataclasses import dataclass
from typing import Callable
import re

from core.cancellation import OperationCancelled
from core.safe_regex import RegexSafetyError, compile_keyword, compile_pattern
from core.text_normalizer import normalize_for_noise_scan_with_map
from models.review_item import DetectionItem, DetectionKind, DetectionStatus
from models.document_state import DocumentState
from models.rule_set import NoiseAction, NoiseConfidence, ScanRule


_BUILTIN_PATTERNS = (
    re.compile(r"https?://", re.IGNORECASE),
    re.compile(r"\bwww\.", re.IGNORECASE),
)

AUTO_CONFIRM_MAX_LINE_LENGTH = 80
AUTO_CONFIRM_MAX_SURROUNDING_CHARS = 35
_PROSE_PUNCT = frozenset("。！？，；")


def auto_confirm_block_reason(
    item: DetectionItem,
    chapter_lines: set[int],
    remove_match_lines: set[int] | None = None,
) -> str | None:
    """Return a warning message when a high-confidence noise item should not be auto-confirmed."""
    if (
        item.kind != DetectionKind.NOISE
        or item.status != DetectionStatus.PENDING
        or item.confidence != NoiseConfidence.HIGH
    ):
        return None
    if item.action == NoiseAction.REMOVE_MATCH:
        return None
    if item.line_number in chapter_lines:
        return "⚠ 与章节标题重叠，未自动确认（请复核或改为片段删除）"
    if remove_match_lines and item.line_number in remove_match_lines:
        return "⚠ 同行存在片段删除规则，未自动确认（请复核是否仅需删除广告片段）"
    text = item.text.strip()
    if len(text) >= AUTO_CONFIRM_MAX_LINE_LENGTH:
        return "⚠ 命中长行，未自动确认（请复核是否混杂正文）"
    remainder = text.replace(item.matched_text, "", 1) if item.matched_text and item.matched_text in text else text
    if (
        len(remainder) >= AUTO_CONFIRM_MAX_SURROUNDING_CHARS
        and any(ch in _PROSE_PUNCT for ch in remainder)
    ):
        return "⚠ 疑似混杂正文，未自动确认（建议改为片段删除或人工复核）"
    return None


def apply_auto_confirm_noise(detections: list[DetectionItem]) -> tuple[int, int]:
    """Auto-confirm safe high-confidence pending noise items in-place.

    Returns ``(confirmed_count, blocked_count)``.
    """
    chapter_lines = {
        item.line_number
        for item in detections
        if item.kind == DetectionKind.CHAPTER and item.status != DetectionStatus.IGNORED
    }
    remove_match_lines = {
        item.line_number
        for item in detections
        if (
            item.kind == DetectionKind.NOISE
            and item.action == NoiseAction.REMOVE_MATCH
            and item.status != DetectionStatus.IGNORED
        )
    }
    confirmed = 0
    blocked = 0
    for item in detections:
        if (
            item.kind != DetectionKind.NOISE
            or item.status != DetectionStatus.PENDING
            or item.confidence != NoiseConfidence.HIGH
        ):
            continue
        block_reason = auto_confirm_block_reason(item, chapter_lines, remove_match_lines)
        if block_reason is None:
            item.status = DetectionStatus.CONFIRMED
            confirmed += 1
        else:
            if "⚠" not in item.reason:
                item.reason = f"{item.reason}  {block_reason}"
            blocked += 1
    return confirmed, blocked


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
            results.extend(self.detect_line_all(line_number, line))
        return results

    def detect_line(self, line_number: int, text: str) -> DetectionItem | None:
        """Return the first hit for compatibility; new code should use detect_line_all()."""
        items = self.detect_line_all(line_number, text)
        return items[0] if items else None

    def detect_line_all(self, line_number: int, text: str) -> list[DetectionItem]:
        """Return every rule hit on a line in configured rule order.

        Each rule is tested against the stripped raw text first and falls back to
        a deobfuscated scan copy (HTML entities decoded, zero-width/exotic spaces
        removed, decorative digits & fullwidth ASCII folded, CJK spaces collapsed)
        so obfuscated pirate ads are still caught without mutating the preview text.
        """
        stripped = text.strip()
        if not stripped:
            return []
        norm_text: str | None = None
        norm_spans: list[tuple[int, int]] = []
        raw_hit_spans: set[tuple[int, int]] = set()
        results: list[DetectionItem] = []
        for compiled in self._patterns:
            match = compiled.pattern.search(stripped)
            used_normalized = False
            raw_span: tuple[int, int] | None = None
            norm_match_text = ""
            if match is not None:
                raw_span = (match.start(), match.end())
                matched_text = match.group(0)
            else:
                if norm_text is None:
                    norm_text, norm_spans = normalize_for_noise_scan_with_map(stripped)
                if not norm_text or norm_text == stripped:
                    continue
                norm_match = compiled.pattern.search(norm_text)
                if norm_match is None or norm_match.start() == norm_match.end():
                    continue
                raw_start = norm_spans[norm_match.start()][0]
                raw_end = norm_spans[norm_match.end() - 1][1]
                raw_span = (raw_start, raw_end)
                if raw_span in raw_hit_spans:
                    continue
                used_normalized = True
                norm_match_text = norm_match.group(0)
                matched_text = stripped[raw_start:raw_end]

            raw_hit_spans.add(raw_span)
            reason = self._match_reason(compiled)
            if used_normalized and norm_match_text != matched_text:
                reason = f"{reason}（去混淆匹配：{norm_match_text}）"
            results.append(
                DetectionItem(
                    kind=DetectionKind.NOISE,
                    line_number=line_number,
                    text=stripped,
                    reason=reason,
                    rule_index=compiled.index,
                    rule_kind=compiled.rule.kind,
                    rule_pattern=compiled.rule.pattern,
                    rule_description=compiled.rule.description,
                    matched_text=matched_text,
                    confidence=compiled.rule.confidence,
                    action=compiled.rule.action,
                )
            )
        return results

    @staticmethod
    def _match_reason(compiled: _CompiledScanRule) -> str:
        description = compiled.rule.description.strip()
        if description:
            return f"匹配冗余内容规则：{description}"
        return f"匹配冗余内容规则 #{compiled.index + 1}"
