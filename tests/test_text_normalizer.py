from __future__ import annotations

import pytest

from core.text_normalizer import (
    apply_replace_rules,
    compile_replace_rules,
    normalize_for_noise_scan,
    normalize_for_noise_scan_with_map,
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


@pytest.mark.parametrize(("source", "expected"), [
    ("欸？我？怎么会是我？", "欸？我？怎么会是我？"),
    ("中文，句号。冒号：感叹！括号（示例）", "中文，句号。冒号：感叹！括号（示例）"),
    ("ｈｔｔｐ：／／ｅｘａｍｐｌｅ．ｃｏｍ／ａ？ｘ＝１", "http://example.com/a?x=1"),
    ("ＡＢＣ１２３，中文！", "ABC123，中文！"),
    ("\ue000中文，\ue001句尾！", "\ue000中文，\ue001句尾！"),
    ("e\u0301，中文，ｶﾞ", "é，中文，ガ"),
    ("中文，" * 12000, "中文，" * 12000),
], ids=["questions", "punctuation", "url", "mixed", "private-use", "composing", "long"])
def test_nfkc_preserves_chinese_punctuation_without_corrupting_unicode(source, expected) -> None:
    assert normalize_line(source, remove_cjk_spaces=False) == expected


@pytest.mark.parametrize("source", [
    "＊＊＊", "＊*＊", "＝＝＝", "～～～", "中文！！！", "中文？！？？", "你好！！再见", "中文＊＊＊后文",
])
def test_nfkc_preserves_punctuation_runs_and_scene_dividers(source) -> None:
    assert normalize_line(source, remove_cjk_spaces=False) == source


def test_nfkc_normalizes_mixed_width_url_punctuation_as_a_complete_run() -> None:
    assert normalize_line("ｈｔｔｐ：/／ｅｘａｍｐｌｅ．ｃｏｍ／ａ？ｘ＝１") == "http://example.com/a?x=1"


def test_normalize_for_noise_scan_folds_obfuscation_and_maps_spans() -> None:
    assert normalize_for_noise_scan("Qq裙⁷⁵⨀⑨⑤4三零") == "Qq裙75⨀954三零"
    assert normalize_for_noise_scan("加Q q 君羊 ❶❷③4五六⑦") == "加Q q 君羊 1234五六7"
    assert normalize_for_noise_scan("⓿⓺⓾") == "0610"
    assert normalize_for_noise_scan("ｈｔｔｐ：／／example.com/path") == "http://example.com/path"

    raw = "她继续往前走（笔\u200b趣\u200b阁最快更新）没有回头。"
    norm, spans = normalize_for_noise_scan_with_map(raw)
    assert norm == "她继续往前走（笔趣阁最快更新）没有回头。"
    start = norm.index("（")
    end = norm.index("）") + 1
    assert raw[spans[start][0]:spans[end - 1][1]] == "（笔\u200b趣\u200b阁最快更新）"

    html_raw = "一&#160;秒&#160;记&#160;住"
    html_norm, html_spans = normalize_for_noise_scan_with_map(html_raw)
    assert html_norm == "一秒记住"
    assert html_raw[html_spans[0][0]:html_spans[-1][1]] == html_raw

    unknown_raw = "a&notanentity;b"
    unknown_norm, unknown_spans = normalize_for_noise_scan_with_map(unknown_raw)
    assert unknown_norm == unknown_raw
    assert unknown_spans == [(i, i + 1) for i in range(len(unknown_raw))]
