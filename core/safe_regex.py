from __future__ import annotations

import re
from re import _parser as sre_parse


MAX_PATTERN_LENGTH = 500
MAX_REPEAT_COUNT = 10_000


class RegexSafetyError(ValueError):
    """Raised when a user-provided pattern is unsafe or cannot be compiled."""


def validate_pattern(pattern: str) -> str | None:
    """Return a user-facing safety problem, or ``None`` when the pattern is safe.

    Python's standard ``re`` engine has no execution timeout. User and AI rules
    therefore use a deliberately conservative subset that rejects the main
    catastrophic-backtracking shapes before they reach the engine.
    """
    if not pattern:
        return "正则不能为空"
    if len(pattern) > MAX_PATTERN_LENGTH:
        return f"正则过长（最多 {MAX_PATTERN_LENGTH} 个字符）"

    try:
        parsed = sre_parse.parse(pattern)
    except re.error as exc:
        return f"正则编译失败：{exc}"

    problem = _validate_tokens(parsed, inside_unbounded_repeat=False)
    return problem


def compile_pattern(pattern: str, flags: int = 0) -> re.Pattern:
    problem = validate_pattern(pattern)
    if problem is not None:
        raise RegexSafetyError(problem)
    try:
        return re.compile(pattern, flags)
    except re.error as exc:
        raise RegexSafetyError(f"正则编译失败：{exc}") from exc


def compile_keyword(keyword: str, flags: int = 0) -> re.Pattern:
    if not keyword:
        raise RegexSafetyError("关键词不能为空")
    if len(keyword) > MAX_PATTERN_LENGTH:
        raise RegexSafetyError(f"关键词过长（最多 {MAX_PATTERN_LENGTH} 个字符）")
    return re.compile(re.escape(keyword), flags)


def _validate_tokens(tokens, *, inside_unbounded_repeat: bool) -> str | None:
    for op, value in tokens:
        if op in (sre_parse.MAX_REPEAT, sre_parse.MIN_REPEAT, sre_parse.POSSESSIVE_REPEAT):
            min_repeat, max_repeat, child = value
            if inside_unbounded_repeat:
                return "不允许嵌套量词，以避免正则回溯卡死"
            if max_repeat != sre_parse.MAXREPEAT and max_repeat > MAX_REPEAT_COUNT:
                return f"量词上限过大（最多 {MAX_REPEAT_COUNT} 次）"
            is_unbounded = max_repeat == sre_parse.MAXREPEAT
            if is_unbounded and _contains_branch(child):
                return "不允许对包含分支的分组使用量词，以避免正则回溯卡死"
            problem = _validate_tokens(
                child,
                inside_unbounded_repeat=is_unbounded,
            )
            if problem is not None:
                return problem
            continue

        if op is sre_parse.SUBPATTERN:
            problem = _validate_tokens(
                value[-1],
                inside_unbounded_repeat=inside_unbounded_repeat,
            )
            if problem is not None:
                return problem
        elif op is sre_parse.BRANCH:
            for branch in value[1]:
                problem = _validate_tokens(
                    branch,
                    inside_unbounded_repeat=inside_unbounded_repeat,
                )
                if problem is not None:
                    return problem
        elif op in (sre_parse.ASSERT, sre_parse.ASSERT_NOT):
            problem = _validate_tokens(
                value[1],
                inside_unbounded_repeat=inside_unbounded_repeat,
            )
            if problem is not None:
                return problem
    return None


def _contains_branch(tokens) -> bool:
    for op, value in tokens:
        if op is sre_parse.BRANCH:
            return True
        if op is sre_parse.SUBPATTERN and _contains_branch(value[-1]):
            return True
        if op in (sre_parse.ASSERT, sre_parse.ASSERT_NOT) and _contains_branch(value[1]):
            return True
    return False
