from __future__ import annotations

from copy import deepcopy
from dataclasses import fields, replace

import pytest

from core.cancellation import OperationCancelled
from core.layout_processor import LayoutProcessor
from core.paragraph_formatter import ParagraphFormatter
from models.document_state import DocumentState
from models.format_options import FormatOptions
from models.paragraph import Paragraph, ParagraphKind as Kind
from models.processed_document import LayoutOptions
from models.rule_set import ReplaceRule


def test_format_options_are_separate_and_keep_the_flat_layout_keyword_api() -> None:
    layout = LayoutOptions(convert_chinese="t2s", normalize_chapter_title=True, nfkc_normalize=False)
    formatting = layout.to_format_options()
    assert type(formatting) is FormatOptions
    assert not hasattr(formatting, "nfkc_normalize")
    assert all(getattr(formatting, item.name) == getattr(layout, item.name) for item in fields(FormatOptions))
    formatting.convert_chinese = "s2t"
    assert layout.convert_chinese == "t2s"
    assert replace(layout, renumber_chapters=True).nfkc_normalize is False


def test_formatter_preserves_dialogue_paragraph_provenance_and_input() -> None:
    paragraphs = [
        Paragraph(Kind.TITLE, "第一章 开始", [1]),
        Paragraph(Kind.BODY, "她说：“欸？我？怎么会是我？”她站起身。风吹过。", [2]),
    ]
    before = deepcopy(paragraphs)
    lines, sources = ParagraphFormatter().format(paragraphs, FormatOptions())
    assert lines == ["第一章 开始", "", "　　她说：“欸？我？怎么会是我？”她站起身。风吹过。"]
    assert sources == [1, None, 2]
    assert paragraphs == before


def test_front_matter_is_formatted_as_a_heading_but_never_renumbered() -> None:
    paragraphs = [
        Paragraph(Kind.FRONT_MATTER, "序章", [1]),
        Paragraph(Kind.BODY, "开场", [2]),
        Paragraph(Kind.TITLE, "第五章 起风", [3]),
    ]
    lines, sources = ParagraphFormatter().format(paragraphs, FormatOptions(
        normalize_chapter_title=True, renumber_chapters=True, convert_chinese="s2t",
    ))
    assert lines == ["序章", "", "　　開場", "", "第1章 起風"]
    assert sources == [1, None, 2, None, 3]


def test_pipeline_exposes_cleaned_paragraphs_before_formatting() -> None:
    document = DocumentState.from_text("ＡＢＣ正文逗号后文。第二句。", None, "UTF-8")
    processed = LayoutProcessor().apply(document, [], LayoutOptions(), replace_rules=[ReplaceRule(pattern="逗号", replacement=", ")])
    assert processed.paragraphs == [Paragraph(Kind.BODY, "ABC正文, 后文。第二句。", [1])]
    assert processed.lines == ["　　ABC正文, 后文。第二句。"]
    assert processed.source_line_numbers == [1]
    assert document.text == "ＡＢＣ正文逗号后文。第二句。"


def test_formatter_preserves_all_paragraph_sources_without_inventing_output_origins() -> None:
    paragraph = Paragraph(Kind.BODY, "正文", [3, 4])
    assert ParagraphFormatter().format([paragraph], FormatOptions()) == (["　　正文"], [3])
    assert paragraph.source_line_numbers == [3, 4]


@pytest.mark.parametrize("paragraphs", [[], [Paragraph(Kind.BLANK, "", [1]), Paragraph(Kind.BLANK, "", [2])]])
def test_empty_or_all_blank_documents_produce_no_output(paragraphs) -> None:
    assert ParagraphFormatter().format(paragraphs, FormatOptions()) == ([], [])


def test_formatter_and_short_pipeline_honor_cancellation() -> None:
    with pytest.raises(OperationCancelled):
        ParagraphFormatter().format([Paragraph(Kind.BODY, "正文", [1])], FormatOptions(), lambda: True)
    with pytest.raises(OperationCancelled):
        LayoutProcessor().apply(DocumentState.from_text("正文", None, "UTF-8"), [], LayoutOptions(), should_cancel=lambda: True)


def test_cancellation_is_checked_during_formatting() -> None:
    checks = iter([False, True])
    with pytest.raises(OperationCancelled):
        ParagraphFormatter().format(
            [Paragraph(Kind.BODY, "正文", [number]) for number in range(1, 2001)],
            FormatOptions(), lambda: next(checks),
        )


def test_cancellation_is_checked_before_chinese_conversion() -> None:
    checks = iter([False, True])
    with pytest.raises(OperationCancelled):
        ParagraphFormatter().format(
            [Paragraph(Kind.BODY, "正文", [1])], FormatOptions(convert_chinese="s2t"), lambda: next(checks),
        )


def test_expanded_units_and_bracketed_titles_normalize_and_diagnose() -> None:
    from core.chapter_normalizer import force_prefix_numbering, normalize_chapter
    from core.chapter_structure_diagnostic_service import ChapterStructureDiagnosticService
    from core.chapter_title import is_first_chapter_title
    from models.review_item import DetectionItem, DetectionKind

    assert is_first_chapter_title("第1话 启程")
    assert is_first_chapter_title("第1幕 开场")
    assert is_first_chapter_title("第1折 序幕")
    assert is_first_chapter_title("【第1章】 初遇")
    assert is_first_chapter_title("正文：第一章 起点")

    assert normalize_chapter("【第1章】 初遇") == "第1章 初遇"
    assert normalize_chapter("第一话 启程") == "第1章 启程"
    assert normalize_chapter("「三」破局") == "第3章 破局"
    assert normalize_chapter("第12章！危机") == "第12章 危机"
    assert normalize_chapter("Vol.1 Chapter 3") == "第3章"
    assert normalize_chapter("第2卷 第1章 启程") == "第1章 启程"
    assert normalize_chapter("第一章 一夜暴富") == "第1章 一夜暴富"
    assert normalize_chapter("第11章 百万富翁") == "第11章 百万富翁"
    assert normalize_chapter("番外 第一话") == "番外 第1话"
    assert normalize_chapter("番外一 雪夜") == "番外1 雪夜"
    assert normalize_chapter("大结局（上）") == "大结局（上）"
    assert normalize_chapter("第一章 一千个大结局") == "第1章 一千个大结局"
    assert normalize_chapter("第十二章 三百年间的间章") == "第12章 三百年间的间章"
    assert normalize_chapter("第一章 两人间的序言") == "第1章 两人间的序言"
    assert normalize_chapter("【第1章） 错配") == "【第1章） 错配"
    assert normalize_chapter("（第2章】 错配") == "（第2章】 错配"
    assert normalize_chapter("第１章 标题") == "第1章 标题"
    assert force_prefix_numbering("第1话 启程", 2) == "第1话 启程"
    assert force_prefix_numbering("第一话 启程", 5) == "第一话 启程"
    assert force_prefix_numbering("正文：第一章 起点", 5) == "正文：第一章 起点"
    assert force_prefix_numbering("【第1章】 初遇", 2) == "【第1章】 初遇"
    assert not is_first_chapter_title("【第1章） 初遇")
    assert not is_first_chapter_title("（第1章】 初遇")

    ex = ChapterStructureDiagnosticService._extract_number
    assert ex("一. 风起") == 1
    assert ex("一：归途") == 1
    assert ex("【01】初遇") == 1
    assert ex("[02] 觉醒") == 2
    assert ex("「三」破局") == 3
    assert ex("Part II Turning Point") == 2
    assert ex("Chapter IV: End") == 4
    assert ex("12. 第3章回忆") == 12
    assert ex("第零章 序幕") == 0
    assert ex("第0章 序幕") == 0
    assert ex("卷之三 破局") is None
    assert ex("第二卷 暗流") is None

    paragraphs = [
        Paragraph(Kind.TITLE, "第一话 启程", [1]),
        Paragraph(Kind.TITLE, "【第二章】 暗流", [2]),
        Paragraph(Kind.TITLE, "正文：第三幕 破局", [3]),
        Paragraph(Kind.TITLE, "第十二章！危机", [4]),
        Paragraph(Kind.TITLE, "【第1章） 错配", [5]),
    ]
    lines, _ = ParagraphFormatter().format(
        paragraphs, FormatOptions(normalize_chapter_title=True)
    )
    assert lines == ["第1话 启程", "", "【第2章】 暗流", "", "正文：第3幕 破局", "", "第12章！危机", "", "【第1章） 错配"]

    renumbered, _ = ParagraphFormatter().format(
        paragraphs[:3], FormatOptions(normalize_chapter_title=True, renumber_chapters=True)
    )
    assert renumbered == ["第1话 启程", "", "【第2章】 暗流", "", "正文：第3幕 破局"]

    diag = ChapterStructureDiagnosticService()
    doc = DocumentState.from_text("第1话 A\n正文\n第3话 C\n正文\n第4话 D", None, "UTF-8")
    detections = [
        DetectionItem(DetectionKind.CHAPTER, 1, "第1话 A", "ch"),
        DetectionItem(DetectionKind.CHAPTER, 3, "第3话 C", "ch"),
        DetectionItem(DetectionKind.CHAPTER, 5, "第4话 D", "ch"),
    ]
    issues = diag.diagnose(document=doc, detections=detections, sections=[])
    assert any(issue.title == "疑似缺章" for issue in issues)
