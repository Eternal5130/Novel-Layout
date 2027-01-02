from __future__ import annotations

import re

CN_DIGIT_MAP: dict[str, int] = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
    "百": 100,
    "千": 1000,
    "万": 10000,
    # 大写数字
    "壹": 1,
    "贰": 2,
    "叁": 3,
    "肆": 4,
    "伍": 5,
    "陆": 6,
    "柒": 7,
    "捌": 8,
    "玖": 9,
    "拾": 10,
    "佰": 100,
    "仟": 1000,
}

CN_NUM_RE = re.compile(r"[零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟]+")


def cn2int(raw: str, *, allow_zero: bool = False) -> int | None:
    """Convert a Chinese numeral string to an integer.

    Handles both positional strings (e.g. ``二零二四`` → ``2024``) and standard
    place-value forms (e.g. ``十一`` → ``11``, ``一百零五`` → ``105``).
    Returns ``None`` when the string contains unknown characters or resolves to
    zero while ``allow_zero`` is False.
    """
    if not raw:
        return None
    if raw.isdecimal():
        value = int(raw)
        return value if (value > 0 or allow_zero) else None
    if not all(ch in CN_DIGIT_MAP for ch in raw):
        return None

    total = 0
    section = 0
    number = 0
    for ch in raw:
        value = CN_DIGIT_MAP[ch]
        if value < 10:
            number = number * 10 + value
        elif value == 10000:
            section += number
            if section == 0:
                section = 1
            total += section * value
            section = 0
            number = 0
        else:
            if number == 0:
                number = 1
            section += number * value
            number = 0
    total += section + number
    if total == 0:
        return 0 if allow_zero else None
    return total


def replace_cn_numerals(text: str, *, allow_zero: bool = False) -> str:
    """Replace embedded Chinese numeral runs with their Arabic equivalents."""

    def _replace(match: re.Match) -> str:
        converted = cn2int(match.group(0), allow_zero=allow_zero)
        return str(converted) if converted is not None else match.group(0)

    return CN_NUM_RE.sub(_replace, text)
