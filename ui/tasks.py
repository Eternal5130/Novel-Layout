"""Background worker tasks for the main window.

Each task is a ``QRunnable`` executed on the window's ``QThreadPool`` so the
heavy scan / layout / diagnostic / AI work stays off the UI thread. Tasks
communicate back through their ``signals`` object and cooperate with
cancellation via an optional ``threading.Event``.
"""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Signal, Slot

from core.ai_regex_service import AiRegexService
from core.cancellation import OperationCancelled
from core.chapter_scan_service import ChapterScanService
from core.chapter_structure_diagnostic_service import ChapterStructureDiagnosticService
from core.duplicate_content_diagnostic_service import DuplicateContentDiagnosticService
from core.epub_reader import EpubReader
from core.layout_processor import LayoutProcessor
from core.noise_scan_service import NoiseScanService
from core.rule_diagnostic_service import RuleDiagnosticService
from core.txt_reader import TxtReader
from models.diagnostic_item import DiagnosticItem
from models.document_state import DocumentState
from models.processed_document import LayoutOptions
from models.review_item import DetectionItem
from models.rule_set import ScanRule


class ScanTaskSignals(QObject):
    finished = Signal(object, object)
    error = Signal(str)
    progress = Signal(int, int)


class ScanTask(QRunnable):
    def __init__(
        self,
        *,
        source_path: Path | None = None,
        document: DocumentState | None = None,
        detect_chapter: bool,
        detect_noise: bool,
        chapter_hints: list[DetectionItem] | None = None,
        chapter_rules: list[ScanRule] | None = None,
        noise_rules: list[ScanRule] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> None:
        super().__init__()
        self.source_path = source_path
        self.document = document
        self.detect_chapter = detect_chapter
        self.detect_noise = detect_noise
        self.chapter_hints = chapter_hints
        self.chapter_rules = chapter_rules
        self.noise_rules = noise_rules
        self.cancel_event = cancel_event
        self.signals = ScanTaskSignals()

    @Slot()
    def run(self) -> None:
        should_cancel = lambda: self.cancel_event is not None and self.cancel_event.is_set()
        progress_cb = self.signals.progress.emit
        try:
            document = self.document
            chapter_hints = self.chapter_hints
            if self.source_path is not None:
                if self.source_path.suffix.lower() == ".epub":
                    document, chapter_hints = EpubReader().read(
                        self.source_path,
                        progress_cb=progress_cb,
                        should_cancel=should_cancel,
                    )
                else:
                    document = TxtReader().read(self.source_path)
            if document is None:
                raise ValueError("没有可扫描的文档。")

            detections: list[DetectionItem] = []
            if self.detect_chapter:
                detections.extend(
                    ChapterScanService(self.chapter_rules).detect(
                        document,
                        hints=chapter_hints,
                        progress_cb=progress_cb,
                        should_cancel=should_cancel,
                    )
                )
            if self.detect_noise:
                detections.extend(
                    NoiseScanService(self.noise_rules).detect(
                        document,
                        progress_cb=progress_cb,
                        should_cancel=should_cancel,
                    )
                )

            detections.sort(key=lambda item: (item.line_number, item.kind.value, item.text.lower()))
            self.signals.finished.emit(document, detections)
        except OperationCancelled:
            return  # user cancelled; abandon silently
        except Exception as exc:  # pragma: no cover - worker path
            self.signals.error.emit(str(exc))


class LayoutTaskSignals(QObject):
    finished = Signal(object)
    error = Signal(str)
    progress = Signal(int, int)


class LayoutTask(QRunnable):
    def __init__(
        self,
        *,
        document: DocumentState,
        detections: list[DetectionItem],
        options: LayoutOptions,
        replace_rules: list | None = None,
        cancel_event: threading.Event | None = None,
    ) -> None:
        super().__init__()
        self.document = document
        self.detections = list(detections)
        self.options = options
        self.replace_rules = replace_rules
        self.cancel_event = cancel_event
        self.signals = LayoutTaskSignals()

    @Slot()
    def run(self) -> None:
        should_cancel = lambda: self.cancel_event is not None and self.cancel_event.is_set()
        try:
            processed_document = LayoutProcessor().apply(
                document=self.document,
                detections=self.detections,
                options=self.options,
                replace_rules=self.replace_rules,
                progress_cb=self.signals.progress.emit,
                should_cancel=should_cancel,
            )
            self.signals.finished.emit(processed_document)
        except OperationCancelled:
            return  # user cancelled; abandon silently
        except Exception as exc:  # pragma: no cover - worker path
            self.signals.error.emit(str(exc))


class AiRegexTaskSignals(QObject):
    finished = Signal(object)
    error = Signal(str)


class AiRegexTask(QRunnable):
    def __init__(
        self,
        *,
        document: DocumentState,
        settings,
        rule_type: str,
        selected_line_numbers: list[int],
        existing_rules: list,
        replacement_samples: list[tuple[str, str]] | None = None,
    ) -> None:
        super().__init__()
        self.document = document
        self.settings = settings
        self.rule_type = rule_type
        self.selected_line_numbers = selected_line_numbers
        self.existing_rules = existing_rules
        self.replacement_samples = replacement_samples or []
        self.signals = AiRegexTaskSignals()

    @Slot()
    def run(self) -> None:
        try:
            rules = AiRegexService(self.settings).generate_rules(
                rule_type=self.rule_type,
                document=self.document,
                selected_line_numbers=self.selected_line_numbers,
                existing_rules=self.existing_rules,
                replacement_samples=self.replacement_samples,
            )
            self.signals.finished.emit(rules)
        except Exception as exc:  # pragma: no cover - worker path
            self.signals.error.emit(str(exc))


class DiagnosticTaskSignals(QObject):
    finished = Signal(object)
    error = Signal(str)
    cancelled = Signal()


class DiagnosticTask(QRunnable):
    """Compute the three diagnostic groups off the UI thread.

    The diagnostics (esp. duplicate-content simhash) are O(n) heavy on large
    documents; running them on the main thread froze the UI. Detections are
    passed as a snapshot so concurrent status edits on the main thread don't
    race with the analysis.
    """

    def __init__(
        self,
        *,
        document: DocumentState,
        detections: list[DetectionItem],
        sections: list,
        rule_set,
        cancel_event: threading.Event | None = None,
        record_cache: dict[str, tuple[str, str, int] | None] | None = None,
    ) -> None:
        super().__init__()
        self.document = document
        self.detections = detections
        self.sections = sections
        self.rule_set = rule_set
        self.cancel_event = cancel_event
        self.record_cache = record_cache
        self.signals = DiagnosticTaskSignals()

    @Slot()
    def run(self) -> None:
        should_cancel = lambda: self.cancel_event is not None and self.cancel_event.is_set()
        try:
            items: list[DiagnosticItem] = []
            items.extend(
                RuleDiagnosticService().diagnose(
                    document=self.document,
                    detections=self.detections,
                    rule_set=self.rule_set,
                )
            )
            if should_cancel():
                return
            items.extend(
                ChapterStructureDiagnosticService().diagnose(
                    document=self.document,
                    detections=self.detections,
                    sections=self.sections,
                )
            )
            if should_cancel():
                return
            items.extend(
                DuplicateContentDiagnosticService().diagnose(
                    document=self.document,
                    detections=self.detections,
                    sections=self.sections,
                    should_cancel=should_cancel,
                    record_cache=self.record_cache,
                )
            )
            self.signals.finished.emit(items)
        except OperationCancelled:
            self.signals.cancelled.emit()  # superseded; let the window drop its ref
        except Exception as exc:  # pragma: no cover - worker path
            self.signals.error.emit(str(exc))
