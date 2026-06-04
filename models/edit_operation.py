from __future__ import annotations

from dataclasses import dataclass, field

from models.document_state import DocumentState
from models.review_item import DetectionItem


@dataclass(slots=True)
class EditOperation:
    description: str
    document: DocumentState
    focus_line: int
    detections: list[DetectionItem] = field(default_factory=list)
