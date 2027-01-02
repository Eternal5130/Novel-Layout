from __future__ import annotations

from core.chapter_anomaly_service import annotate_anomalous_chapters
from models.review_item import DetectionItem, DetectionKind, DetectionStatus


def _ch(
    line_number: int,
    text: str,
    *,
    rule_index: int | None = 0,
    rule_kind: str = "regex",
    rule_description: str = "第X章规则",
    status: DetectionStatus = DetectionStatus.PENDING,
) -> DetectionItem:
    return DetectionItem(
        kind=DetectionKind.CHAPTER,
        line_number=line_number,
        text=text,
        reason=f"匹配章节标题规则：{rule_description}",
        status=status,
        rule_index=rule_index,
        rule_kind=rule_kind,
        rule_description=rule_description,
    )


def test_flags_style_outliers_and_discontinuous_list_items_in_dominant_book() -> None:
    items = [
        _ch(1, "序章", rule_index=3, rule_description="关键词规则"),
        _ch(10, "第1章 开始"),
        _ch(20, "第2章 继续"),
        _ch(30, "第3章 深入"),
        _ch(40, "第4章 转折"),
        _ch(42, "1：甲", rule_index=2, rule_description="数字+分隔符"),
        _ch(43, "2：乙", rule_index=2, rule_description="数字+分隔符"),
        _ch(44, "3：丙", rule_index=2, rule_description="数字+分隔符"),
        _ch(50, "第5章 收束"),
        _ch(60, "后记", rule_index=3, rule_description="关键词规则"),
    ]

    count = annotate_anomalous_chapters(items)

    assert count == 3
    flagged = [item.text for item in items if item.anomaly_reason]
    assert flagged == ["1：甲", "2：乙", "3：丙"]
    assert "非主流格式" in items[5].anomaly_reason
    assert "编号倒退" in items[5].anomaly_reason
    assert "非主流格式" in items[6].anomaly_reason
    assert "编号倒退" in items[6].anomaly_reason
    assert "非主流格式" in items[7].anomaly_reason
    assert "编号倒退" in items[7].anomaly_reason
    # 序章 / 后记 and main chapters stay clean
    assert not items[0].anomaly_reason
    assert not items[8].anomaly_reason
    assert not items[9].anomaly_reason


def test_catches_in_body_list_regression_even_when_rule_matches_dominant_style() -> None:
    items = [
        _ch(1, "1. 起", rule_index=2),
        _ch(10, "2. 承", rule_index=2),
        _ch(20, "3. 转", rule_index=2),
        _ch(30, "4. 合", rule_index=2),
        _ch(40, "5. 续", rule_index=2),
        _ch(42, "1：补充说明", rule_index=2),
        _ch(43, "2：再次说明", rule_index=2),
        _ch(50, "6. 终", rule_index=2),
    ]

    assert annotate_anomalous_chapters(items) == 2
    assert [item.text for item in items if item.anomaly_reason] == ["1：补充说明", "2：再次说明"]


def test_distinguishes_volume_restart_from_brief_regression_and_catches_jumps_and_spikes() -> None:
    items = [
        _ch(1, "第1章 A"),
        _ch(2, "第2章 B"),
        _ch(3, "第3章 C"),
        _ch(4, "第4章 D"),
        _ch(5, "第5章 E"),
        _ch(6, "第7章 G"),      # moderate jump (skipped 6)
        _ch(7, "2024", rule_index=1, rule_description="纯数字行"),  # spike > 50, shouldn't move anchor
        _ch(8, "第8章 H"),      # back on track after spike
        # Genuine volume restart without keyword (5 consecutive increasing)
        _ch(9, "第1章 二卷一"),
        _ch(10, "第2章 二卷二"),
        _ch(11, "第3章 二卷三"),
        _ch(12, "第4章 二卷四"),
        _ch(13, "第5章 二卷五"),
    ]

    annotate_anomalous_chapters(items)
    flagged = {item.text: item.anomaly_reason for item in items if item.anomaly_reason}
    assert set(flagged) == {"第7章 G", "2024"}
    assert "编号跳号" in flagged["第7章 G"]
    assert "编号突变" in flagged["2024"]
    assert "非主流格式" in flagged["2024"]


def test_ignores_manual_chapters_and_handles_small_documents() -> None:
    items = [
        _ch(1, "第1章 A"),
        _ch(2, "第2章 B"),
        _ch(3, "手工标题", rule_index=None, rule_kind="manual", rule_description="手动添加"),
    ]

    assert annotate_anomalous_chapters(items) == 0


def test_volume_word_inside_chapter_title_does_not_suppress_regression() -> None:
    items = [
        _ch(1, "第1章 A"),
        _ch(2, "第2章 B"),
        _ch(3, "第3章 C"),
        _ch(4, "第4章 D"),
        _ch(5, "第5章 E"),
        _ch(6, "第1章 卷土重来"),
        _ch(7, "第6章 F"),
    ]

    annotate_anomalous_chapters(items)
    assert [item.text for item in items if item.anomaly_reason] == ["第1章 卷土重来"]


def test_anomaly_only_filter_keeps_dup_only_separate() -> None:
    from ui.detection_table_model import DetectionFilterProxyModel, DetectionTableModel

    model = DetectionTableModel()
    proxy = DetectionFilterProxyModel()
    proxy.setSourceModel(model)

    dup = _ch(1, "第一章 起点")
    dup.reason = "匹配章节规则  ⚠ 与第 5 行重复"
    anomaly = _ch(2, "1：临时列举", rule_index=2)
    anomaly.anomaly_reason = "非主流格式；编号倒退"
    model.set_detections([dup, anomaly])

    proxy.set_anomaly_only(True)
    assert proxy.rowCount() == 1
    assert model.detection_at(proxy.mapToSource(proxy.index(0, 0)).row()) is anomaly

    proxy.set_anomaly_only(False)
    proxy.set_dup_only(True)
    assert proxy.rowCount() == 1
    assert model.detection_at(proxy.mapToSource(proxy.index(0, 0)).row()) is dup


def test_large_gap_does_not_cascade_to_subsequent_chapters() -> None:
    items = [
        _ch(1, "第49章 A"),
        _ch(2, "第50章 B"),
        _ch(3, "第160章 C"),
        _ch(4, "第161章 D"),
        _ch(5, "第162章 E"),
        _ch(6, "第163章 F"),
    ]

    annotate_anomalous_chapters(items)
    assert [item.text for item in items if item.anomaly_reason] == ["第160章 C"]


def test_paginated_restart_does_not_cascade_forever() -> None:
    items = [
        _ch(1, "第100章 A"),
        _ch(2, "第101章 B"),
        _ch(3, "第102章 C"),
        _ch(4, "第103章 D"),
        _ch(5, "第104章 E"),
        _ch(6, "第1章 X（1）"),
        _ch(7, "第1章 X（2）"),
        _ch(8, "第2章 Y（1）"),
        _ch(9, "第2章 Y（2）"),
        _ch(10, "第3章 Z（1）"),
        _ch(11, "第3章 Z（2）"),
        _ch(12, "第4章 W（1）"),
        _ch(13, "第4章 W（2）"),
        _ch(14, "第5章 V（1）"),
        _ch(15, "第5章 V（2）"),
    ]

    assert annotate_anomalous_chapters(items) == 0


def test_style_outlier_at_start_or_middle_never_poisons_anchor() -> None:
    items = [
        _ch(1, "2024", rule_index=1, rule_description="纯数字行"),
        _ch(2, "第1章 A"),
        _ch(3, "第2章 B"),
        _ch(4, "第3章 C"),
        _ch(5, "第4章 D"),
        _ch(6, "100：某句话", rule_index=2, rule_description="数字+分隔符"),
        _ch(7, "第5章 E"),
        _ch(8, "第6章 F"),
    ]

    annotate_anomalous_chapters(items)
    assert [item.text for item in items if item.anomaly_reason] == ["2024", "100：某句话"]
    assert "非主流格式" in items[0].anomaly_reason
    assert "非主流格式" in items[5].anomaly_reason
    assert "编号突变" in items[5].anomaly_reason


def test_isolated_moderate_spike_does_not_cascade_after_return() -> None:
    items = [
        _ch(1, "1. 起", rule_index=2),
        _ch(2, "2. 承", rule_index=2),
        _ch(3, "3. 转", rule_index=2),
        _ch(4, "4. 合", rule_index=2),
        _ch(5, "5. 续", rule_index=2),
        _ch(6, "40：插曲列表", rule_index=2),
        _ch(7, "6. 终", rule_index=2),
        _ch(8, "7. 尾", rule_index=2),
    ]

    annotate_anomalous_chapters(items)
    assert [item.text for item in items if item.anomaly_reason] == ["40：插曲列表"]
    assert "编号突变" in items[5].anomaly_reason


def test_special_words_inside_chapter_subtitle_do_not_reset_anchor() -> None:
    items = [_ch(i, f"第{i}章 正文") for i in range(1, 15)]
    items.append(_ch(15, "第1章 大结局前夜"))
    items.append(_ch(16, "第15章 尾声"))

    annotate_anomalous_chapters(items)
    assert [item.text for item in items if item.anomaly_reason] == ["第1章 大结局前夜"]


def test_standalone_volume_header_resets_anchor_for_new_volume() -> None:
    items = [_ch(i, f"第{i}章 A") for i in range(1, 11)]
    items.append(_ch(11, "第二卷 暗流"))
    items.extend([
        _ch(12, "第1章 启程"),
        _ch(13, "第2章 赶路"),
        _ch(14, "第3章 遇袭"),
        _ch(15, "第4章 归来"),
    ])

    assert annotate_anomalous_chapters(items) == 0


def test_extra_chapter_does_not_mask_skip_or_regression() -> None:
    skip_items = [_ch(i, f"第{i}章 A") for i in range(1, 11)]
    skip_items.append(_ch(11, "番外 雪夜"))
    skip_items.append(_ch(12, "第15章 跳过四章"))
    skip_items.append(_ch(13, "第16章 继续"))

    assert annotate_anomalous_chapters(skip_items) == 1
    assert "编号跳号" in skip_items[11].anomaly_reason

    reg_items = [_ch(i, f"第{i}章 A") for i in range(1, 11)]
    reg_items.append(_ch(11, "番外1 角色访谈"))
    reg_items.append(_ch(12, "第1章 倒退"))
    reg_items.append(_ch(13, "第2章 倒退"))
    reg_items.append(_ch(14, "第11章 回来"))

    assert annotate_anomalous_chapters(reg_items) == 2
    assert "编号倒退" in reg_items[11].anomaly_reason
    assert "编号不连续" in reg_items[12].anomaly_reason


def test_superscript_digit_does_not_raise_in_cn2int_or_anomaly_service() -> None:
    from core.chinese_numerals import cn2int

    assert cn2int("²") is None
    items = [_ch(1, "²"), _ch(2, "第1章 A"), _ch(3, "第2章 B"), _ch(4, "第3章 C")]
    assert annotate_anomalous_chapters(items) == 0
