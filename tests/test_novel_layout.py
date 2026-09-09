from __future__ import annotations

from dataclasses import fields

import pytest

from core.layout_processor import LayoutProcessor
from core.paragraph_formatter import ParagraphFormatter
from models.document_state import DocumentState
from models.format_options import FormatOptions
from models.paragraph import Paragraph, ParagraphKind as Kind
from models.processed_document import LayoutOptions
from models.review_item import DetectionItem, DetectionKind


RETIRED_OPTIONS = {
    "normalize_indent", "indent_text", "indent_style", "paragraph_spacing",
    "title_blank_before", "title_blank_after", "collapse_blank_lines",
    "cleanup_blank_lines", "split_long_lines", "split_threshold",
    "punctuation", "layout_preset",
}


def test_only_content_transformations_remain_configurable() -> None:
    assert not RETIRED_OPTIONS.intersection(item.name for item in fields(LayoutOptions))
    assert {item.name for item in fields(FormatOptions)} == {
        "normalize_chapter_title", "force_normalize", "renumber_chapters",
        "force_prefix_numbering", "convert_chinese",
    }


@pytest.mark.parametrize("clean", [True, False])
def test_fixed_novel_layout_preserves_paragraphs_separators_and_sources(clean) -> None:
    document = DocumentState.from_text(
        '\n  第一章 雨夜  \n\n\t正文甲, "你好!"\n\n\n　　正文乙\n＊＊＊\n正文丙\n\n第二章 来信\n结尾\n\n',
        None, "UTF-8",
    )
    detections = [
        DetectionItem(kind=DetectionKind.CHAPTER, line_number=2, text="第一章 雨夜", reason="test"),
        DetectionItem(kind=DetectionKind.CHAPTER, line_number=11, text="第二章 来信", reason="test"),
    ]
    result = LayoutProcessor().apply(document, detections, LayoutOptions(
        decode_html_entities=clean, strip_invisible_chars=clean,
        nfkc_normalize=clean, remove_cjk_spaces=clean,
    ))
    # Symbol-only scene dividers survive even with standard cleanup enabled.
    separator = "＊＊＊"
    assert result.lines == [
        "第一章 雨夜", "", '　　正文甲, "你好!"', "　　正文乙",
        "　　" + separator, "　　正文丙", "", "第二章 来信", "", "　　结尾",
    ]
    assert result.source_line_numbers == [2, 3, 4, 7, 8, 9, 10, 11, None, 12]
    assert result.chapters[0].content_text.endswith("正文丙")
    assert "正文乙" in result.chapters[0].preview_text
    assert result.removed_line_numbers == set()


def test_formatter_normalizes_whitespace_without_changing_input_or_adding_indent_twice() -> None:
    paragraphs = [
        Paragraph(Kind.TITLE, "\t第一章 雨夜　", [1]),
        Paragraph(Kind.BODY, "  \t　正文甲  ", [2]),
        Paragraph(Kind.BLANK, "", [3]),
        Paragraph(Kind.BODY, "　　正文乙", [4]),
    ]
    lines, sources = ParagraphFormatter().format(paragraphs, FormatOptions())
    assert lines == ["第一章 雨夜", "", "　　正文甲", "　　正文乙"]
    assert sources == [1, None, 2, 4]
    assert paragraphs[0].text == "\t第一章 雨夜　"
    assert paragraphs[1].text == "  \t　正文甲  "
    assert paragraphs[2].kind == Kind.BLANK
    reformatted = [
        Paragraph(Kind.TITLE if i == 0 else Kind.BODY if text else Kind.BLANK, text, [i + 1])
        for i, text in enumerate(lines)
    ]
    assert ParagraphFormatter().format(reformatted, FormatOptions())[0] == lines


def test_long_dialogue_and_hard_wrapped_lines_are_never_resegmented() -> None:
    dialogue = '她说：“欸？我？怎么会是我？”他说：“是你。”雨还在下。' * 30
    source = dialogue + "\n这是没有句末标点的一行\n接下来仍然是独立一段"
    result = LayoutProcessor().apply(DocumentState.from_text(source, None, "UTF-8"), [], LayoutOptions())
    assert result.lines == ["　　" + line for line in source.splitlines()]
    assert result.source_line_numbers == [1, 2, 3]
