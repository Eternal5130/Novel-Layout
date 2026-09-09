from __future__ import annotations

from core.layout_processor import LayoutProcessor
from models.document_state import DocumentState
from scripts.run_sample_regression import run_layout_check


def test_sample_regression_checks_exact_lines_and_source_mappings() -> None:
    document = DocumentState.from_text("甲\n乙", None, "UTF-8")
    check = {
        "name": "exact",
        "options": {},
        "lines": ["　　甲", "　　乙"],
        "source_line_numbers": [1, 2],
    }
    assert run_layout_check("test.txt", check, document, [], [], [], LayoutProcessor()) == []
    check["lines"] = ["甲", "乙"]
    check["source_line_numbers"] = [1, 2, 2]
    issues = run_layout_check("test.txt", check, document, [], [], [], LayoutProcessor())
    assert len(issues) == 2
    assert "lines expected" in issues[0]
    assert "source_line_numbers expected" in issues[1]
