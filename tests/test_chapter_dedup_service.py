from __future__ import annotations

from core.chapter_dedup_service import annotate_duplicates
from core.chinese_numerals import cn2int
from models.review_item import DetectionItem, DetectionKind


def _chapter(line_number: int, text: str) -> DetectionItem:
    return DetectionItem(
        kind=DetectionKind.CHAPTER,
        line_number=line_number,
        text=text,
        reason="匹配章节标题规则",
    )


def test_cn2int_handles_place_value_and_positional_forms() -> None:
    assert cn2int("十一") == 11
    assert cn2int("二十") == 20
    assert cn2int("一百零五") == 105
    assert cn2int("二零二四") == 2024
    assert cn2int("十万") == 100000
    assert cn2int("二十万") == 200000
    assert cn2int("一百万") == 1000000
    assert cn2int("两千五百万") == 25000000
    assert cn2int("一百二十万") == 1200000
    assert cn2int("一万零二十") == 10020
    assert cn2int("零") is None
    assert cn2int("零", allow_zero=True) == 0


def test_annotate_duplicates_distinguishes_ten_wan_from_10010() -> None:
    items = [
        _chapter(1, "第十万章 起点"),
        _chapter(2, "第100000章 起点"),
        _chapter(3, "第10010章 起点"),
    ]

    annotate_duplicates(items)

    assert "⚠" in items[0].reason and "第 2 行" in items[0].reason
    assert "⚠" in items[1].reason and "第 1 行" in items[1].reason
    assert "⚠" not in items[2].reason


def test_annotate_duplicates_matches_chinese_and_arabic_chapter_numbers() -> None:
    items = [
        _chapter(1, "第十一章 归途"),
        _chapter(4, "第11章 归途"),
        _chapter(7, "第二十章 破晓"),
        _chapter(10, "第20章 破晓"),
        _chapter(13, "第一百零五章 终局"),
        _chapter(16, "第105章 终局"),
    ]

    annotate_duplicates(items)

    for item in items:
        assert "⚠" in item.reason
    assert "第 4 行" in items[0].reason
    assert "第 1 行" in items[1].reason
    assert "第 10 行" in items[2].reason
    assert "第 7 行" in items[3].reason
    assert "第 16 行" in items[4].reason
    assert "第 13 行" in items[5].reason


def test_dup_only_filter_excludes_warning_flagged_noise_items() -> None:
    from ui.detection_table_model import DetectionFilterProxyModel, DetectionTableModel

    model = DetectionTableModel()
    proxy = DetectionFilterProxyModel()
    proxy.setSourceModel(model)
    proxy.set_dup_only(True)

    dup_chapter = _chapter(1, "第一章 起点")
    dup_chapter.reason = "章节  ⚠ 与第 5 行重复"
    warn_noise = DetectionItem(
        kind=DetectionKind.NOISE,
        line_number=2,
        text="长正文笔趣阁",
        reason="冗余  ⚠ 命中长行，未自动确认",
    )
    model.set_detections([dup_chapter, warn_noise])

    assert proxy.rowCount() == 1
    source_row = proxy.mapToSource(proxy.index(0, 0)).row()
    assert model.detection_at(source_row) is dup_chapter
