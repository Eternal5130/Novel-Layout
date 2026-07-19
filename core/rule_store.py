from __future__ import annotations

import json

from core.app_paths import user_data_path
from models.rule_set import (
    NoiseAction,
    NoiseConfidence,
    ReplaceRule,
    RuleSet,
    ScanRule,
    coerce_noise_action,
    coerce_noise_confidence,
)

_RULES_PATH = user_data_path("rules.json")

_DEFAULT_CHAPTER_RULES: list[dict] = [
    {
        "kind": "regex",
        "pattern": r"(正文){0,1}第[零〇一二三四五六七八九十百千万a-zA-Z0-9]{1,7}[章节卷集部篇回].{0,40}",
        "enabled": True,
        "built_in": True,
        "description": "第X章/节/卷/集/部/篇/回（含“正文”前缀）",
    },
    {
        "kind": "regex",
        "pattern": r"^(\s*)(\d+)(\s*)$",
        "enabled": True,
        "built_in": True,
        "description": "纯数字行（章节编号）",
    },
    {
        "kind": "regex",
        "pattern": r"^[ 　\t]{0,4}\d{1,5}[:：,.， 、_—\-].{1,40}$",
        "enabled": True,
        "built_in": True,
        "description": "数字+分隔符+标题，如 12. 深渊、3：觉醒",
    },
    {
        "kind": "regex",
        "pattern": r"^[ 　\t]{0,4}(?:(?:(?:内容|文章)?简介|文案|前言|序章|楔子|正文(?!完|结)|终章|后记|尾声|番外|[卷章][\d零一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟]{1,8})[ 　]{0,4}.{0,40}|[零一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟]{1,8}章?[ 、_—\-].{1,40})$",
        "enabled": True,
        "built_in": True,
        "description": "关键词/卷章N/中文数字开头的标题（合并原序章楔子番外、正文+空格、卷N章N三类）",
    },
    {
        "kind": "regex",
        "pattern": r"^[ \t　]{0,4}(?:chapter|section|part|episode|no[.、]|ＰＡＲＴ)\s{0,4}\d{1,4}.{0,40}$",
        "enabled": True,
        "built_in": True,
        "description": "英文章节头：Chapter/Section/Part/Episode/No. + 数字",
    },
    {
        "kind": "regex",
        "pattern": r"^[ 　\t]{0,4}[（\(][零一二两三四五六七八九十百千万]{1,10}[）\)][ 、_—\-]?\s*.{0,30}$",
        "enabled": True,
        "built_in": True,
        "description": "括号标题类：（一）、(二)、（三）等",
    },
]

_DEFAULT_NOISE_RULES: list[dict] = [
    {
        "kind": "regex",
        "pattern": r"https?://",
        "enabled": True,
        "built_in": True,
        "description": "HTTP/HTTPS 网址",
    },
    {
        "kind": "regex",
        "pattern": r"\bwww\.",
        "enabled": True,
        "built_in": True,
        "description": "www. 开头网址",
    },
]

_DEFAULT_REPLACE_RULES: list[dict] = [
    # --- 重复符号压缩 ---
    {
        "pattern": r"([~～])\1{3,}",
        "replacement": r"\1\1\1",
        "enabled": False,
        "built_in": True,
        "description": "连续 4 个以上波浪号压缩为 3 个（默认关闭）",
    },
    # --- 分隔符修正 ---
    {
        "pattern": r"(?<![！？。…])---+(?![！？。…])",
        "replacement": "——",
        "enabled": True,
        "built_in": True,
        "description": "三个以上连字符 → 破折号",
    },
    {
        "pattern": r"(?<![！？。…])--(?![！？。…])",
        "replacement": "——",
        "enabled": True,
        "built_in": True,
        "description": "双连字符 -- → 破折号",
    },
    {
        "pattern": r"\.{6,}",
        "replacement": "……",
        "enabled": True,
        "built_in": True,
        "description": "六个以上英文点 → 省略号",
    },
    {
        "pattern": r"\.{3,5}",
        "replacement": "……",
        "enabled": True,
        "built_in": True,
        "description": "三到五个英文点 → 省略号",
    },
    {
        "pattern": r"…{3,}",
        "replacement": "……",
        "enabled": True,
        "built_in": True,
        "description": "三个以上省略号字符 → 标准双省略号",
    },
    # --- 引号修正 ---
    {
        "pattern": r'"([^"]*?)"',
        "replacement": "\u201c\\1\u201d",
        "enabled": False,
        "built_in": True,
        "description": '直双引号 \"...\" → 中文弯引号 \u201c...\u201d（默认关闭，需确认文本引号配对正确）',
    },
    {
        "pattern": r"'([^']*?)'",
        "replacement": "\u2018\\1\u2019",
        "enabled": False,
        "built_in": True,
        "description": "直单引号 '...' → 中文弯引号 \u2018...\u2019（默认关闭）",
    },
]


def _rule_from_dict(d: dict) -> ScanRule:
    return ScanRule(
        kind=d.get("kind", "regex"),
        pattern=d.get("pattern", ""),
        enabled=d.get("enabled", True),
        built_in=d.get("built_in", False),
        description=d.get("description", ""),
        confidence=d.get("confidence", NoiseConfidence.MEDIUM.value),
        action=d.get("action", NoiseAction.REMOVE_LINE.value),
    )


def _rule_to_dict(rule: ScanRule, *, include_noise_settings: bool = False) -> dict:
    data = {
        "kind": rule.kind,
        "pattern": rule.pattern,
        "enabled": rule.enabled,
        "built_in": rule.built_in,
        "description": rule.description,
    }
    if include_noise_settings:
        data["confidence"] = coerce_noise_confidence(rule.confidence).value
        data["action"] = coerce_noise_action(rule.action).value
    return data


def _replace_rule_from_dict(d: dict) -> ReplaceRule:
    return ReplaceRule(
        pattern=d.get("pattern", ""),
        replacement=d.get("replacement", ""),
        enabled=d.get("enabled", True),
        built_in=d.get("built_in", False),
        description=d.get("description", ""),
    )


def _replace_rule_to_dict(rule: ReplaceRule) -> dict:
    return {
        "pattern": rule.pattern,
        "replacement": rule.replacement,
        "enabled": rule.enabled,
        "built_in": rule.built_in,
        "description": rule.description,
    }


def _default_rule_set() -> RuleSet:
    return RuleSet(
        chapter_rules=[_rule_from_dict(d) for d in _DEFAULT_CHAPTER_RULES],
        noise_rules=[_rule_from_dict(d) for d in _DEFAULT_NOISE_RULES],
        replace_rules=[_replace_rule_from_dict(d) for d in _DEFAULT_REPLACE_RULES],
    )


class RuleStore:
    def load(self) -> RuleSet:
        if not _RULES_PATH.exists():
            return _default_rule_set()
        try:
            data = json.loads(_RULES_PATH.read_text(encoding="utf-8"))
            replace_rules_data = data.get("replace_rules")
            if replace_rules_data is None:
                # Existing rules.json without replace_rules: seed with defaults
                replace_rules = [_replace_rule_from_dict(d) for d in _DEFAULT_REPLACE_RULES]
            else:
                replace_rules = [_replace_rule_from_dict(d) for d in replace_rules_data]
            return RuleSet(
                chapter_rules=[_rule_from_dict(d) for d in data.get("chapter_rules", [])],
                noise_rules=[_rule_from_dict(d) for d in data.get("noise_rules", [])],
                replace_rules=replace_rules,
            )
        except Exception:
            return _default_rule_set()

    def save(self, rule_set: RuleSet) -> None:
        data = {
            "chapter_rules": [_rule_to_dict(r) for r in rule_set.chapter_rules],
            "noise_rules": [_rule_to_dict(r, include_noise_settings=True) for r in rule_set.noise_rules],
            "replace_rules": [_replace_rule_to_dict(r) for r in rule_set.replace_rules],
        }
        _RULES_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
