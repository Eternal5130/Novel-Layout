from __future__ import annotations

import pytest

from core.punctuation import to_fullwidth_punctuation


@pytest.mark.parametrize(("source", "expected"), [
    ("你好, 世界; 真的: 是吗? 是的! (中文)", "你好，世界；真的：是吗？是的！（中文）"),
    ('他说: "你好!" 她说: \'再见.\'', '他说：“你好！”她说：‘再见。’'),
    ('他说"还没说完', '他说"还没说完'),
    ("她说'don't'，他答'it's fine'", "她说'don't'，他答'it's fine'"),
    ("数字1,000与3.14，链接http://example.com/a?x=1&y=2", "数字1,000与3.14，链接http://example.com/a?x=1&y=2"),
    ("句末.省略...文件.txt", "句末。省略...文件.txt"),
    ('English: "Hello, world!" (test)', 'English: "Hello, world!" (test)'),
    ("中文， 空格。 English words", "中文，空格。 English words"),
    ("", ""),
], ids=["simple", "quotes", "unbalanced", "apostrophes", "ascii-tokens", "dots", "english", "spaces", "empty"])
def test_fullwidth_punctuation_is_context_aware(source, expected) -> None:
    assert to_fullwidth_punctuation(source) == expected
    assert to_fullwidth_punctuation(expected) == expected
