from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class NoiseConfidence(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"

    @property
    def label(self) -> str:
        if self is NoiseConfidence.HIGH:
            return "高"
        if self is NoiseConfidence.LOW:
            return "低"
        return "中"


class NoiseAction(str, Enum):
    REMOVE_LINE = "remove_line"
    REMOVE_MATCH = "remove_match"

    @property
    def label(self) -> str:
        if self is NoiseAction.REMOVE_MATCH:
            return "删除命中片段"
        return "删除整行"


def coerce_noise_confidence(value) -> NoiseConfidence:
    try:
        return NoiseConfidence(value)
    except (TypeError, ValueError):
        return NoiseConfidence.MEDIUM


def coerce_noise_action(value) -> NoiseAction:
    try:
        return NoiseAction(value)
    except (TypeError, ValueError):
        return NoiseAction.REMOVE_LINE


@dataclass(slots=True)
class ScanRule:
    kind: str  # "regex" | "keyword"
    pattern: str
    enabled: bool = True
    built_in: bool = False
    description: str = ""
    confidence: NoiseConfidence = NoiseConfidence.MEDIUM
    action: NoiseAction = NoiseAction.REMOVE_LINE

    def __post_init__(self) -> None:
        self.confidence = coerce_noise_confidence(self.confidence)
        self.action = coerce_noise_action(self.action)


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
