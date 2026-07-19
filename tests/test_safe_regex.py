from __future__ import annotations

import pytest

from core.safe_regex import (
    MAX_PATTERN_LENGTH,
    RegexSafetyError,
    compile_keyword,
    compile_pattern,
    validate_pattern,
)


@pytest.mark.parametrize(
    "pattern",
    [r"(a+)+$", r"(a|aa)+$", r"(?:.*a)*$"],
)
def test_rejects_catastrophic_backtracking_shapes(pattern: str) -> None:
    problem = validate_pattern(pattern)

    assert problem is not None
    with pytest.raises(RegexSafetyError):
        compile_pattern(pattern)


def test_rejects_empty_invalid_oversized_and_excessive_repetition() -> None:
    assert validate_pattern("") == "正则不能为空"
    assert validate_pattern("[") is not None
    assert "过长" in validate_pattern("a" * (MAX_PATTERN_LENGTH + 1))
    assert "上限过大" in validate_pattern("a{10001}")


def test_accepts_safe_backreference_and_assertions() -> None:
    pattern = r"([~～])\1{3,}"

    assert validate_pattern(pattern) is None
    assert compile_pattern(pattern).fullmatch("~~~~")
    assert compile_pattern(r"(?<![！？。…])---+(?![！？。…])")


def test_keyword_is_escaped_and_limited() -> None:
    compiled = compile_keyword("a+b")

    assert compiled.search("x a+b y")
    assert not compiled.search("x aaab y")
    with pytest.raises(RegexSafetyError, match="不能为空"):
        compile_keyword("")
    with pytest.raises(RegexSafetyError, match="过长"):
        compile_keyword("x" * (MAX_PATTERN_LENGTH + 1))
