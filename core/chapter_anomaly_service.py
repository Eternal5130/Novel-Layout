from __future__ import annotations

from collections import Counter
import re

from core.chapter_structure_diagnostic_service import ChapterStructureDiagnosticService
from models.review_item import DetectionItem, DetectionKind, DetectionStatus

_MIN_CHAPTERS_FOR_STYLE_OUTLIER = 5
_DOMINANT_RULE_RATIO = 0.6
_MIN_CHAPTERS_FOR_SEQUENCE = 3
_MAX_NORMAL_GAP = 50
_RESTART_RUN_LENGTH = 5

_SPECIAL_SECTION_RE = re.compile(
    r"^[ \t　]*(?:序章|序言|自序|序|前言|导言|引子|楔子|"
    r"(?:内容|文章|作品)?简介|文案|"
    r"终章|终幕|大结局|后记|尾声|番外|外传|特别篇|间章|幕间|"
    r"prologue|epilogue|interlude)"
    r"(?:$|[\s:：·、._—\-（(\[【\d零一二两三四五六七八九十百千万])",
    re.IGNORECASE,
)

_VOLUME_BOUNDARY_RE = re.compile(
    r"^[ \t　]*(?:"
    r"新卷(?:$|[\s:：·、._—\-（(\[【\d零一二两三四五六七八九十百千万])|"
    r"卷(?:之|[\d零一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟])|"
    r"【[\s　]*第[\d零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟０-９]{1,7}卷[\s　]*】|"
    r"（[\s　]*第[\d零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟０-９]{1,7}卷[\s　]*）|"
    r"\([\s　]*第[\d零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟０-９]{1,7}卷[\s　]*\)|"
    r"\[[\s　]*第[\d零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟０-９]{1,7}卷[\s　]*\]|"
    r"第[\d零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟０-９]{1,7}卷|"
    r"vol(?:ume)?[.、]?\s*\d+"
    r")",
    re.IGNORECASE,
)


def _is_special_section(title: str) -> bool:
    return _SPECIAL_SECTION_RE.match(title.strip()) is not None


def _is_volume_boundary(title: str) -> bool:
    return _VOLUME_BOUNDARY_RE.match(title.strip()) is not None


def _append_reason(item: DetectionItem, message: str) -> None:
    if not item.anomaly_reason:
        item.anomaly_reason = message
    elif message not in item.anomaly_reason:
        item.anomaly_reason = f"{item.anomaly_reason}；{message}"


def _rule_label(item: DetectionItem) -> str:
    desc = item.rule_description.strip()
    if desc:
        return desc
    if item.rule_index is not None:
        return f"规则 #{item.rule_index + 1}"
    return item.rule_pattern or "未知规则"


def annotate_anomalous_chapters(items: list[DetectionItem]) -> int:
    """Flag outlier and discontinuous chapter detections via ``item.anomaly_reason``.

    Two complementary signals catch false positives such as in-body ``1：`` / ``2：`` /
    ``3：`` list lines or stray years without polluting ``item.reason`` (which carries
    duplicate-title warnings):

    1. **Style outlier**: When one rule clearly dominates (>= 60% of at least 5 active
       non-manual, non-special chapters), chapters hit by any other rule are flagged.
    2. **Sequence discontinuity**: Tracks the running chapter-number anchor. Brief runs
       (< 5 consecutive increasing chapters) below the anchor are flagged as regressions
       (e.g. ``100 -> 1, 2, 3 -> 101``), large forward spikes (> 50) are flagged without
       moving the anchor, and moderate forward gaps (2..50) are flagged as skips.

    Returns the number of chapters currently flagged with a non-empty ``anomaly_reason``.
    """
    for item in items:
        if item.kind == DetectionKind.CHAPTER:
            item.anomaly_reason = ""

    active = [
        item
        for item in sorted(items, key=lambda d: d.line_number)
        if item.kind == DetectionKind.CHAPTER and item.status != DetectionStatus.IGNORED
    ]
    if not active:
        return 0

    outlier_ids = _flag_style_outliers(active)
    _flag_sequence_anomalies(active, outlier_ids)
    return sum(1 for item in active if item.anomaly_reason)


def _flag_style_outliers(active_chapters: list[DetectionItem]) -> set[int]:
    outlier_ids: set[int] = set()
    ruled = [
        item
        for item in active_chapters
        if (
            item.rule_kind != "manual"
            and item.rule_index is not None
            and not _is_special_section(item.text)
        )
    ]
    if len(ruled) < _MIN_CHAPTERS_FOR_STYLE_OUTLIER:
        return outlier_ids

    counts = Counter(item.rule_index for item in ruled)
    dominant_index, dominant_count = counts.most_common(1)[0]
    if dominant_count / len(ruled) < _DOMINANT_RULE_RATIO:
        return outlier_ids

    dominant_sample = next(item for item in ruled if item.rule_index == dominant_index)
    dominant_name = _rule_label(dominant_sample)
    total = len(ruled)
    for item in ruled:
        if item.rule_index != dominant_index:
            outlier_ids.add(id(item))
            _append_reason(
                item,
                f"非主流格式（全书 {dominant_count}/{total} 章为“{dominant_name}”）",
            )
    return outlier_ids


def _extract_number_with_pure_digits(title: str) -> int | None:
    number = ChapterStructureDiagnosticService._extract_number(title)
    if number is not None:
        return number
    stripped = title.strip()
    if stripped.isdecimal():
        return int(stripped)
    return None


def _flag_sequence_anomalies(
    active_chapters: list[DetectionItem],
    outlier_ids: set[int],
) -> None:
    timeline: list[tuple[DetectionItem, int | None]] = []
    for item in active_chapters:
        if item.rule_kind == "manual":
            continue
        number = None if _is_special_section(item.text) else _extract_number_with_pure_digits(item.text)
        if number is not None:
            timeline.append((item, number))
        elif id(item) not in outlier_ids and _is_volume_boundary(item.text):
            timeline.append((item, None))

    if sum(1 for _, n in timeline if n is not None) < _MIN_CHAPTERS_FOR_SEQUENCE:
        return

    def _flush_regression_run(run: list[tuple[DetectionItem, int]], anchor_value: int) -> None:
        for idx, (entry, entry_num) in enumerate(run):
            if idx == 0:
                _append_reason(entry, f"编号倒退（主序列约 {anchor_value}，当前 {entry_num}）")
            else:
                _append_reason(entry, f"编号不连续（主序列约 {anchor_value}，当前 {entry_num}）")

    def _returns_to_anchor(start_idx: int, anchor_value: int, spike_num: int) -> bool:
        """Check if a following core chapter drops back between anchor and spike."""
        checked = 0
        for next_item, next_num in timeline[start_idx + 1:]:
            if next_num is None or _is_volume_boundary(next_item.text):
                break
            if id(next_item) in outlier_ids:
                continue
            if anchor_value <= next_num < spike_num:
                return True
            checked += 1
            if checked >= _RESTART_RUN_LENGTH - 1:
                break
        return False

    anchor: int | None = None
    regression_run: list[tuple[DetectionItem, int]] = []

    for i, (item, num) in enumerate(timeline):
        # Standalone volume/extra headers (e.g. "第二卷 暗流") carry no chapter
        # number, so flush any pending regression and reset the running anchor.
        if num is None:
            if regression_run and anchor is not None:
                _flush_regression_run(regression_run, anchor)
                regression_run.clear()
            anchor = None
            continue

        # Style outliers (e.g. stray 1：/2： or 2024 in a 第X章 book) must never
        # initialize or poison the running sequence anchor of legitimate chapters.
        if id(item) in outlier_ids:
            if anchor is not None:
                if num < anchor:
                    _append_reason(item, f"编号倒退（主序列约 {anchor}，当前 {num}）")
                elif num - anchor > _MAX_NORMAL_GAP:
                    _append_reason(item, f"编号突变（主序列约 {anchor}，当前 {num}）")
                elif num - anchor > 1:
                    _append_reason(
                        item,
                        f"编号跳号（前序 {anchor} → 当前 {num}，跳过 {num - anchor - 1} 章）",
                    )
            continue

        if _is_volume_boundary(item.text):
            if regression_run and anchor is not None:
                _flush_regression_run(regression_run, anchor)
                regression_run.clear()
            anchor = num
            continue

        if anchor is None:
            anchor = num
            continue

        if num < anchor:
            # Allow equal consecutive numbers inside regression_run so paginated
            # titles like 第1章（1）/ 第1章（2） don't flush forever and cascade.
            if regression_run:
                if num < regression_run[-1][1]:
                    _flush_regression_run(regression_run, anchor)
                    regression_run = [(item, num)]
                else:
                    regression_run.append((item, num))
                    distinct_count = len({entry_num for _, entry_num in regression_run})
                    if distinct_count >= _RESTART_RUN_LENGTH:
                        anchor = num
                        regression_run.clear()
            else:
                regression_run = [(item, num)]
            continue

        if regression_run:
            _flush_regression_run(regression_run, anchor)
            regression_run.clear()

        if num == anchor:
            continue

        gap = num - anchor
        if gap == 1:
            anchor = num
            continue

        if _returns_to_anchor(i, anchor, num):
            # Isolated forward spike (e.g. 50 -> 95 -> 51 or 50 -> 2024 -> 51):
            # flag it without moving the anchor so following chapters stay clean.
            _append_reason(item, f"编号突变（主序列约 {anchor}，当前 {num}）")
            continue

        _append_reason(item, f"编号跳号（前序 {anchor} → 当前 {num}，跳过 {gap - 1} 章）")
        # Advance anchor when subsequent chapters genuinely continue from this
        # number (e.g. 100 -> 160, 161, 162...), preventing every later chapter
        # from cascading as anomalous.
        anchor = num

    if regression_run and anchor is not None:
        _flush_regression_run(regression_run, anchor)
