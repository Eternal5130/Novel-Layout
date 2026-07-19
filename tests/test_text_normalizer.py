from __future__ import annotations

from core.text_normalizer import (
    apply_replace_rules,
    compile_replace_rules,
    normalize_line,
)
from models.rule_set import ReplaceRule


def test_normalize_line_applies_each_requested_transform() -> None:
    value = "ＡＢＣ１２３　风  从​废墟&nbsp;&amp;"

    assert normalize_line(value) == "ABC123 风从废墟 &"
    assert normalize_line(
        value,
        strip_invisible=False,
        nfkc=False,
        decode_html=False,
        remove_cjk_spaces=False,
    ) == value


def test_normalize_line_removes_repeated_cjk_spaces_until_stable() -> None:
    assert normalize_line("风  从 \t 废 墟", remove_cjk_spaces=True) == "风从废墟"
    assert normalize_line("风  从", remove_cjk_spaces=False) == "风  从"


def test_replace_rules_support_backreferences_and_skip_disabled_or_unsafe() -> None:
    rules = [
        ReplaceRule(pattern=r"([~～])\1{3,}", replacement=r"\1\1\1"),
        ReplaceRule(pattern=r"(a+)+$", replacement="bad"),
        ReplaceRule(pattern=r"--", replacement="——", enabled=False),
    ]

    assert apply_replace_rules("尾音~~~~~~~~，全角～～～～～", rules) == "尾音~~~，全角～～～"
    assert len(compile_replace_rules(rules)) == 1


def test_invalid_replacement_template_does_not_break_other_rules() -> None:
    rules = [
        ReplaceRule(pattern="foo", replacement=r"\2"),
        ReplaceRule(pattern="bar", replacement="BAR"),
    ]

    assert apply_replace_rules("foo bar", rules) == "foo BAR"
