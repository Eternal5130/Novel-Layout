from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class DetectionKind(str, Enum):
    CHAPTER = "chapter"
    NOISE = "noise"

    @property
    def label(self) -> str:
        if self is DetectionKind.CHAPTER:
            return "章节"
        return "冗余"


class DetectionStatus(str, Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    IGNORED = "ignored"

    @property
    def label(self) -> str:
        if self is DetectionStatus.PENDING:
            return "待处理"
        if self is DetectionStatus.CONFIRMED:
            return "已确认"
        return "已忽略"


@dataclass(slots=True)
class DetectionItem:
    kind: DetectionKind
    line_number: int
    text: str
    reason: str
    status: DetectionStatus = DetectionStatus.PENDING
    rule_index: int | None = None
    rule_kind: str = ""
    rule_pattern: str = ""
    rule_description: str = ""
    matched_text: str = ""
