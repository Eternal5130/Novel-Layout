from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class ScanRule:
    kind: str  # "regex" | "keyword"
    pattern: str
    enabled: bool = True
    built_in: bool = False
    description: str = ""


@dataclass(slots=True)
class ReplaceRule:
    pattern: str       # regex pattern
    replacement: str   # replacement string (supports backreferences)
    enabled: bool = True
    built_in: bool = False
    description: str = ""


@dataclass(slots=True)
class RuleSet:
    chapter_rules: list[ScanRule] = field(default_factory=list)
    noise_rules: list[ScanRule] = field(default_factory=list)
    replace_rules: list[ReplaceRule] = field(default_factory=list)
