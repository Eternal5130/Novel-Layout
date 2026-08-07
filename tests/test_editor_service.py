import pytest

from core.chapter_title import is_first_chapter_title
from core.editor_service import EditorService
from models.document_state import DocumentState
from models.review_item import DetectionItem, DetectionKind


def _document(text: str) -> DocumentState:
    return DocumentState.from_text(text, source_path=None, encoding="UTF-8")


def _chapter(line_number: int, text: str) -> DetectionItem:
    return DetectionItem(
        kind=DetectionKind.CHAPTER,
        line_number=line_number,
        text=text,
        reason="test chapter",
    )


@pytest.mark.parametrize(
    "title",
    ["第一章标题", "第1章 标题", "正文第一章 标题", "1. 标题", "Chapter 1 Title"],
)
def test_recognizes_common_first_chapter_titles(title: str) -> None:
    assert is_first_chapter_title(title)


@pytest.mark.parametrize("title", ["序章", "第二章 标题", "Chapter 2 Title"])
def test_does_not_treat_other_titles_as_first_chapter(title: str) -> None:
    assert not is_first_chapter_title(title)


def test_starts_at_first_chapter_without_empty_preface() -> None:
    document = _document("\n第一章 起点\n正文\n第二章 归途")

    sections = EditorService().build_sections(
        document,
        [_chapter(2, "第一章 起点"), _chapter(4, "第二章 归途")],
    )

    assert [section.title for section in sections] == ["第一章 起点", "第二章 归途"]


def test_groups_everything_before_first_chapter_as_preface() -> None:
    document = _document("序章\n开场说明\n第一章 起点\n正文\n第二章 归途")

    sections = EditorService().build_sections(
        document,
        [
            _chapter(1, "序章"),
            _chapter(3, "第一章 起点"),
            _chapter(5, "第二章 归途"),
        ],
    )

    assert [section.title for section in sections] == ["前言", "第一章 起点", "第二章 归途"]
    assert (sections[0].start_line, sections[0].end_line) == (1, 2)
