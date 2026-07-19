from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class DiagnosticSeverity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"

    @property
    def label(self) -> str:
        if self is DiagnosticSeverity.ERROR:
            return "严重"
        if self is DiagnosticSeverity.WARNING:
            return "警告"
        return "提示"


class DiagnosticCategory(str, Enum):
    CHAPTER = "chapter"
    DUPLICATE = "duplicate"
    RULE = "rule"

    @property
    def label(self) -> str:
        if self is DiagnosticCategory.CHAPTER:
            return "章节结构"
        if self is DiagnosticCategory.DUPLICATE:
            return "重复内容"
        return "规则体检"


@dataclass(slots=True)
class DiagnosticItem:
    category: DiagnosticCategory
    severity: DiagnosticSeverity
    title: str
    message: str
    suggestion: str = ""
    line_number: int | None = None
    related_lines: list[int] = field(default_factory=list)
    detail: str = ""
    suggested_rule_pattern: str = ""
    suggested_rule_description: str = ""
