from __future__ import annotations

import json
from pathlib import Path

from models.rule_set import ReplaceRule, RuleSet, ScanRule

def _rules_path() -> Path:
    """Return writable path for rules.json.

    When frozen by PyInstaller, __file__ points inside a read-only temp dir,
    so we persist user rules under %APPDATA%/小说排版助手/ instead.
    """
    import sys
    if getattr(sys, 'frozen', False):
        base = Path.home() / 'AppData' / 'Roaming' / '小说排版助手'
        base.mkdir(parents=True, exist_ok=True)
        return base / 'rules.json'
    return Path(__file__).resolve().parent.parent / 'rules.json'

_RULES_PATH = _rules_path()

_DEFAULT_CHAPTER_RULES: list[dict] = [
    {
        "kind": "regex",
        "pattern": r"(正文){0,1}第[零〇一二三四五六七八九十百千万a-zA-Z0-9]{1,7}[章节卷集部篇回].{0,40}",
        "enabled": True,
        "built_in": True,
        "description": "默认规则",
    },
]

_DEFAULT_NOISE_RULES: list[dict] = [
    {
        "kind": "regex",
        "pattern": r"\bwww\.",
        "enabled": True,
        "built_in": True,
        "description": "www. 开头网址",
    },
]

_DEFAULT_REPLACE_RULES: list[dict] = [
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
    )


def _rule_to_dict(rule: ScanRule) -> dict:
    return {
        "kind": rule.kind,
        "pattern": rule.pattern,
        "enabled": rule.enabled,
        "built_in": rule.built_in,
        "description": rule.description,
    }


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
            "noise_rules": [_rule_to_dict(r) for r in rule_set.noise_rules],
            "replace_rules": [_replace_rule_to_dict(r) for r in rule_set.replace_rules],
        }
        _RULES_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
