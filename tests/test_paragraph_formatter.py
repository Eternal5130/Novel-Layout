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
