from __future__ import annotations

import pytest

from core.cancellation import OperationCancelled
from core.layout_processor import LayoutProcessor
from models.document_state import DocumentState
from models.processed_document import LayoutOptions
from models.review_item import DetectionItem, DetectionKind, DetectionStatus
from models.rule_set import NoiseAction, ReplaceRule


def _document(text: str) -> DocumentState:
    return DocumentState.from_text(text, source_path=None, encoding="UTF-8")


def _chapter(line_number: int, text: str) -> DetectionItem:
    return DetectionItem(
        kind=DetectionKind.CHAPTER,
        line_number=line_number,
        text=text,
        reason="test chapter",
    )


def _noise(
    line_number: int,
    text: str,
    *,
    pattern: str,
    action: NoiseAction,
) -> DetectionItem:
    return DetectionItem(
        kind=DetectionKind.NOISE,
        line_number=line_number,
        text=text,
        reason="test noise",
        status=DetectionStatus.CONFIRMED,
        rule_kind="keyword",
        rule_pattern=pattern,
        matched_text=pattern,
        action=action,
    )


def test_apply_removes_confirmed_lines_and_inline_matches() -> None:
    document = _document(
        "第一章 起点\n正文广告A结束\n整行广告\n第二章 归途\n正文"
    )
    detections = [
        _chapter(1, "第一章 起点"),
        _chapter(4, "第二章 归途"),
        _noise(2, "正文广告A结束", pattern="广告A", action=NoiseAction.REMOVE_MATCH),
        _noise(3, "整行广告", pattern="整行广告", action=NoiseAction.REMOVE_LINE),
    ]

    processed = LayoutProcessor().apply(
        document=document,
        detections=detections,
        options=LayoutOptions(),
    )

    assert processed.text == "第一章 起点\n\n　　正文结束\n\n第二章 归途\n\n　　正文"
    assert processed.removed_line_numbers == {3}
    assert [(item.source_line_number, item.removed_text) for item in processed.inline_removals] == [
        (2, "广告A")
    ]
    assert [(chapter.title, chapter.source_line_number) for chapter in processed.chapters] == [
        ("第一章 起点", 1),
        ("第二章 归途", 4),
    ]


def test_apply_normalizes_titles_and_converts_chinese_without_splitting() -> None:
    document = _document(
        "第一章 起风了\n"
        "12. 旧港\n"
        "她停下脚步。风从长街尽头吹来。钟声落下。\n"
        "风从废墟尽头吹来。"
    )
    detections = [_chapter(1, "第一章 起风了"), _chapter(2, "12. 旧港")]

    processed = LayoutProcessor().apply(
        document=document,
        detections=detections,
        options=LayoutOptions(
            normalize_chapter_title=True,
            force_normalize=True,
            renumber_chapters=True,
            convert_chinese="s2t",
        ),
    )

    assert [chapter.title for chapter in processed.chapters] == ["第1章 起風了", "第2章 舊港"]
    assert "　　她停下腳步。風從長街盡頭吹來。鐘聲落下。" in processed.text
    assert "風從廢墟盡頭吹來。" in processed.text
    assert len(processed.lines) == 6
    assert processed.source_line_numbers == [1, None, 2, None, 3, 4]


def test_ignored_chapter_is_processed_as_body_text() -> None:
    chapter = _chapter(1, "第一章 标题")
    chapter.status = DetectionStatus.IGNORED

    processed = LayoutProcessor().apply(
        document=_document("第一章 标题\n正文"),
        detections=[chapter],
        options=LayoutOptions(),
    )

    assert processed.chapters == []
    assert processed.lines == ["　　第一章标题", "　　正文"]


def test_front_matter_is_not_counted_or_renumbered_as_first_chapter() -> None:
    document = _document("序章\n开场说明\n第一章 起点\n正文\n第二章 归途")
    detections = [
        _chapter(1, "序章"),
        _chapter(3, "第一章 起点"),
        _chapter(5, "第二章 归途"),
    ]

    processed = LayoutProcessor().apply(
        document=document,
        detections=detections,
        options=LayoutOptions(normalize_chapter_title=True, renumber_chapters=True),
    )

    assert [chapter.title for chapter in processed.chapters] == [
        "第1章 起点",
        "第2章 归途",
    ]
    assert processed.lines[0] == "序章"


def test_apply_reports_progress_and_honors_cancellation() -> None:
    document = _document("\n".join(["正文"] * 1000))
    progress: list[tuple[int, int]] = []

    LayoutProcessor().apply(
        document=document,
        detections=[],
        options=LayoutOptions(),
        progress_cb=lambda current, total: progress.append((current, total)),
    )
    assert progress == [(1000, 1000)]

    with pytest.raises(OperationCancelled):
        LayoutProcessor().apply(
            document=document,
            detections=[],
            options=LayoutOptions(),
            should_cancel=lambda: True,
        )


def test_replace_rules_are_applied_before_output() -> None:
    processed = LayoutProcessor().apply(
        document=_document("他说--你真的来了......"),
        detections=[],
        options=LayoutOptions(),
        replace_rules=[ReplaceRule(pattern=r"--", replacement="——"), ReplaceRule(pattern=r"\.{3,}", replacement="……")],
    )

    assert processed.text == "　　他说——你真的来了……"


@pytest.mark.parametrize("blank_count", range(5))
def test_body_spacing_is_fixed_regardless_of_source_blank_count(blank_count) -> None:
    processed = LayoutProcessor().apply(
        _document("\n甲\n" + "\n" * blank_count + "乙\n"), [], LayoutOptions(),
    )
    assert processed.lines == ["　　甲", "　　乙"]
    assert processed.source_line_numbers == [2, 3 + blank_count]


@pytest.mark.parametrize("before", range(4))
@pytest.mark.parametrize("after", range(4))
def test_title_spacing_is_fixed_and_keeps_last_body_line(before, after) -> None:
    source = ["第一章 起点", *([""] * after), "甲", "乙", *([""] * before), "第二章 终点", "丙"]
    second_heading = 4 + before + after
    processed = LayoutProcessor().apply(
        _document("\n".join(source)),
        [_chapter(1, source[0]), _chapter(second_heading, "第二章 终点")],
        LayoutOptions(),
    )
    assert processed.lines == ["第一章 起点", "", "　　甲", "　　乙", "", "第二章 终点", "", "　　丙"]
    assert processed.source_line_numbers == [
        1, 2 if after else None, 2 + after, 3 + after,
        4 + after if before else None, second_heading, None, second_heading + 1,
    ]
    assert processed.chapters[0].content_text.endswith("乙")
    assert "乙" in processed.chapters[0].preview_text


@pytest.mark.parametrize("indent", ["　　", "    ", "", "\t", "　 \t "])
def test_mixed_source_indent_is_replaced_only_for_body(indent) -> None:
    processed = LayoutProcessor().apply(
        _document(indent + "第一章 起点\n" + indent + "正文  "), [_chapter(1, "第一章 起点")],
        LayoutOptions(),
    )
    assert processed.lines == ["第一章 起点", "", "　　正文"]


@pytest.mark.parametrize("source_blanks", range(4))
def test_adjacent_titles_share_one_blank(source_blanks) -> None:
    processed = LayoutProcessor().apply(
        _document("第一章 起点\n" + "\n" * source_blanks + "第二章 终点"),
        [_chapter(1, "第一章 起点"), _chapter(2 + source_blanks, "第二章 终点")],
        LayoutOptions(),
    )
    assert processed.lines == ["第一章 起点", "", "第二章 终点"]
    assert processed.source_line_numbers == [1, 2 if source_blanks else None, 2 + source_blanks]


def test_blank_or_removed_titles_do_not_create_phantom_chapters() -> None:
    processed = LayoutProcessor().apply(
        _document("正文\n第一章 空标题\n第二章 删除\n第三章 末章\n结尾"),
        [_chapter(2, "第一章 空标题"), _chapter(3, "第二章 删除"), _chapter(4, "第三章 末章"),
         _noise(3, "第二章 删除", pattern="第二章 删除", action=NoiseAction.REMOVE_LINE)],
        LayoutOptions(normalize_chapter_title=True, renumber_chapters=True),
        replace_rules=[ReplaceRule(pattern="第一章 空标题", replacement="")],
    )
    assert [chapter.title for chapter in processed.chapters] == ["第1章 末章"]
    assert processed.chapter_line_numbers == {4}
    assert processed.removed_line_numbers == {3}


def test_formatting_preserves_punctuation_but_explicit_replacements_still_work() -> None:
    document = _document('他说, "你好!"')
    options = LayoutOptions()
    assert LayoutProcessor().apply(document, [], options).text == "　　" + document.text
    assert LayoutProcessor().apply(
        document, [], options, replace_rules=[ReplaceRule(pattern=", ", replacement="，")],
    ).text == '　　他说，"你好!"'
    assert LayoutProcessor().apply(
        _document("中文逗号后文"), [], options,
        replace_rules=[ReplaceRule(pattern="逗号", replacement=", ")],
    ).text == "　　中文, 后文"


def test_apply_removes_obfuscated_inline_noise_using_mapped_raw_span() -> None:
    raw_line = "她继续往前走（笔\u200b趣\u200b阁最快更新）没有回头。"
    document = _document(raw_line)
    detection = _noise(
        1,
        raw_line,
        pattern=r"（[^）]*笔趣阁[^）]*）",
        action=NoiseAction.REMOVE_MATCH,
    )
    detection.rule_kind = "regex"

    processed = LayoutProcessor().apply(
        document=document,
        detections=[detection],
        options=LayoutOptions(),
    )

    assert processed.text == "　　她继续往前走没有回头。"
    assert [(item.source_line_number, item.removed_text) for item in processed.inline_removals] == [
        (1, "（笔\u200b趣\u200b阁最快更新）")
    ]


def test_apply_removes_both_plain_and_obfuscated_inline_noise_on_same_line() -> None:
    raw_line = "她继续往前走（笔\u200b趣\u200b阁最快更新）和（笔趣阁）结束。"
    document = _document(raw_line)
    detection = _noise(
        1,
        raw_line,
        pattern=r"（[^）]*笔趣阁[^）]*）",
        action=NoiseAction.REMOVE_MATCH,
    )
    detection.rule_kind = "regex"

    processed = LayoutProcessor().apply(
        document=document,
        detections=[detection],
        options=LayoutOptions(),
    )

    assert processed.text == "　　她继续往前走和结束。"
    assert [item.removed_text for item in processed.inline_removals] == [
        "（笔趣阁）",
        "（笔\u200b趣\u200b阁最快更新）",
    ]
