from __future__ import annotations

import difflib
import threading
from collections import defaultdict, deque
from dataclasses import replace
from html import escape
from pathlib import Path

from PySide6.QtCore import (
    QByteArray,
    QEvent,
    QItemSelectionModel,
    QModelIndex,
    QObject,
    QRunnable,
    QThreadPool,
    QTimer,
    Qt,
    Signal,
    Slot,
)
from PySide6.QtGui import QAction, QFont, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QProgressDialog,
    QPushButton,
    QSplitter,
    QStatusBar,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from core.chapter_dedup_service import annotate_duplicates
from core.chapter_scan_service import ChapterScanService
from core.chapter_structure_diagnostic_service import ChapterStructureDiagnosticService
from core.duplicate_content_diagnostic_service import DuplicateContentDiagnosticService
from core.editor_service import ChapterSection, EditorService
from core.epub_reader import EpubReader
from core.layout_processor import LayoutProcessor
from core.noise_scan_service import NoiseScanService
from core.ai_regex_service import AiRegexService
from core.cancellation import OperationCancelled
from core.rule_diagnostic_service import RuleDiagnosticService
from core.rule_store import RuleStore
from core.settings_store import SettingsStore
from core.shortcut_store import ShortcutStore
from core.txt_reader import TxtReader
from core.view_store import ViewStore, clamp_preview_scale
from models.diagnostic_item import DiagnosticCategory, DiagnosticItem, DiagnosticSeverity
from models.rule_set import ReplaceRule, RuleSet, ScanRule
from models.document_state import DocumentState
from models.edit_operation import EditOperation
from models.processed_document import LayoutOptions, ProcessedDocument
from models.review_item import DetectionItem, DetectionKind, DetectionStatus
from ui import tokens
from ui.detection_table_model import DetectionFilterProxyModel, DetectionTableModel, DetectionTableDelegate
from ui.error_dialog import show_scrollable_error
from ui.preview_list import (
    PreviewBadge,
    PreviewListDelegate,
    PreviewListModel,
    PreviewListView,
    PreviewRow,
)
from ui.ai_settings_dialog import AiSettingsDialog
from ui.shortcut_settings_dialog import ShortcutSettingsDialog
from ui.ai_regex_review_dialog import AiRegexReviewDialog
from ui.chapter_edit_dialog import ChapterEditDialog
from ui.rule_manager_dialog import RuleManagerDialog


SOURCE_PREVIEW_WINDOW = 220
EDITOR_CONTEXT_WINDOW = 21
# Hard cap on how many source lines the preview renders at once. A chapter section
# is normally shown in full, but an unchaptered / huge section would otherwise build
# tens of thousands of preview rows and freeze the UI, so we window oversized sections.
_MAX_PREVIEW_LINES = 2000

_META_LABEL_STYLE = f"""
    QLabel {{
        padding: 8px 14px;
        border: none;
        border-left: 3px solid {tokens.BORDER_DASHED};
        border-radius: 4px;
        background: {tokens.BG_ALT_ROW};
        color: {tokens.TEXT_SECONDARY};
        font-size: 12px;
    }}
"""

_PREVIEW_LIST_STYLE = f"""
    QListView {{
        background: {tokens.BG_SURFACE};
        border: 1px solid {tokens.BORDER_LIGHT};
        border-radius: 8px;
        outline: none;
        padding: 6px 0;
    }}
    QListView::item {{
        border: none;
        padding: 0;
        margin: 0;
    }}
    QScrollBar:vertical {{
        width: 6px;
        background: transparent;
        margin: 4px 0;
    }}
    QScrollBar::handle:vertical {{
        background: {tokens.BORDER_MID};
        border-radius: 3px;
        min-height: 24px;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0;
    }}
"""

_FILTER_COMBO_STYLE = f"""
    QComboBox {{
        background: {tokens.BG_WHITE};
        color: {tokens.TEXT_PRIMARY};
        border: 1px solid {tokens.BORDER_LIGHT};
        border-radius: 6px;
        padding: 4px 10px;
        font-size: 12px;
    }}
    QComboBox:hover {{
        border-color: {tokens.BORDER_HOVER};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 20px;
    }}
    QComboBox QAbstractItemView {{
        background: {tokens.BG_WHITE};
        border: 1px solid {tokens.BORDER_LIGHT};
        selection-background-color: {tokens.BG_SELECTED};
        selection-color: {tokens.TEXT_PRIMARY};
        outline: none;
    }}
"""

_DETECTION_TABLE_STYLE = f"""
    QTableView {{
        background: {tokens.BG_WHITE};
        alternate-background-color: {tokens.BG_ALT_ROW};
        color: {tokens.TEXT_PRIMARY};
        border: 1px solid {tokens.BORDER_LIGHT};
        border-radius: 8px;
        gridline-color: transparent;
        selection-background-color: {tokens.BG_SELECTED};
        selection-color: {tokens.TEXT_PRIMARY};
        outline: none;
    }}
    QTableView::item {{
        padding: 5px 10px;
        border: none;
        border-bottom: 1px solid {tokens.BORDER_MID};
    }}
    QTableView::item:hover {{
        background: {tokens.BG_HOVER};
        color: {tokens.TEXT_PRIMARY};
    }}
    QTableView::item:selected {{
        background: {tokens.BG_SELECTED};
        color: {tokens.TEXT_PRIMARY};
    }}
    QTableView::item:selected:hover {{
        background: {tokens.BG_SELECTED_HOVER};
        color: {tokens.TEXT_PRIMARY};
    }}
    QHeaderView::section {{
        background: {tokens.BG_SURFACE};
        color: {tokens.TEXT_SECONDARY};
        border: none;
        border-bottom: 2px solid {tokens.BORDER_LIGHT};
        padding: 7px 10px;
        font-weight: 700;
        font-size: 12px;
        letter-spacing: 0.3px;
    }}
    QScrollBar:vertical {{
        width: 6px;
        background: transparent;
        margin: 4px 0;
    }}
    QScrollBar::handle:vertical {{
        background: {tokens.BORDER_MID};
        border-radius: 3px;
        min-height: 24px;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0;
    }}
"""

def _build_result_html_css(scale: float = 1.0) -> str:
    body_pt = round(14 * scale)
    meta_pt = round(12 * scale)
    line_no_pt = round(12 * scale)
    badge_pt = round(11 * scale)
    return f"""
    body {{
        font-family: 'Segoe UI', 'Microsoft YaHei UI', sans-serif;
        background: {tokens.BG_SURFACE};
        color: #1e293b;
        padding: 12px 14px;
        margin: 0;
        font-size: {body_pt}px;
        line-height: 1.6;
    }}
    .meta {{
        margin: 0 0 12px 0;
        padding: 8px 14px;
        border: none;
        border-left: 3px solid {tokens.BORDER_DASHED};
        border-radius: 4px;
        background: {tokens.BG_ALT_ROW};
        color: {tokens.TEXT_SECONDARY};
        font-size: {meta_pt}px;
    }}
    .line {{
        margin: 0 0 6px 0;
    }}
    .line-link {{
        display: block;
        width: 100%;
        box-sizing: border-box;
        padding: 7px 12px;
        border: 1px solid {tokens.BORDER_LIGHT};
        border-radius: 6px;
        background: {tokens.BG_WHITE};
        white-space: pre-wrap;
        color: inherit;
        text-decoration: none;
        cursor: pointer;
        transition: border-color 0.15s;
    }}
    .line-link:hover {{
        border-color: {tokens.BORDER_HOVER};
        background: {tokens.BG_HOVER};
    }}
    .line-number {{
        display: inline-block;
        width: 52px;
        color: {tokens.TEXT_MUTED};
        font-size: {line_no_pt}px;
        user-select: none;
    }}
    .badge {{
        display: inline-block;
        margin-right: 8px;
        padding: 1px 8px;
        border-radius: 999px;
        font-size: {badge_pt}px;
        font-weight: 700;
    }}
    .chapter-line {{
        background: {tokens.LINE_CHAPTER_BG};
        border-left: 4px solid {tokens.LINE_CHAPTER_ACCENT};
    }}
    .active-edit-line {{
        box-shadow: 0 0 0 2px {tokens.LINE_ACTIVE_EDIT_ACCENT} inset;
        background: {tokens.LINE_ACTIVE_EDIT_BG};
        border-color: {tokens.LINE_ACTIVE_EDIT_BORDER};
        border-left: 4px solid {tokens.LINE_ACTIVE_EDIT_ACCENT};
    }}
    .pending-line {{
        background: {tokens.LINE_PENDING_BG};
        border-left: 4px solid {tokens.LINE_PENDING_ACCENT};
    }}
    .confirmed-line {{
        background: {tokens.LINE_CONFIRMED_BG};
        border-left: 4px solid {tokens.LINE_CONFIRMED_ACCENT};
    }}
    .ignored-line {{
        background: {tokens.LINE_IGNORED_BG};
        border-left: 4px solid {tokens.LINE_IGNORED_ACCENT};
    }}
    .chapter-badge {{
        background: {tokens.BADGE_CHAPTER_BG};
        color: {tokens.BADGE_CHAPTER_FG};
    }}
    .status-pending {{
        background: {tokens.BADGE_PENDING_BG};
        color: {tokens.BADGE_PENDING_FG};
    }}
    .status-confirmed {{
        background: {tokens.BADGE_CONFIRMED_BG};
        color: {tokens.BADGE_CONFIRMED_FG};
    }}
    .status-ignored {{
        background: {tokens.BADGE_IGNORED_BG};
        color: {tokens.BADGE_IGNORED_FG};
    }}
    .diff-row {{
        padding: 4px 10px;
        margin: 0 0 3px 0;
        border-radius: 4px;
        white-space: pre-wrap;
    }}
    .diff-add {{
        background: #e7f7ec;
        border-left: 4px solid #2ea043;
    }}
    .diff-del {{
        background: #fdecec;
        border-left: 4px solid #d1242f;
        color: #82071e;
    }}
    .diff-ctx {{
        background: {tokens.BG_WHITE};
        border-left: 4px solid {tokens.BORDER_LIGHT};
        color: {tokens.TEXT_SECONDARY};
    }}
    .diff-prefix {{
        display: inline-block;
        width: 14px;
        font-weight: 700;
        color: {tokens.TEXT_MUTED};
        user-select: none;
    }}
"""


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
            if self.source_path is not None:
                document = TxtReader().read(self.source_path)
            if document is None:
                raise ValueError("没有可扫描的文档。")

            detections: list[DetectionItem] = []
            if self.detect_chapter:
                detections.extend(
                    ChapterScanService(self.chapter_rules).detect(
                        document,
                        hints=self.chapter_hints,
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


class AppWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("小说排版助手")
        self.resize(1380, 880)
        self.setWindowTitle("小说排版助手")

        self.thread_pool = QThreadPool(self)
        self.editor_service = EditorService()
        self.rule_diagnostic_service = RuleDiagnosticService()
        self.chapter_diagnostic_service = ChapterStructureDiagnosticService()
        self.duplicate_diagnostic_service = DuplicateContentDiagnosticService()
        self.rule_store = RuleStore()
        self.rule_set = self.rule_store.load()
        self.settings_store = SettingsStore()
        self.ai_settings = self.settings_store.load()
        self.shortcut_store = ShortcutStore()
        self.shortcut_settings = self.shortcut_store.load()
        self.view_store = ViewStore()
        # Preview zoom: a single scale factor driven by Ctrl+wheel, applied to the
        # source preview list font and the result / diagnostic HTML, persisted across
        # launches. Must be set before _build_ui, since placeholder renders read it.
        self.preview_scale = self.view_store.load_preview_scale()
        self._preview_base_pt = 0.0
        self._last_result_html_body = ""
        self._last_diag_html_body = ""
        self._preview_scale_save_timer = QTimer(self)
        self._preview_scale_save_timer.setSingleShot(True)
        self._preview_scale_save_timer.setInterval(500)
        self._preview_scale_save_timer.timeout.connect(self._persist_preview_scale)
        self._ai_progress: QProgressDialog | None = None
        self._pending_ai_regex_lines: list[int] = []
        self._pending_ai_rule_type = "noise"
        self._pending_ai_replacement_samples: list[tuple[str, str]] = []
        self.ai_regex_samples: dict[int, str] = {}

        self.document_state = DocumentState.empty()
        self.detections: list[DetectionItem] = []
        self.detections_by_line: dict[int, list[DetectionItem]] = defaultdict(list)
        self.chapter_sections: list[ChapterSection] = []
        self.diagnostic_items: list[DiagnosticItem] = []
        self.chapter_titles_for_output: set[str] = set()
        self.chapter_count = 0
        self.noise_count = 0
        self.pending_count = 0
        self.undo_stack: list[EditOperation] = []
        self.redo_stack: list[EditOperation] = []
        self.current_paragraph_line: int | None = None

        self.processed_document: ProcessedDocument | None = None
        self.source_focus_line = 1
        self.result_focus_source_line = 1
        self.pending_scan_focus_line = 1
        self.source_preview_range: tuple[int, int] | None = None
        # Full-text search over the source body (matched line numbers + cursor).
        self._search_query = ""
        self._search_matches: list[int] = []
        self._search_index = 0
        self._busy = False
        self._active_tasks: list[QRunnable] = []
        # Monotonic token identifying the in-flight cancellable task. Cancelling
        # or starting a new task bumps it; a task's queued result is honoured only
        # while the token still matches, so abandoned results are silently dropped.
        self._task_generation = 0
        # Cooperative-cancel flag for the in-flight scan / layout worker. Set by
        # _request_cancel so the worker loop stops doing CPU work, not just drops
        # its result.
        self._current_cancel_event: threading.Event | None = None
        # Diagnostics run on a background task; this token drops superseded results
        # and the paired cancel event stops an outdated analysis promptly.
        self._diag_generation = 0
        self._diag_cancel_event: threading.Event | None = None
        # Keep Python refs to in-flight diagnostic tasks until they signal completion,
        # otherwise the QRunnable is GC'd before the pool thread starts it.
        self._diag_tasks: list[QRunnable] = []
        # Duplicate-content diagnostics are computed lazily (only when the 诊断 tab
        # is viewed) and never on the import/edit hot paths. ``_diagnostics_stale``
        # marks that the document changed since the last analysis; the per-paragraph
        # cache lets a re-run after an edit reuse digests/simhashes for every
        # unchanged line, so only the edited paragraph is re-hashed.
        self._diagnostics_stale = True
        self._dup_record_cache: dict[str, tuple[str, str, int] | None] = {}
        self._diag_debounce_timer = QTimer(self)
        self._diag_debounce_timer.setSingleShot(True)
        self._diag_debounce_timer.setInterval(400)
        self._diag_debounce_timer.timeout.connect(self._run_diagnostics_if_visible)

        self._build_ui()
        self._capture_preview_base_font()
        self._install_preview_zoom_filters()
        self._init_empty_document()
        self._apply_preview_font()
        self._apply_options(self.view_store.get_options() or {})
        self._restore_window_state()
        self._sync_enabled_states()

    def _build_ui(self) -> None:
        self._build_toolbar()
        self._build_status_bar()

        root = QWidget(self)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

        summary_layout = QHBoxLayout()
        self.file_label = QLabel("当前文件：未打开")
        self.encoding_label = QLabel("编码：UTF-8")
        self.summary_label = QLabel("准备就绪")
        self.summary_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        summary_layout.addWidget(self.file_label)
        summary_layout.addStretch(1)
        summary_layout.addWidget(self.encoding_label)
        summary_layout.addWidget(self.summary_label)
        layout.addLayout(summary_layout)

        self.main_splitter = QSplitter(Qt.Horizontal, self)
        self.main_splitter.addWidget(self._build_chapter_panel())
        self.main_splitter.addWidget(self._build_preview_panel())
        self.main_splitter.addWidget(self._build_actions_panel())
        self.main_splitter.setSizes([280, 760, 380])
        layout.addWidget(self.main_splitter, 1)

        self.setCentralWidget(root)
        self.setAcceptDrops(True)
        self._register_shortcuts()

    def _register_shortcuts(self) -> None:
        # Map each customizable action id to the QAction it drives. Toolbar
        # actions show the shortcut hint in their tooltip via _apply_shortcuts.
        self._shortcut_actions = {
            "open": self.open_action,
            "scan": self.scan_action,
            "apply": self.apply_action,
            "export": self.export_action,
            "rules": self.rules_action,
        }

        # Undo / redo are window-wide so they work regardless of focus.
        self._undo_shortcut = QShortcut(QKeySequence(), self)
        self._undo_shortcut.activated.connect(self.undo_last_edit)
        self._redo_shortcut = QShortcut(QKeySequence(), self)
        self._redo_shortcut.activated.connect(self.redo_last_edit)

        # Review-table shortcuts are scoped to the detection table so they don't
        # fire while the user is typing in a text field elsewhere.
        self._confirm_shortcut = QShortcut(QKeySequence(), self.detection_table)
        self._confirm_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self._confirm_shortcut.activated.connect(self.confirm_selected_detection)
        self._ignore_shortcut = QShortcut(QKeySequence(), self.detection_table)
        self._ignore_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self._ignore_shortcut.activated.connect(self.ignore_selected_detection)
        self._reset_shortcut = QShortcut(QKeySequence(), self.detection_table)
        self._reset_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self._reset_shortcut.activated.connect(self.reset_selected_detection)

        self._apply_shortcuts()

    def _apply_shortcuts(self) -> None:
        """Push the current shortcut_settings onto every action / QShortcut."""
        for action_id, action in self._shortcut_actions.items():
            seq = QKeySequence(self.shortcut_settings.get(action_id))
            action.setShortcut(seq)
            action.setToolTip(f"{action.text()} ({seq.toString()})")
        self._undo_shortcut.setKey(QKeySequence(self.shortcut_settings.get("undo")))
        self._redo_shortcut.setKey(QKeySequence(self.shortcut_settings.get("redo")))
        self._confirm_shortcut.setKey(
            QKeySequence(self.shortcut_settings.get("confirm_detection"))
        )
        self._ignore_shortcut.setKey(
            QKeySequence(self.shortcut_settings.get("ignore_detection"))
        )
        self._reset_shortcut.setKey(
            QKeySequence(self.shortcut_settings.get("reset_detection"))
        )

    def dragEnterEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self._busy:
            event.ignore()
            return
        mime = event.mimeData()
        if mime is not None and mime.hasUrls():
            for url in mime.urls():
                if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in (".txt", ".epub"):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self._busy:
            return
        mime = event.mimeData()
        if mime is None or not mime.hasUrls():
            return
        for url in mime.urls():
            if not url.isLocalFile():
                continue
            path = Path(url.toLocalFile())
            if path.suffix.lower() in (".txt", ".epub"):
                event.acceptProposedAction()
                self._open_path(path)
                return

    def _build_toolbar(self) -> None:
        toolbar = QToolBar("主要操作", self)
        toolbar.setMovable(False)

        self.open_action = QAction("打开文件", self)
        self.open_action.triggered.connect(self.open_txt_file)
        toolbar.addAction(self.open_action)

        self.scan_action = QAction("重新扫描", self)
        self.scan_action.triggered.connect(self.refresh_detection_results)
        toolbar.addAction(self.scan_action)

        self.apply_action = QAction("执行整理", self)
        self.apply_action.triggered.connect(self.apply_layout)
        toolbar.addAction(self.apply_action)

        self.export_action = QAction("导出 TXT", self)
        self.export_action.triggered.connect(self.export_txt)
        toolbar.addAction(self.export_action)

        toolbar.addSeparator()

        self.rules_action = QAction("规则管理", self)
        self.rules_action.triggered.connect(self.show_rules_dialog)
        toolbar.addAction(self.rules_action)

        toolbar.addSeparator()

        self.ai_detect_action = QAction("AI生成规则", self)
        self.ai_detect_action.setToolTip("根据原文中选中的多条样例生成章节标题或冗余内容规则")
        self.ai_detect_action.triggered.connect(self.run_ai_regex_generation)
        toolbar.addAction(self.ai_detect_action)

        self.ai_settings_action = QAction("AI 设置", self)
        self.ai_settings_action.triggered.connect(self.show_ai_settings_dialog)
        toolbar.addAction(self.ai_settings_action)

        self.shortcut_settings_action = QAction("快捷键设置", self)
        self.shortcut_settings_action.setToolTip("自定义常用操作的快捷键")
        self.shortcut_settings_action.triggered.connect(self.show_shortcut_settings_dialog)
        toolbar.addAction(self.shortcut_settings_action)

        self.addToolBar(toolbar)

    def _build_status_bar(self) -> None:
        status_bar = QStatusBar(self)
        status_bar.showMessage("请先打开 TXT 文件，确认识别结果后再执行整理。")
        self.progress_bar = QProgressBar(self)
        self.progress_bar.setVisible(False)
        self.progress_bar.setFixedWidth(180)
        self.progress_bar.setTextVisible(True)
        status_bar.addPermanentWidget(self.progress_bar)
        self.cancel_button = QPushButton("取消", self)
        self.cancel_button.setToolTip("放弃当前正在进行的扫描 / 整理操作")
        self.cancel_button.clicked.connect(self._request_cancel)
        self.cancel_button.setVisible(False)
        status_bar.addPermanentWidget(self.cancel_button)
        self.setStatusBar(status_bar)

    def _build_chapter_panel(self) -> QWidget:
        group = QGroupBox("章节列表", self)
        layout = QVBoxLayout(group)
        layout.setContentsMargins(12, 16, 12, 12)
        layout.setSpacing(10)

        self.chapter_summary_label = QLabel("已识别 0 个章节候选")
        layout.addWidget(self.chapter_summary_label)

        self.chapter_search_input = QLineEdit(self)
        self.chapter_search_input.setPlaceholderText("搜索章节标题")
        self.chapter_search_input.textChanged.connect(self._apply_chapter_list_filter)
        layout.addWidget(self.chapter_search_input)

        self.chapter_list = QListWidget(self)
        self.chapter_list.currentRowChanged.connect(self._handle_selected_chapter)
        layout.addWidget(self.chapter_list, 1)

        return group

    def _build_preview_panel(self) -> QWidget:
        group = QGroupBox("内容预览", self)
        layout = QVBoxLayout(group)
        layout.setContentsMargins(12, 16, 12, 12)
        layout.setSpacing(10)

        self.preview_tabs = QTabWidget(self)
        (
            self.source_preview_tab,
            self.source_preview_meta_label,
            self.source_preview_view,
            self.source_preview_model,
        ) = self._build_preview_list_tab(self._handle_source_preview_clicked)
        self.source_preview_view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.source_preview_view.customContextMenuRequested.connect(self._show_source_preview_context_menu)
        self._build_source_search_bar()
        self.result_outline_tab = QWidget(self)
        outline_layout = QHBoxLayout(self.result_outline_tab)
        outline_layout.setContentsMargins(0, 0, 0, 0)
        outline_layout.setSpacing(12)

        outline_splitter = QSplitter(Qt.Horizontal, self.result_outline_tab)
        result_outline_left = QWidget(self.result_outline_tab)
        result_outline_left_layout = QVBoxLayout(result_outline_left)
        result_outline_left_layout.setContentsMargins(0, 0, 0, 0)
        result_outline_left_layout.setSpacing(8)

        self.result_outline_summary_label = QLabel("整理后章节：0")
        result_outline_left_layout.addWidget(self.result_outline_summary_label)

        self.result_outline_search_input = QLineEdit(self.result_outline_tab)
        self.result_outline_search_input.setPlaceholderText("搜索整理后的章节标题")
        self.result_outline_search_input.textChanged.connect(self._apply_result_outline_filter)
        result_outline_left_layout.addWidget(self.result_outline_search_input)

        self.diff_checkbox = QCheckBox("显示与原文对照", self.result_outline_tab)
        self.diff_checkbox.setToolTip("选中章节后，红色为原文中被删除/修改的行，绿色为整理后的行")
        self.diff_checkbox.setChecked(self.view_store.get_diff_view())
        self.diff_checkbox.toggled.connect(self._on_diff_toggled)
        result_outline_left_layout.addWidget(self.diff_checkbox)

        self.result_chapter_list = QListWidget(self.result_outline_tab)
        self.result_chapter_list.currentRowChanged.connect(self._handle_selected_result_chapter)
        self.result_chapter_list.setFixedWidth(220)
        self.result_chapter_list.setTextElideMode(Qt.ElideRight)
        self.result_chapter_list.setStyleSheet("""
            QListWidget::item {
                padding: 5px 8px;
            }
        """)
        result_outline_left_layout.addWidget(self.result_chapter_list, 1)
        outline_splitter.addWidget(result_outline_left)

        self.result_chapter_preview = QTextBrowser(self.result_outline_tab)
        outline_splitter.addWidget(self.result_chapter_preview)
        outline_splitter.setSizes([260, 520])
        outline_layout.addWidget(outline_splitter)

        self.diagnostics_tab = self._build_diagnostics_tab()

        self.preview_tabs.addTab(self.source_preview_tab, "原文")
        self.preview_tabs.addTab(self.result_outline_tab, "整理结果")
        self.preview_tabs.addTab(self.diagnostics_tab, "诊断")
        self.preview_tabs.currentChanged.connect(self._on_preview_tab_changed)
        layout.addWidget(self.preview_tabs, 1)

        return group

    def _build_preview_list_tab(self, click_handler):
        tab = QWidget(self)
        tab_layout = QVBoxLayout(tab)
        tab_layout.setContentsMargins(0, 0, 0, 0)
        tab_layout.setSpacing(10)

        meta_label = QLabel(tab)
        meta_label.setWordWrap(True)
        meta_label.setStyleSheet(_META_LABEL_STYLE)
        tab_layout.addWidget(meta_label)

        view = PreviewListView(tab)
        view.setModel(PreviewListModel(view))
        view.setItemDelegate(PreviewListDelegate(view))
        view.setSelectionMode(PreviewListView.ExtendedSelection)
        view.setVerticalScrollMode(PreviewListView.ScrollPerPixel)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        view.setEditTriggers(PreviewListView.NoEditTriggers)
        view.setStyleSheet(_PREVIEW_LIST_STYLE)
        view.clicked.connect(click_handler)
        tab_layout.addWidget(view, 1)

        return tab, meta_label, view, view.model()

    def _build_source_search_bar(self) -> None:
        """Add a full-text search row to the top of the source preview tab."""
        search_row = QHBoxLayout()
        search_row.setSpacing(6)

        self.source_search_input = QLineEdit(self.source_preview_tab)
        self.source_search_input.setPlaceholderText("在全文中查找正文…（回车跳到下一个）")
        self.source_search_input.setClearButtonEnabled(True)
        self.source_search_input.textChanged.connect(self._on_source_search_changed)
        self.source_search_input.returnPressed.connect(self._goto_next_search_match)
        search_row.addWidget(self.source_search_input, 1)

        self.source_search_count_label = QLabel("", self.source_preview_tab)
        self.source_search_count_label.setStyleSheet(
            f"color: {tokens.TEXT_SECONDARY}; font-size: 12px;"
        )
        self.source_search_count_label.setMinimumWidth(64)
        self.source_search_count_label.setAlignment(Qt.AlignCenter)
        search_row.addWidget(self.source_search_count_label)

        self.source_search_prev_button = QPushButton("上一个", self.source_preview_tab)
        self.source_search_prev_button.setToolTip("跳到上一个匹配")
        self.source_search_prev_button.setEnabled(False)
        self.source_search_prev_button.clicked.connect(self._goto_prev_search_match)
        search_row.addWidget(self.source_search_prev_button)

        self.source_search_next_button = QPushButton("下一个", self.source_preview_tab)
        self.source_search_next_button.setToolTip("跳到下一个匹配")
        self.source_search_next_button.setEnabled(False)
        self.source_search_next_button.clicked.connect(self._goto_next_search_match)
        search_row.addWidget(self.source_search_next_button)

        self.source_preview_tab.layout().insertLayout(0, search_row)

    def _build_diagnostics_tab(self) -> QWidget:
        tab = QWidget(self)
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        self.diagnostics_summary_label = QLabel("诊断：尚未扫描")
        self.diagnostics_summary_label.setWordWrap(True)
        self.diagnostics_summary_label.setStyleSheet(_META_LABEL_STYLE)
        layout.addWidget(self.diagnostics_summary_label)

        splitter = QSplitter(Qt.Vertical, tab)
        self.diagnostics_table = QTableWidget(0, 4, tab)
        self.diagnostics_table.setHorizontalHeaderLabels(["级别", "分类", "行号", "问题"])
        self.diagnostics_table.verticalHeader().setVisible(False)
        self.diagnostics_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.diagnostics_table.setSelectionMode(QTableWidget.SingleSelection)
        self.diagnostics_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.diagnostics_table.setAlternatingRowColors(True)
        self.diagnostics_table.setWordWrap(False)
        self.diagnostics_table.setTextElideMode(Qt.ElideRight)
        self.diagnostics_table.setStyleSheet(_DETECTION_TABLE_STYLE)
        diag_header = self.diagnostics_table.horizontalHeader()
        diag_header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        diag_header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        diag_header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        diag_header.setSectionResizeMode(3, QHeaderView.Stretch)
        self.diagnostics_table.itemSelectionChanged.connect(self._handle_selected_diagnostic)
        self.diagnostics_table.cellDoubleClicked.connect(
            lambda *_args: self.preview_tabs.setCurrentWidget(self.source_preview_tab)
        )
        splitter.addWidget(self.diagnostics_table)

        self.diagnostics_detail = QTextBrowser(tab)
        splitter.addWidget(self.diagnostics_detail)
        splitter.setSizes([360, 220])
        layout.addWidget(splitter, 1)

        return tab

    def _build_actions_panel(self) -> QWidget:
        panel = QWidget(self)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        from PySide6.QtWidgets import QGridLayout

        # --- 文本清洗 ---
        clean_group = QGroupBox("文本清洗", self)
        clean_layout = QGridLayout(clean_group)
        clean_layout.setContentsMargins(12, 10, 12, 8)
        clean_layout.setSpacing(4)
        clean_layout.setColumnStretch(0, 1)
        clean_layout.setColumnStretch(1, 1)

        self.strip_invisible_checkbox = QCheckBox("不可见字符 / 全角转半角")
        self.strip_invisible_checkbox.setChecked(True)
        self.strip_invisible_checkbox.setToolTip("清除零宽空格、BOM、软连字等不可见字符；全角字母数字转半角")
        clean_layout.addWidget(self.strip_invisible_checkbox, 0, 0)

        self.decode_html_checkbox = QCheckBox("HTML 实体解码")
        self.decode_html_checkbox.setChecked(True)
        self.decode_html_checkbox.setToolTip("将 &amp; &lt; &nbsp; 等 HTML 实体还原为普通字符")
        clean_layout.addWidget(self.decode_html_checkbox, 0, 1)

        self.remove_cjk_spaces_checkbox = QCheckBox("汉字间空格")
        self.remove_cjk_spaces_checkbox.setChecked(True)
        self.remove_cjk_spaces_checkbox.setToolTip("删除相邻汉字之间多余的空格")
        clean_layout.addWidget(self.remove_cjk_spaces_checkbox, 1, 0)

        self.cleanup_blank_lines_checkbox = QCheckBox("合并连续空行")
        self.cleanup_blank_lines_checkbox.setChecked(True)
        self.cleanup_blank_lines_checkbox.setToolTip("将多个连续空行压缩为单个空行")
        clean_layout.addWidget(self.cleanup_blank_lines_checkbox, 1, 1)

        self.normalize_indent_checkbox = QCheckBox("段首缩进")
        self.normalize_indent_checkbox.setChecked(True)
        self.normalize_indent_checkbox.setToolTip("统一段首缩进为四个空格")
        clean_layout.addWidget(self.normalize_indent_checkbox, 2, 0)

        layout.addWidget(clean_group)

        # --- 章节与排版 ---
        options_group = QGroupBox("章节与排版", self)
        options_layout = QGridLayout(options_group)
        options_layout.setContentsMargins(12, 10, 12, 8)
        options_layout.setSpacing(4)
        options_layout.setColumnStretch(0, 1)
        options_layout.setColumnStretch(1, 1)

        self.detect_chapter_checkbox = QCheckBox("识别章节")
        self.detect_chapter_checkbox.setChecked(True)
        self.detect_chapter_checkbox.setToolTip("自动识别章节标题行")
        options_layout.addWidget(self.detect_chapter_checkbox, 0, 0)

        self.detect_ads_checkbox = QCheckBox("识别冗余")
        self.detect_ads_checkbox.setChecked(True)
        self.detect_ads_checkbox.setToolTip("自动识别广告、网址等冗余内容")
        options_layout.addWidget(self.detect_ads_checkbox, 0, 1)

        self.normalize_chapter_title_checkbox = QCheckBox("统一章节格式")
        self.normalize_chapter_title_checkbox.setChecked(False)
        self.normalize_chapter_title_checkbox.setToolTip("将章节标题统一为标准格式")
        self.normalize_chapter_title_checkbox.setWhatsThis(
            "把中文数字章节号转换为阿拉伯数字，例如 “第一章” → “第1章”。仅做温和归一化，不改写标题文字。"
        )
        options_layout.addWidget(self.normalize_chapter_title_checkbox, 1, 0)

        self.force_normalize_checkbox = QCheckBox("强制标准化")
        self.force_normalize_checkbox.setChecked(False)
        self.force_normalize_checkbox.setEnabled(False)
        self.force_normalize_checkbox.setToolTip("强制将章节标题改写为标准格式（需先开启统一章节格式）")
        self.force_normalize_checkbox.setWhatsThis(
            "在“统一章节格式”基础上，进一步把多种标题样式强行改写为统一的“第N章 标题”形式。"
        )
        options_layout.addWidget(self.force_normalize_checkbox, 1, 1)
        self.normalize_chapter_title_checkbox.toggled.connect(self._sync_enabled_states)
        self.normalize_chapter_title_checkbox.toggled.connect(
            lambda checked: self.force_normalize_checkbox.setChecked(False) if not checked else None
        )

        self.renumber_chapters_checkbox = QCheckBox("重新编号")
        self.renumber_chapters_checkbox.setChecked(False)
        self.renumber_chapters_checkbox.setToolTip("按顺序重新编号所有章节")
        options_layout.addWidget(self.renumber_chapters_checkbox, 2, 0)

        self.force_prefix_numbering_checkbox = QCheckBox("强制前置编号")
        self.force_prefix_numbering_checkbox.setChecked(False)
        self.force_prefix_numbering_checkbox.setEnabled(False)
        self.force_prefix_numbering_checkbox.setToolTip(
            "在章节标题前强行追加 “第X章 ”，保留原标题内容（需先开启重新编号）"
        )
        options_layout.addWidget(self.force_prefix_numbering_checkbox, 2, 1)
        self.renumber_chapters_checkbox.toggled.connect(self._sync_enabled_states)
        self.renumber_chapters_checkbox.toggled.connect(
            lambda checked: self.force_prefix_numbering_checkbox.setChecked(False) if not checked else None
        )

        self.split_long_lines_checkbox = QCheckBox("拆分长段落")
        self.split_long_lines_checkbox.setChecked(False)
        self.split_long_lines_checkbox.setToolTip("将超长段落按标点拆分")
        options_layout.addWidget(self.split_long_lines_checkbox, 3, 0)

        self.auto_confirm_noise_checkbox = QCheckBox("自动确认冗余")
        self.auto_confirm_noise_checkbox.setChecked(False)
        self.auto_confirm_noise_checkbox.setToolTip("扫描后自动将识别到的冗余内容标记为已确认")
        options_layout.addWidget(self.auto_confirm_noise_checkbox, 3, 1)

        convert_label = QLabel("简繁转换：")
        options_layout.addWidget(convert_label, 4, 0)
        self.convert_chinese_combo = QComboBox()
        self.convert_chinese_combo.setToolTip("整理时对全文做简繁转换（基于 OpenCC）")
        self.convert_chinese_combo.addItem("不转换", "")
        self.convert_chinese_combo.addItem("简体 → 繁体", "s2t")
        self.convert_chinese_combo.addItem("繁体 → 简体", "t2s")
        options_layout.addWidget(self.convert_chinese_combo, 4, 1)

        layout.addWidget(options_group)

        detections_group = QGroupBox("识别结果", self)
        detections_layout = QVBoxLayout(detections_group)
        detections_layout.setContentsMargins(8, 8, 8, 6)
        detections_layout.setSpacing(4)

        self.detection_table_model = DetectionTableModel(self)
        self.detection_filter_proxy_model = DetectionFilterProxyModel(self)
        self.detection_filter_proxy_model.setSourceModel(self.detection_table_model)

        self.detection_search_input = QLineEdit(self)
        self.detection_search_input.setPlaceholderText("搜索章节标题或内容")
        self.detection_search_input.textChanged.connect(self._apply_detection_filter)
        detections_layout.addWidget(self.detection_search_input)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)

        self.detection_kind_combo = QComboBox(self)
        self.detection_kind_combo.setToolTip("按识别类型筛选下方结果")
        self.detection_kind_combo.addItem("全部类型", None)
        self.detection_kind_combo.addItem("章节", "chapter")
        self.detection_kind_combo.addItem("冗余", "noise")
        self.detection_kind_combo.setStyleSheet(_FILTER_COMBO_STYLE)
        self.detection_kind_combo.currentIndexChanged.connect(self._apply_detection_filter)
        filter_row.addWidget(self.detection_kind_combo, 1)

        self.detection_status_combo = QComboBox(self)
        self.detection_status_combo.setToolTip("按处理状态筛选下方结果")
        self.detection_status_combo.addItem("全部状态", None)
        self.detection_status_combo.addItem("待处理", "pending")
        self.detection_status_combo.addItem("已确认", "confirmed")
        self.detection_status_combo.addItem("已忽略", "ignored")
        self.detection_status_combo.setStyleSheet(_FILTER_COMBO_STYLE)
        self.detection_status_combo.currentIndexChanged.connect(self._apply_detection_filter)
        filter_row.addWidget(self.detection_status_combo, 1)

        self.detection_dup_checkbox = QCheckBox(
            "仅重复标题", self
        )
        self.detection_dup_checkbox.setToolTip("只显示标题重复的章节识别结果，便于排查重复章节")
        self.detection_dup_checkbox.toggled.connect(self._apply_detection_filter)
        filter_row.addWidget(self.detection_dup_checkbox)

        detections_layout.addLayout(filter_row)

        self.detection_filter_summary_label = QLabel("显示 0 / 0 条")
        detections_layout.addWidget(self.detection_filter_summary_label)

        self.detection_table = QTableView(self)
        self.detection_table.setModel(self.detection_filter_proxy_model)
        header = self.detection_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        self.detection_table.verticalHeader().setVisible(False)
        self.detection_table.setSelectionBehavior(QTableView.SelectRows)
        self.detection_table.setSelectionMode(QTableView.ExtendedSelection)
        self.detection_table.setEditTriggers(QTableView.NoEditTriggers)
        self.detection_table.setAlternatingRowColors(True)
        self.detection_table.setWordWrap(False)
        self.detection_table.setTextElideMode(Qt.ElideRight)
        self.detection_table.setShowGrid(False)
        self.detection_table.setMouseTracking(True)
        self.detection_table.viewport().setMouseTracking(True)
        self.detection_table.verticalHeader().setDefaultSectionSize(28)
        self.detection_table.setHorizontalScrollMode(QTableView.ScrollPerPixel)
        self.detection_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.detection_table.setStyleSheet(_DETECTION_TABLE_STYLE)
        self.detection_table.setItemDelegate(DetectionTableDelegate(self.detection_table))
        self.detection_table.selectionModel().selectionChanged.connect(self._handle_selected_detection)
        detections_layout.addWidget(self.detection_table, 1)

        button_row = QHBoxLayout()
        button_row.setSpacing(4)
        self.confirm_button = QPushButton("确认")
        self.confirm_button.setToolTip("确认选中的识别结果（按住 Ctrl/Shift 可多选后一起确认）")
        self.confirm_button.clicked.connect(self.confirm_selected_detection)
        button_row.addWidget(self.confirm_button)

        self.ignore_button = QPushButton("忽略")
        self.ignore_button.setToolTip("忽略选中的识别结果（支持多选）")
        self.ignore_button.clicked.connect(self.ignore_selected_detection)
        button_row.addWidget(self.ignore_button)

        self.reset_button = QPushButton("重置")
        self.reset_button.setToolTip("把选中的识别结果重置为待处理（支持多选）")
        self.reset_button.clicked.connect(self.reset_selected_detection)
        button_row.addWidget(self.reset_button)
        detections_layout.addLayout(button_row)

        batch_row = QHBoxLayout()
        batch_row.setSpacing(4)
        self.batch_confirm_noise_button = QPushButton("全确认冗余")
        self.batch_confirm_noise_button.setToolTip("将所有冗余识别结果批量设为已确认")
        self.batch_confirm_noise_button.clicked.connect(
            lambda: self._batch_change_status(DetectionKind.NOISE, DetectionStatus.CONFIRMED)
        )
        batch_row.addWidget(self.batch_confirm_noise_button)

        self.batch_ignore_chapter_button = QPushButton("全忽略章节")
        self.batch_ignore_chapter_button.setToolTip("将所有章节识别结果批量设为已忽略")
        self.batch_ignore_chapter_button.clicked.connect(
            lambda: self._batch_change_status(DetectionKind.CHAPTER, DetectionStatus.IGNORED)
        )
        batch_row.addWidget(self.batch_ignore_chapter_button)

        self.batch_reset_all_button = QPushButton("重置全部")
        self.batch_reset_all_button.setToolTip("将所有识别结果重置为待处理")
        self.batch_reset_all_button.clicked.connect(self._batch_reset_all)
        batch_row.addWidget(self.batch_reset_all_button)
        detections_layout.addLayout(batch_row)

        layout.addWidget(detections_group, 4)

        editor_group = QGroupBox("内容修改", self)
        editor_layout = QVBoxLayout(editor_group)
        editor_layout.setContentsMargins(8, 12, 8, 8)
        editor_layout.setSpacing(6)

        current_line_row = QHBoxLayout()
        self.editor_current_line_label = QLabel("当前行：未选中")
        current_line_row.addWidget(self.editor_current_line_label)
        current_line_row.addStretch(1)
        self.undo_edit_button = QPushButton("撤销")
        self.undo_edit_button.setToolTip("撤销上一步修改")
        self.undo_edit_button.clicked.connect(self.undo_last_edit)
        current_line_row.addWidget(self.undo_edit_button)
        self.redo_edit_button = QPushButton("重做")
        self.redo_edit_button.setToolTip("重做被撤销的修改")
        self.redo_edit_button.clicked.connect(self.redo_last_edit)
        current_line_row.addWidget(self.redo_edit_button)
        editor_layout.addLayout(current_line_row)

        self.editor_paragraph_input = QPlainTextEdit(self)
        self.editor_paragraph_input.setPlaceholderText("这里编辑当前选中行的内容")
        self.editor_paragraph_input.setMinimumHeight(80)
        self.editor_paragraph_input.setMaximumHeight(80)
        self.editor_paragraph_input.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.editor_paragraph_input.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        editor_layout.addWidget(self.editor_paragraph_input)

        paragraph_button_row = QHBoxLayout()
        self.save_paragraph_button = QPushButton("保存当前行")
        self.save_paragraph_button.clicked.connect(self.save_current_paragraph)
        paragraph_button_row.addWidget(self.save_paragraph_button)
        editor_layout.addLayout(paragraph_button_row)

        bulk_button_row = QHBoxLayout()
        self.edit_section_button = QPushButton("整段编辑")
        self.edit_section_button.setToolTip("把当前所在章节作为多行文本整体编辑，保存后整段替换")
        self.edit_section_button.clicked.connect(self.edit_current_section)
        bulk_button_row.addWidget(self.edit_section_button)

        self.delete_selected_button = QPushButton("删除选中行")
        self.delete_selected_button.setToolTip("删除原文预览中选中的多行（按住 Ctrl/Shift 可多选）")
        self.delete_selected_button.clicked.connect(self.delete_selected_lines)
        bulk_button_row.addWidget(self.delete_selected_button)

        self.add_ai_sample_button = QPushButton("加入样例")
        self.add_ai_sample_button.setToolTip("把原文预览中选中的多行加入 AI生成规则样例篮")
        self.add_ai_sample_button.clicked.connect(self.add_ai_regex_samples)
        bulk_button_row.addWidget(self.add_ai_sample_button)

        self.clear_ai_samples_button = QPushButton("清空样例")
        self.clear_ai_samples_button.setToolTip("清空 AI生成规则样例篮")
        self.clear_ai_samples_button.clicked.connect(self.clear_ai_regex_samples)
        bulk_button_row.addWidget(self.clear_ai_samples_button)
        editor_layout.addLayout(bulk_button_row)

        self.ai_sample_summary_label = QLabel("AI规则样例 0 条")
        self.ai_sample_summary_label.setStyleSheet(f"color: {tokens.TEXT_SECONDARY}; font-size: 12px;")
        editor_layout.addWidget(self.ai_sample_summary_label)

        layout.addWidget(editor_group, 1)

        return panel

    def _init_empty_document(self) -> None:
        self.document_state = DocumentState.empty()
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.clear_ai_regex_samples(silent=True)
        self._show_placeholder_previews("请打开文件以开始")
        self._clear_diagnostics("诊断：请先打开文件并扫描。")
        self._update_undo_redo_controls()
        self._sync_enabled_states()

    # ------------------------------------------------------------------
    # Window state & option persistence
    # ------------------------------------------------------------------
    def _restore_window_state(self) -> None:
        geo = self.view_store.get_window_geometry()
        if geo:
            try:
                self.restoreGeometry(QByteArray.fromBase64(geo.encode("ascii")))
            except Exception:
                pass
        sizes = self.view_store.get_main_splitter_sizes()
        if sizes and len(sizes) == self.main_splitter.count():
            self.main_splitter.setSizes(sizes)

    def _persist_ui_state(self) -> None:
        try:
            geometry_b64 = bytes(self.saveGeometry().toBase64()).decode("ascii")
            self.view_store.set_window_geometry(geometry_b64)
            self.view_store.set_main_splitter_sizes(self.main_splitter.sizes())
            self.view_store.set_options(self._collect_options())
            self.view_store.set_diff_view(self.diff_checkbox.isChecked())
            self.view_store.save_preview_scale(self.preview_scale)
        except Exception:
            pass

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._persist_ui_state()
        super().closeEvent(event)

    def _option_checkbox_map(self) -> dict:
        return {
            "strip_invisible": self.strip_invisible_checkbox,
            "decode_html": self.decode_html_checkbox,
            "remove_cjk_spaces": self.remove_cjk_spaces_checkbox,
            "cleanup_blank_lines": self.cleanup_blank_lines_checkbox,
            "normalize_indent": self.normalize_indent_checkbox,
            "detect_chapter": self.detect_chapter_checkbox,
            "detect_ads": self.detect_ads_checkbox,
            "normalize_chapter_title": self.normalize_chapter_title_checkbox,
            "force_normalize": self.force_normalize_checkbox,
            "renumber_chapters": self.renumber_chapters_checkbox,
            "force_prefix_numbering": self.force_prefix_numbering_checkbox,
            "split_long_lines": self.split_long_lines_checkbox,
            "auto_confirm_noise": self.auto_confirm_noise_checkbox,
        }

    def _collect_options(self) -> dict:
        data = {key: cb.isChecked() for key, cb in self._option_checkbox_map().items()}
        data["convert_chinese"] = self.convert_chinese_combo.currentData() or ""
        return data

    def _apply_options(self, options: dict) -> None:
        if not options:
            return
        cbmap = self._option_checkbox_map()
        # Restore parents before dependents so the toggled-driven enable state recovers
        # and a dependent is never re-checked while its parent is off.
        order = [
            "strip_invisible", "decode_html", "remove_cjk_spaces",
            "cleanup_blank_lines", "normalize_indent",
            "detect_chapter", "detect_ads", "split_long_lines", "auto_confirm_noise",
            "normalize_chapter_title", "renumber_chapters",
            "force_normalize", "force_prefix_numbering",
        ]
        for key in order:
            if key not in options:
                continue
            value = bool(options[key])
            if key == "force_normalize" and not self.normalize_chapter_title_checkbox.isChecked():
                value = False
            if key == "force_prefix_numbering" and not self.renumber_chapters_checkbox.isChecked():
                value = False
            cbmap[key].setChecked(value)
        convert = options.get("convert_chinese", "")
        idx = self.convert_chinese_combo.findData(convert)
        if idx >= 0:
            self.convert_chinese_combo.setCurrentIndex(idx)

    def open_txt_file(self) -> None:
        if self._busy:
            return

        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "打开文件",
            self.view_store.get_last_open_dir(),
            "支持的格式 (*.txt *.epub);;文本文件 (*.txt);;EPUB 文件 (*.epub);;所有文件 (*.*)",
        )
        if not file_path:
            return

        self._open_path(Path(file_path))

    def _open_path(self, p: Path) -> None:
        if self._busy:
            return

        self.view_store.set_last_open_dir(str(p.parent))
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._update_undo_redo_controls()
        # New document: drop the previous book's cached paragraph digests/simhashes
        # so the diagnostic cache stays bounded to the file in view.
        self._dup_record_cache.clear()
        self.source_focus_line = 1
        self.result_focus_source_line = 1

        if p.suffix.lower() == ".epub":
            self._set_busy(True, "正在读取 EPUB，请稍候...")
            self._show_placeholder_previews("正在读取 EPUB，请稍候...")
            self._clear_result_outline("正在读取 EPUB，请稍候...")
            self.processed_document = None
            try:
                document, chapter_hints = EpubReader().read(p)
            except Exception as exc:
                self._set_busy(False, "")
                QMessageBox.critical(self, "读取失败", f"无法读取 EPUB 文件：{exc}")
                return
            self.pending_scan_focus_line = 1
            task = ScanTask(
                document=document,
                detect_chapter=self.detect_chapter_checkbox.isChecked(),
                detect_noise=self.detect_ads_checkbox.isChecked(),
                chapter_hints=chapter_hints if self.detect_chapter_checkbox.isChecked() else None,
                chapter_rules=self.rule_set.chapter_rules,
                noise_rules=self.rule_set.noise_rules,
            )
            self._start_task(task, self._handle_scan_finished, self._handle_task_error)
        else:
            self._start_scan_task(source_path=p, focus_line=1)

    def refresh_detection_results(self) -> None:
        if self._busy:
            return
        if not self.document_state.lines:
            self.statusBar().showMessage("请先打开 TXT 文件。")
            return
        self._start_scan_task(document=self.document_state, focus_line=self.source_focus_line)

    def apply_layout(self) -> None:
        if self._busy:
            return
        if not self.document_state.lines:
            self.statusBar().showMessage("请先打开 TXT 文件，再执行整理。")
            return

        options = LayoutOptions(
            collapse_blank_lines=self.cleanup_blank_lines_checkbox.isChecked(),
            normalize_indent=self.normalize_indent_checkbox.isChecked(),
            split_long_lines=self.split_long_lines_checkbox.isChecked(),
            normalize_chapter_title=self.normalize_chapter_title_checkbox.isChecked(),
            force_normalize=self.force_normalize_checkbox.isChecked(),
            renumber_chapters=self.renumber_chapters_checkbox.isChecked(),
            force_prefix_numbering=self.force_prefix_numbering_checkbox.isChecked(),
            convert_chinese=self.convert_chinese_combo.currentData() or "",
            decode_html_entities=self.decode_html_checkbox.isChecked(),
            strip_invisible_chars=self.strip_invisible_checkbox.isChecked(),
            nfkc_normalize=self.strip_invisible_checkbox.isChecked(),
            remove_cjk_spaces=self.remove_cjk_spaces_checkbox.isChecked(),
        )
        self._set_busy(True, "正在执行整理，请稍候...")

        task = LayoutTask(
            document=self.document_state,
            detections=self.detections,
            options=options,
            replace_rules=self.rule_set.replace_rules or None,
        )
        self._start_task(task, self._handle_layout_finished, self._handle_task_error)

    def export_txt(self) -> None:
        if self._busy:
            return
        if self.processed_document is None:
            self.statusBar().showMessage("请先执行整理，再导出 TXT。")
            return

        default_name = "整理后.txt"
        default_dir = self.view_store.get_last_open_dir() or str(Path.cwd())
        if self.document_state.source_path is not None:
            default_name = f"{self.document_state.source_path.stem}_整理后.txt"
            default_dir = str(self.document_state.source_path.parent)

        save_path, _ = QFileDialog.getSaveFileName(
            self,
            "导出 TXT 文件",
            str(Path(default_dir) / default_name),
            "文本文件 (*.txt);;所有文件 (*.*)",
        )
        if not save_path:
            return

        Path(save_path).write_text(self.processed_document.text, encoding="utf-8")
        self.statusBar().showMessage(f"已导出整理结果：{save_path}")

    def show_rules_dialog(self) -> None:
        dialog = RuleManagerDialog(
            self.rule_set,
            sample_lines=self.document_state.lines,
            parent=self,
        )
        if dialog.exec() == QDialog.Accepted:
            self.rule_set = dialog.rule_set
            self.rule_store.save(self.rule_set)
            if self.document_state.lines:
                self.refresh_detection_results()

    def confirm_selected_detection(self) -> None:
        self._change_selected_detection_status(DetectionStatus.CONFIRMED)

    def ignore_selected_detection(self) -> None:
        self._change_selected_detection_status(DetectionStatus.IGNORED)

    def reset_selected_detection(self) -> None:
        self._change_selected_detection_status(DetectionStatus.PENDING)

    def _batch_change_status(self, kind: DetectionKind, new_status: DetectionStatus) -> None:
        changed = False
        for item in self.detections:
            if item.kind == kind and item.status != new_status:
                previous_status = item.status
                item.status = new_status
                self._update_detection_counters(item, previous_status, new_status)
                changed = True
        if not changed:
            return
        self.processed_document = None
        self.detection_table_model.set_detections(self.detections)
        self._render_source_preview(preserve_view=True)
        self._clear_result_outline("识别状态已批量更新，如需查看整理结果请重新执行整理。")
        self._mark_diagnostics_stale()
        self._refresh_summary_labels()

    def _batch_reset_all(self) -> None:
        changed = False
        for item in self.detections:
            if item.status != DetectionStatus.PENDING:
                previous_status = item.status
                item.status = DetectionStatus.PENDING
                self._update_detection_counters(item, previous_status, DetectionStatus.PENDING)
                changed = True
        if not changed:
            return
        self.processed_document = None
        self.detection_table_model.set_detections(self.detections)
        self._render_source_preview(preserve_view=True)
        self._clear_result_outline("已全部重置，如需查看整理结果请重新执行整理。")
        self._mark_diagnostics_stale()
        self._refresh_summary_labels()

    def _change_selected_detection_status(self, new_status: DetectionStatus) -> None:
        selected = self._selected_detections()
        if not selected:
            QMessageBox.information(
                self,
                "需要先选择",
                "请先在识别结果中选中至少一条记录（按住 Ctrl/Shift 可多选）。",
            )
            return

        changed_rows: list[int] = []
        for row, detection in selected:
            if detection.status == new_status:
                continue
            previous_status = detection.status
            detection.status = new_status
            self._update_detection_counters(detection, previous_status, new_status)
            changed_rows.append(row)

        if not changed_rows:
            return

        self.processed_document = None
        for row in changed_rows:
            self.detection_table_model.refresh_row(row)
        self._render_source_preview(preserve_view=True)
        self._clear_result_outline("识别状态已更新，如需查看整理后的章节和正文，请重新执行整理。")
        self._mark_diagnostics_stale()
        self._refresh_editor_panel()
        self._refresh_summary_labels()
        if len(changed_rows) > 1:
            self.statusBar().showMessage(f"已更新 {len(changed_rows)} 条识别结果的状态。")

    def _start_task(self, task: QRunnable, finished_slot, error_slot) -> None:
        """Start a cancellable background task on the pool.

        Each task is tagged with the current generation token. Its finished/error
        result is dispatched to the real slot only if the token still matches when
        the queued signal arrives on the main thread; otherwise the task was
        cancelled (or superseded) and its result is dropped. Scan / layout tasks
        also receive a cooperative cancel flag and emit progress.
        """
        self._task_generation += 1
        generation = self._task_generation
        self._current_cancel_event = threading.Event()
        if hasattr(task, "cancel_event"):
            task.cancel_event = self._current_cancel_event
        task.signals.finished.connect(
            lambda *args, g=generation: self._on_task_signal(g, finished_slot, args)
        )
        task.signals.error.connect(
            lambda message, g=generation: self._on_task_signal(g, error_slot, (message,))
        )
        if hasattr(task.signals, "progress"):
            task.signals.progress.connect(
                lambda done, total, g=generation: self._on_progress(g, done, total)
            )
        self._active_tasks.append(task)
        self.thread_pool.start(task)

    def _on_task_signal(self, generation: int, slot, args: tuple) -> None:
        if generation != self._task_generation:
            return  # the originating task was cancelled or superseded
        slot(*args)

    def _on_progress(self, generation: int, done: int, total: int) -> None:
        if generation != self._task_generation or total <= 0:
            return
        # First progress tick flips the bar from indeterminate to determinate.
        self.progress_bar.setRange(0, total)
        self.progress_bar.setValue(min(done, total))

    def _request_cancel(self) -> None:
        """Abandon the in-flight scan / layout / AI task and free the UI.

        Sets the cooperative cancel flag so the worker loop stops doing CPU work,
        then bumps the generation token so any result still queued is discarded by
        _on_task_signal, and resets the UI at once.
        """
        if not self._busy:
            return
        if self._current_cancel_event is not None:
            self._current_cancel_event.set()
        self._task_generation += 1
        self._active_tasks.clear()
        self._close_ai_progress()
        self._set_busy(False, "已取消当前操作。")

    def _start_scan_task(
        self,
        *,
        source_path: Path | None = None,
        document: DocumentState | None = None,
        focus_line: int | None = None,
        chapter_hints: list[DetectionItem] | None = None,
    ) -> None:
        self.clear_ai_regex_samples(silent=True)
        if focus_line is not None:
            self.pending_scan_focus_line = focus_line
        self._set_busy(True, "正在读取并扫描文本，请稍候...")
        self._show_placeholder_previews("正在读取并扫描文本，请稍候...")
        self._clear_result_outline("正在扫描文本，请稍候...")
        self.processed_document = None

        task = ScanTask(
            source_path=source_path,
            document=document,
            detect_chapter=self.detect_chapter_checkbox.isChecked(),
            detect_noise=self.detect_ads_checkbox.isChecked(),
            chapter_hints=chapter_hints,
            chapter_rules=self.rule_set.chapter_rules,
            noise_rules=self.rule_set.noise_rules,
        )
        self._start_task(task, self._handle_scan_finished, self._handle_task_error)

    def _set_busy(self, busy: bool, message: str) -> None:
        self._busy = busy
        self._sync_enabled_states()
        if busy:
            # Indeterminate until the first progress tick switches it to determinate.
            self.progress_bar.setRange(0, 0)
            self.progress_bar.setValue(0)
            self.progress_bar.setVisible(True)
        else:
            self.progress_bar.setVisible(False)
            self.progress_bar.setRange(0, 100)
        self.statusBar().showMessage(message)

    def _sync_enabled_states(self) -> None:
        """Single source of truth for control enablement.

        A control is enabled only when the app is idle (not busy) and any data it
        needs is present: document-dependent controls require a loaded document,
        export additionally requires an integration result, and the章节-format
        sub-options additionally require their parent option to be checked.
        """
        idle = not self._busy
        has_doc = bool(self.document_state.lines)
        has_result = self.processed_document is not None
        doc_ready = idle and has_doc

        # Always available while idle — these work without a document.
        for action in (
            self.open_action,
            self.rules_action,
            self.ai_settings_action,
            self.shortcut_settings_action,
        ):
            action.setEnabled(idle)

        # Processing options: editable whenever idle (may be pre-set before opening).
        for cb in (
            self.strip_invisible_checkbox,
            self.decode_html_checkbox,
            self.remove_cjk_spaces_checkbox,
            self.cleanup_blank_lines_checkbox,
            self.normalize_indent_checkbox,
            self.detect_chapter_checkbox,
            self.detect_ads_checkbox,
            self.normalize_chapter_title_checkbox,
            self.renumber_chapters_checkbox,
            self.split_long_lines_checkbox,
            self.auto_confirm_noise_checkbox,
        ):
            cb.setEnabled(idle)
        self.convert_chinese_combo.setEnabled(idle)
        # Dependent sub-options also require their parent to be checked.
        self.force_normalize_checkbox.setEnabled(
            idle and self.normalize_chapter_title_checkbox.isChecked()
        )
        self.force_prefix_numbering_checkbox.setEnabled(
            idle and self.renumber_chapters_checkbox.isChecked()
        )

        # Require a loaded document.
        for widget in (
            self.scan_action,
            self.apply_action,
            self.ai_detect_action,
            self.detection_table,
            self.confirm_button,
            self.ignore_button,
            self.reset_button,
            self.batch_confirm_noise_button,
            self.batch_ignore_chapter_button,
            self.batch_reset_all_button,
            self.chapter_list,
            self.chapter_search_input,
            self.result_outline_search_input,
            self.detection_search_input,
            self.source_search_input,
            self.editor_paragraph_input,
            self.add_ai_sample_button,
            self.save_paragraph_button,
            self.edit_section_button,
            self.delete_selected_button,
        ):
            widget.setEnabled(doc_ready)
        self.clear_ai_samples_button.setEnabled(doc_ready and bool(self.ai_regex_samples))

        # Export requires an integration result.
        self.export_action.setEnabled(idle and has_result)

        # Undo/redo and search arrows have their own finer availability logic.
        self._update_undo_redo_controls()
        self._update_search_controls()

        self.cancel_button.setVisible(self._busy)

    @staticmethod
    def _carry_over_statuses(
        old_detections: list[DetectionItem],
        new_detections: list[DetectionItem],
    ) -> None:
        """Re-apply prior confirm/ignore decisions onto a freshly scanned detection list.

        Matching is by (kind, text) so decisions survive line-number shifts caused by
        edits. Duplicate texts are consumed in line order via a queue, giving a stable
        mapping when several lines share the same content. Only non-pending statuses are
        carried; pending is the default for any unmatched new item.
        """
        carried: dict[tuple, deque] = defaultdict(deque)
        for item in sorted(old_detections, key=lambda d: d.line_number):
            if item.status != DetectionStatus.PENDING:
                carried[(item.kind, item.text)].append(item.status)
        if not carried:
            return
        for item in sorted(new_detections, key=lambda d: d.line_number):
            queue = carried.get((item.kind, item.text))
            if queue:
                item.status = queue.popleft()

    def _handle_scan_finished(self, document: DocumentState, detections: list[DetectionItem]) -> None:
        previous_detections = self.detections
        self.document_state = document
        self.detections = detections
        self.processed_document = None

        # carry over the user's confirm/ignore decisions from the previous scan
        self._carry_over_statuses(previous_detections, self.detections)

        # annotate duplicate chapter titles
        annotate_duplicates(self.detections)

        # auto-confirm noise if option is enabled (only touches items still pending)
        if self.auto_confirm_noise_checkbox.isChecked():
            for item in self.detections:
                if item.kind == DetectionKind.NOISE and item.status == DetectionStatus.PENDING:
                    item.status = DetectionStatus.CONFIRMED

        max_line = max(1, len(document.lines))
        focus_line = max(1, min(self.pending_scan_focus_line, max_line))
        # On a fresh open (focus defaulting to the top), prefer the first chapter
        # title so the preview opens on chapter 1 rather than line 1 of front matter.
        if self.pending_scan_focus_line <= 1:
            first_chapter_line = min(
                (item.line_number for item in detections if item.kind == DetectionKind.CHAPTER),
                default=None,
            )
            if first_chapter_line is not None:
                focus_line = max(1, min(first_chapter_line, max_line))
        self.source_focus_line = focus_line
        self.result_focus_source_line = focus_line
        self.current_paragraph_line = focus_line
        self._rebuild_detection_caches()
        self._populate_chapter_list()
        self.detection_table_model.set_detections(self.detections)
        self._update_detection_filter_summary()
        self._render_source_preview()
        self._clear_result_outline("扫描完成。执行整理后，这里会显示整理后的章节速览。")
        self._mark_diagnostics_stale()
        self._refresh_summary_labels()
        self._ensure_detection_selection()
        self._set_busy(False, f"扫描完成：共 {len(document.lines)} 行，识别到 {len(detections)} 条结果。")
        self._refresh_editor_panel()
        self._recompute_search_matches(jump_to_first=False)
        self._active_tasks.clear()

    def _handle_layout_finished(self, processed_document: ProcessedDocument) -> None:
        self.processed_document = processed_document
        self.preview_tabs.setCurrentWidget(self.result_outline_tab)
        self._populate_result_outline()
        self._refresh_summary_labels()
        self._set_busy(False, "整理完成。")
        self._active_tasks.clear()

    def _handle_task_error(self, message: str) -> None:
        self._set_busy(False, "操作失败。")
        self._active_tasks.clear()
        QMessageBox.critical(self, "处理失败", message)

    def show_ai_settings_dialog(self) -> None:
        if self._busy:
            return
        dialog = AiSettingsDialog(self.ai_settings, self)
        if dialog.exec() != QDialog.Accepted:
            return
        new_settings = dialog.result_settings()
        if new_settings is None:
            return
        self.ai_settings = new_settings
        try:
            self.settings_store.save(new_settings)
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", f"AI 设置未能保存到本地：{exc}")
            return
        self.statusBar().showMessage("AI 设置已保存。")

    def show_shortcut_settings_dialog(self) -> None:
        if self._busy:
            return
        dialog = ShortcutSettingsDialog(self.shortcut_settings, self)
        if dialog.exec() != QDialog.Accepted:
            return
        new_settings = dialog.result_settings()
        if new_settings is None:
            return
        self.shortcut_settings = new_settings
        self._apply_shortcuts()
        try:
            self.shortcut_store.save(new_settings)
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", f"快捷键设置未能保存到本地：{exc}")
            return
        self.statusBar().showMessage("快捷键设置已保存。")

    def add_ai_regex_samples(self) -> None:
        if self._busy:
            return
        if not self.document_state.lines:
            QMessageBox.information(self, "没有文档", "请先打开文件，再加入样例。")
            return

        selected_lines = self._selected_source_line_numbers()
        if not selected_lines:
            QMessageBox.information(
                self,
                "未选择样例",
                "请先在原文预览中选中要加入样例篮的行（按住 Ctrl/Shift 可多选）。",
            )
            return

        added = 0
        skipped_blank = 0
        for line_number in selected_lines:
            if not (1 <= line_number <= len(self.document_state.lines)):
                continue
            text = self.document_state.lines[line_number - 1].strip()
            if not text:
                skipped_blank += 1
                continue
            if line_number not in self.ai_regex_samples:
                added += 1
            self.ai_regex_samples[line_number] = text

        self._update_ai_regex_sample_summary()
        if added:
            self.statusBar().showMessage(
                f"已加入 {added} 条 AI 规则样例，当前共 {len(self.ai_regex_samples)} 条。"
            )
        elif skipped_blank:
            self.statusBar().showMessage("选中内容为空行，未加入 AI 规则样例。")
        else:
            self.statusBar().showMessage(f"选中行已在样例篮中，当前共 {len(self.ai_regex_samples)} 条。")

    def clear_ai_regex_samples(self, *, silent: bool = False) -> None:
        self.ai_regex_samples.clear()
        self._update_ai_regex_sample_summary()
        if not silent:
            self.statusBar().showMessage("已清空 AI 规则样例。")

    def _valid_ai_regex_sample_lines(self) -> list[int]:
        valid: dict[int, str] = {}
        for line_number in sorted(self.ai_regex_samples):
            if not (1 <= line_number <= len(self.document_state.lines)):
                continue
            text = self.document_state.lines[line_number - 1].strip()
            if text:
                valid[line_number] = text
        if len(valid) != len(self.ai_regex_samples):
            self.ai_regex_samples = valid
            self._update_ai_regex_sample_summary()
        return sorted(valid)

    def _update_ai_regex_sample_summary(self) -> None:
        count = len(self.ai_regex_samples)
        if hasattr(self, "ai_sample_summary_label"):
            self.ai_sample_summary_label.setText(f"AI规则样例 {count} 条")
        if hasattr(self, "clear_ai_samples_button"):
            self.clear_ai_samples_button.setEnabled((not self._busy) and count > 0)

    def _show_source_preview_context_menu(self, pos) -> None:
        if not self.document_state.lines:
            return

        index = self.source_preview_view.indexAt(pos)
        selection_model = self.source_preview_view.selectionModel()
        if index.isValid() and selection_model is not None and not selection_model.isSelected(index):
            selection_model.setCurrentIndex(index, QItemSelectionModel.ClearAndSelect)

        selected_lines = self._selected_source_line_numbers()
        has_samples = bool(self.ai_regex_samples)

        menu = QMenu(self)
        add_sample_action = menu.addAction("加入样例")
        generate_action = menu.addAction("AI生成规则")
        menu.addSeparator()
        delete_action = menu.addAction("删除选中行")
        clear_samples_action = menu.addAction("清空样例")

        add_sample_action.setEnabled((not self._busy) and bool(selected_lines))
        generate_action.setEnabled((not self._busy) and (bool(selected_lines) or has_samples))
        delete_action.setEnabled((not self._busy) and bool(selected_lines))
        clear_samples_action.setEnabled((not self._busy) and has_samples)

        chosen = menu.exec(self.source_preview_view.viewport().mapToGlobal(pos))
        if chosen == add_sample_action:
            self.add_ai_regex_samples()
        elif chosen == generate_action:
            self.run_ai_regex_generation()
        elif chosen == delete_action:
            self.delete_selected_lines()
        elif chosen == clear_samples_action:
            self.clear_ai_regex_samples()

    def _confirm_ai_regex_samples(self, selected_lines: list[int], sample_source: str) -> tuple[str, list[tuple[str, str]]] | None:
        dialog = QDialog(self)
        dialog.setWindowTitle("确认 AI生成规则样例")
        dialog.resize(780, 620)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        label = QLabel(f"将使用{sample_source}中的 {len(selected_lines)} 条样例发送给 AI。")
        label.setWordWrap(True)
        layout.addWidget(label)

        rule_type_row = QHBoxLayout()
        rule_type_row.addWidget(QLabel("生成类型"))
        rule_type_combo = QComboBox(dialog)
        rule_type_combo.addItem("冗余内容规则", "noise")
        rule_type_combo.addItem("章节标题规则", "chapter")
        rule_type_combo.addItem("替换规则", "replace")
        rule_type_row.addWidget(rule_type_combo, 1)
        layout.addLayout(rule_type_row)

        preview = QPlainTextEdit(dialog)
        preview.setReadOnly(True)
        preview.setPlainText(self._build_ai_regex_sample_preview_text(selected_lines))
        layout.addWidget(preview, 1)

        replace_table = QTableWidget(dialog)
        replace_table.setColumnCount(2)
        replace_table.setHorizontalHeaderLabels(["原文本", "替换后"])
        replace_table.verticalHeader().setVisible(False)
        replace_header = replace_table.horizontalHeader()
        replace_header.setSectionResizeMode(0, QHeaderView.Stretch)
        replace_header.setSectionResizeMode(1, QHeaderView.Stretch)
        replace_table.setRowCount(len(selected_lines))
        for row_index, line_number in enumerate(selected_lines):
            text = ""
            if 1 <= line_number <= len(self.document_state.lines):
                text = self.document_state.lines[line_number - 1].strip()
            replace_table.setItem(row_index, 0, QTableWidgetItem(text))
            replace_table.setItem(row_index, 1, QTableWidgetItem(""))
        replace_table.setVisible(False)
        layout.addWidget(replace_table, 1)

        replace_hint = QLabel("行内广告或水印请把“原文本”改成要处理的片段；删除片段时“替换后”留空。", dialog)
        replace_hint.setWordWrap(True)
        replace_hint.setStyleSheet(f"color: {tokens.TEXT_SECONDARY}; font-size: 12px;")
        replace_hint.setVisible(False)
        layout.addWidget(replace_hint)

        def sync_rule_type_ui() -> None:
            is_replace = rule_type_combo.currentData() == "replace"
            preview.setVisible(not is_replace)
            replace_table.setVisible(is_replace)
            replace_hint.setVisible(is_replace)

        def collect_replacement_samples() -> list[tuple[str, str]]:
            samples: list[tuple[str, str]] = []
            for row in range(replace_table.rowCount()):
                before = self._table_text(replace_table, row, 0)
                after = self._table_text(replace_table, row, 1, strip=False)
                if before:
                    samples.append((before, after))
            return samples

        rule_type_combo.currentIndexChanged.connect(sync_rule_type_ui)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, dialog)
        buttons.button(QDialogButtonBox.Ok).setText("执行")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")

        def accept_dialog() -> None:
            if rule_type_combo.currentData() == "replace" and not collect_replacement_samples():
                QMessageBox.information(dialog, "缺少替换样例", "请至少填写一条原文本。")
                return
            dialog.accept()

        buttons.accepted.connect(accept_dialog)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        if dialog.exec() != QDialog.Accepted:
            return None
        rule_type = rule_type_combo.currentData() or "noise"
        return rule_type, collect_replacement_samples() if rule_type == "replace" else []

    @staticmethod
    def _table_text(table: QTableWidget, row: int, column: int, *, strip: bool = True) -> str:
        item = table.item(row, column)
        if item is None:
            return ""
        text = item.text()
        return text.strip() if strip else text

    def _build_ai_regex_sample_preview_text(self, selected_lines: list[int]) -> str:
        preview_lines: list[str] = []
        for line_number in selected_lines:
            if not (1 <= line_number <= len(self.document_state.lines)):
                continue
            text = self.document_state.lines[line_number - 1].strip()
            if text:
                preview_lines.append(f"第 {line_number} 行：{text}")
        return "\n".join(preview_lines)

    def run_ai_regex_generation(self) -> None:
        if self._busy:
            return
        if not self.document_state.lines:
            QMessageBox.information(self, "没有文档", "请先打开文件，再使用 AI生成规则。")
            return
        if not (self.ai_settings.enabled and self.ai_settings.is_configured()):
            QMessageBox.information(
                self,
                "未配置 AI",
                "请先在「AI 设置」里启用并填写接口地址和模型名。",
            )
            return

        selected_lines = self._valid_ai_regex_sample_lines()
        using_sample_basket = bool(selected_lines)
        if not selected_lines:
            selected_lines = self._selected_source_line_numbers()
        if not selected_lines:
            QMessageBox.information(
                self,
                "未选择样例",
                "请先在原文预览中选中样例行，或先用「加入样例」收集跨章节样例。",
            )
            return

        self._pending_ai_regex_lines = selected_lines
        sample_source = "样例篮" if using_sample_basket else "当前选中行"
        confirmed = self._confirm_ai_regex_samples(selected_lines, sample_source)
        if confirmed is None:
            self.statusBar().showMessage("已取消 AI生成规则。")
            return
        rule_type, replacement_samples = confirmed
        self._pending_ai_rule_type = rule_type
        self._pending_ai_replacement_samples = replacement_samples
        self._set_busy(True, f"正在调用 AI生成规则...（{sample_source} {len(selected_lines)} 条）")
        self._ai_progress = QProgressDialog("正在调用 AI生成规则…", "取消", 0, 0, self)
        self._ai_progress.canceled.connect(self._request_cancel)
        self._ai_progress.setWindowTitle("AI生成规则")
        self._ai_progress.setWindowModality(Qt.WindowModal)
        self._ai_progress.setMinimumDuration(0)
        self._ai_progress.setAutoClose(False)
        self._ai_progress.setAutoReset(False)
        self._ai_progress.show()

        task = AiRegexTask(
            document=self.document_state,
            settings=self.ai_settings,
            rule_type=rule_type,
            selected_line_numbers=selected_lines,
            existing_rules=(
                self.rule_set.chapter_rules
                if rule_type == "chapter"
                else self.rule_set.replace_rules
                if rule_type == "replace"
                else self.rule_set.noise_rules
            ),
            replacement_samples=replacement_samples,
        )
        self._start_task(task, self._handle_ai_regex_finished, self._handle_ai_regex_error)

    def _close_ai_progress(self) -> None:
        if self._ai_progress is not None:
            progress = self._ai_progress
            # Clear the reference and detach the cancel handler first:
            # QProgressDialog.closeEvent emits canceled(), which would otherwise
            # re-enter _request_cancel on normal (non-cancelled) completion.
            self._ai_progress = None
            try:
                progress.canceled.disconnect(self._request_cancel)
            except (RuntimeError, TypeError):
                pass
            progress.close()
            progress.deleteLater()

    def _handle_ai_regex_finished(self, generated_rules: list) -> None:
        self._close_ai_progress()
        self._active_tasks.clear()
        self._set_busy(False, f"AI 已生成 {len(generated_rules)} 条规则，等待确认。")

        chapter_lines = {
            item.line_number for item in self.detections if item.kind == DetectionKind.CHAPTER
        }
        noise_lines = {
            item.line_number for item in self.detections if item.kind == DetectionKind.NOISE
        }
        dialog = AiRegexReviewDialog(
            rules=generated_rules,
            rule_type=self._pending_ai_rule_type,
            document=self.document_state,
            selected_line_numbers=self._pending_ai_regex_lines,
            chapter_line_numbers=chapter_lines,
            noise_line_numbers=noise_lines,
            replacement_samples=self._pending_ai_replacement_samples,
            parent=self,
        )
        if dialog.exec() != QDialog.Accepted:
            self.statusBar().showMessage("已取消保存 AI生成规则。")
            return

        new_rules = dialog.accepted_rules
        if not new_rules:
            self.statusBar().showMessage("没有保存新的规则。")
            return

        if self._pending_ai_rule_type == "chapter":
            self.rule_set.chapter_rules.extend(new_rules)
        elif self._pending_ai_rule_type == "replace":
            self.rule_set.replace_rules.extend(new_rules)
        else:
            self.rule_set.noise_rules.extend(new_rules)
        try:
            self.rule_store.save(self.rule_set)
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", f"AI生成规则未能保存到本地：{exc}")
            return

        if self._pending_ai_rule_type == "replace":
            self.processed_document = None
            self.clear_ai_regex_samples(silent=True)
            self._clear_result_outline("已保存替换规则，请重新执行整理以查看效果。")
            self.statusBar().showMessage(f"已保存 {len(new_rules)} 条替换规则，执行整理时生效。")
        else:
            self.statusBar().showMessage(f"已保存 {len(new_rules)} 条 AI生成规则，正在重新扫描。")
            self.refresh_detection_results()

    def _handle_ai_regex_error(self, message: str) -> None:
        self._close_ai_progress()
        self._active_tasks.clear()
        self._set_busy(False, "AI生成规则失败。")
        show_scrollable_error(self, "AI生成规则失败", message)

    def _selected_source_line_numbers(self) -> list[int]:
        selection_model = self.source_preview_view.selectionModel()
        if selection_model is None:
            return []

        line_numbers: set[int] = set()
        for index in selection_model.selectedIndexes():
            row = self.source_preview_model.row_at(index.row())
            if row is not None:
                line_numbers.add(row.line_number)
        return sorted(line_numbers)

    def _selected_detections(self) -> list[tuple[int, DetectionItem]]:
        """Return (source_row, detection) for every selected row, in row order."""
        selection_model = self.detection_table.selectionModel()
        if selection_model is None:
            return []

        result: list[tuple[int, DetectionItem]] = []
        for proxy_index in selection_model.selectedRows():
            source_row = self.detection_filter_proxy_model.mapToSource(proxy_index).row()
            detection = self.detection_table_model.detection_at(source_row)
            if detection is not None:
                result.append((source_row, detection))
        result.sort(key=lambda pair: pair[0])
        return result

    def _handle_selected_chapter(self, row: int) -> None:
        if row < 0:
            return
        item = self.chapter_list.item(row)
        if item is None:
            return
        line_number = item.data(Qt.UserRole)
        if isinstance(line_number, int):
            self.source_focus_line = line_number
            self.result_focus_source_line = line_number
            self.current_paragraph_line = line_number
            self._render_source_preview(preserve_view=True)
            self._refresh_editor_panel()
            self.preview_tabs.setCurrentWidget(self.source_preview_tab)

    def _handle_selected_detection(self, *_args) -> None:
        selection_model = self.detection_table.selectionModel()
        if selection_model is None:
            return

        # Follow the current (last-touched) row so range / multi selection tracks
        # the user's anchor instead of always jumping to the topmost selected row.
        proxy_index = selection_model.currentIndex()
        if not proxy_index.isValid() or not selection_model.isSelected(proxy_index):
            selected = selection_model.selectedRows()
            if not selected:
                return
            proxy_index = selected[0]

        row = self.detection_filter_proxy_model.mapToSource(proxy_index).row()
        detection = self.detection_table_model.detection_at(row)
        if detection is None:
            return

        self.source_focus_line = detection.line_number
        self.result_focus_source_line = detection.line_number
        self.current_paragraph_line = detection.line_number
        self._render_source_preview(preserve_view=True)
        self._refresh_editor_panel()
        self.preview_tabs.setCurrentWidget(self.source_preview_tab)

    def _handle_source_preview_clicked(self, index: QModelIndex) -> None:
        row = self.source_preview_model.row_at(index.row())
        if row is None:
            return
        # When the user is building a multi-line selection (Ctrl/Shift+click),
        # leave the native selection alone — re-rendering would collapse it back
        # to a single row. The batch-delete reads selectedIndexes() directly.
        if QGuiApplication.keyboardModifiers() & (Qt.ControlModifier | Qt.ShiftModifier):
            return
        self._focus_line_for_edit(row.line_number, switch_to_source_preview=True)

    def _focus_line_for_edit(
        self,
        line_number: int,
        *,
        switch_to_source_preview: bool,
        center: bool = False,
    ) -> None:
        max_line = max(1, len(self.document_state.lines))
        line_number = max(1, min(line_number, max_line))

        self.source_focus_line = line_number
        self.result_focus_source_line = line_number
        self.current_paragraph_line = line_number
        # center=True forces a re-centered render (used by search jumps); the
        # default preserves the current scroll position for in-place navigation.
        self._render_source_preview(preserve_view=not center)
        self._refresh_editor_panel()
        if switch_to_source_preview:
            self.preview_tabs.setCurrentWidget(self.source_preview_tab)

    # ------------------------------------------------------------------
    # Full-text search over the source body
    # ------------------------------------------------------------------
    def _on_source_search_changed(self, text: str) -> None:
        self._search_query = text.strip().lower()
        self._recompute_search_matches(jump_to_first=True)

    def _recompute_search_matches(self, *, jump_to_first: bool) -> None:
        query = self._search_query
        if query and self.document_state.lines:
            matches = [
                line_number
                for line_number, line in enumerate(self.document_state.lines, start=1)
                if query in line.lower()
            ]
        else:
            matches = []

        self._search_matches = matches
        if not matches:
            self._search_index = 0
            self._update_search_controls()
            return

        if jump_to_first:
            self._goto_search_match(0)
        else:
            # Document changed under an active query: keep the cursor in range
            # without yanking the user's view to a new line.
            self._search_index = min(self._search_index, len(matches) - 1)
            self._update_search_controls()

    def _goto_next_search_match(self) -> None:
        if not self._search_matches:
            return
        self._goto_search_match((self._search_index + 1) % len(self._search_matches))

    def _goto_prev_search_match(self) -> None:
        if not self._search_matches:
            return
        self._goto_search_match((self._search_index - 1) % len(self._search_matches))

    def _goto_search_match(self, index: int) -> None:
        if not self._search_matches:
            return
        self._search_index = index % len(self._search_matches)
        line_number = self._search_matches[self._search_index]
        self._update_search_controls()
        self._focus_line_for_edit(line_number, switch_to_source_preview=True, center=True)

    def _update_search_controls(self) -> None:
        has_matches = bool(self._search_matches)
        if self._search_query and not has_matches:
            self.source_search_count_label.setText("无匹配")
        elif has_matches:
            self.source_search_count_label.setText(
                f"{self._search_index + 1} / {len(self._search_matches)}"
            )
        else:
            self.source_search_count_label.setText("")
        enabled = (not self._busy) and has_matches
        self.source_search_prev_button.setEnabled(enabled)
        self.source_search_next_button.setEnabled(enabled)

    def _rebuild_detection_caches(self) -> None:
        self.detections_by_line = defaultdict(list)
        self.chapter_sections = self.editor_service.build_sections(self.document_state, self.detections)
        self.chapter_titles_for_output = set()
        self.chapter_count = 0
        self.noise_count = 0
        self.pending_count = 0

        for item in self.detections:
            self.detections_by_line[item.line_number].append(item)

            if item.kind == DetectionKind.CHAPTER:
                self.chapter_count += 1
                if item.status != DetectionStatus.IGNORED:
                    self.chapter_titles_for_output.add(item.text.strip())
            else:
                self.noise_count += 1

            if item.status == DetectionStatus.PENDING:
                self.pending_count += 1

    def _update_detection_counters(
        self,
        detection: DetectionItem,
        previous_status: DetectionStatus,
        new_status: DetectionStatus,
    ) -> None:
        if previous_status == DetectionStatus.PENDING and new_status != DetectionStatus.PENDING:
            self.pending_count -= 1
        elif previous_status != DetectionStatus.PENDING and new_status == DetectionStatus.PENDING:
            self.pending_count += 1

        if detection.kind == DetectionKind.CHAPTER:
            title = detection.text.strip()
            if new_status == DetectionStatus.IGNORED:
                self.chapter_titles_for_output.discard(title)
            else:
                self.chapter_titles_for_output.add(title)

    def _populate_chapter_list(self) -> None:
        self.chapter_list.blockSignals(True)
        self.chapter_list.clear()

        # 若存在前言section（第一章前有内容），在列表顶部插入入口
        if self.chapter_sections and self.chapter_sections[0].title_line_number is None and len(self.chapter_sections) > 1:
            prelude_sec = self.chapter_sections[0]
            prelude_word_count = sum(len(self.document_state.lines[ln - 1].strip()) for ln in prelude_sec.body_line_numbers)
            prelude_item = QListWidgetItem(f"前言\n{prelude_word_count:,} 字")
            prelude_item.setData(Qt.UserRole, 1)
            prelude_item.setData(Qt.UserRole + 1, "前言")
            self.chapter_list.addItem(prelude_item)

        section_by_line: dict[int, ChapterSection] = {}
        for sec in self.chapter_sections:
            if sec.title_line_number is not None:
                section_by_line[sec.title_line_number] = sec

        for item in self.detections:
            if item.kind != DetectionKind.CHAPTER:
                continue
            sec = section_by_line.get(item.line_number)
            if sec is not None:
                word_count = sum(len(self.document_state.lines[ln - 1].strip()) for ln in sec.body_line_numbers if ln != sec.title_line_number)
            else:
                word_count = 0
            label = f"第 {item.line_number} 行：{item.text}\n{word_count:,} 字"
            list_item = QListWidgetItem(label)
            list_item.setData(Qt.UserRole, item.line_number)
            list_item.setData(Qt.UserRole + 1, item.text)
            self.chapter_list.addItem(list_item)

        # Keep signals blocked across the filter + highlight so neither the filter's
        # auto-selection nor our highlight fires _handle_selected_chapter (which would
        # snap the preview to a chapter). The caller renders the preview itself.
        self._apply_chapter_list_filter()
        self._select_chapter_row_for_line(self.source_focus_line)
        self.chapter_list.blockSignals(False)

    def _select_chapter_row_for_line(self, line_number: int) -> None:
        """Highlight the chapter-list row whose chapter contains line_number.

        Selection is set with signals blocked (preserving any outer block state), so
        it only moves the highlight and never triggers _handle_selected_chapter.
        """
        target_row = -1
        best_line = -1
        for row in range(self.chapter_list.count()):
            item = self.chapter_list.item(row)
            if item is None or item.isHidden():
                continue
            chapter_line = item.data(Qt.UserRole)
            if isinstance(chapter_line, int) and best_line < chapter_line <= line_number:
                best_line = chapter_line
                target_row = row
        was_blocked = self.chapter_list.blockSignals(True)
        self.chapter_list.setCurrentRow(target_row)
        self.chapter_list.blockSignals(was_blocked)

    def _populate_result_outline(self) -> None:
        if self.processed_document is None:
            self._clear_result_outline("执行整理后，这里会显示整理后的章节列表和正文摘录。")
            return

        chapters = self.processed_document.chapters
        if not chapters:
            self._clear_result_outline("整理完成，但没有可用于速览的章节标题。")
            return

        self.result_chapter_list.clear()

        first_chapter_start = chapters[0].output_line_index
        if first_chapter_start > 1:
            preface_end = first_chapter_start - 1
            preface_lines = self.processed_document.lines[:preface_end]
            preface_content = "\n".join(preface_lines).strip()
            if preface_content:
                preface_word_count = sum(len(line.strip()) for line in preface_lines)
                preface_item = QListWidgetItem(f"前言\n{preface_word_count:,} 字")
                preface_item.setData(Qt.UserRole, 1)
                preface_item.setData(Qt.UserRole + 1, "前言")
                preface_item.setData(Qt.UserRole + 2, preface_content)
                self.result_chapter_list.addItem(preface_item)

        for chapter in chapters:
            chapter_word_count = sum(len(line.strip()) for line in chapter.content_text.splitlines())
            label = f"{chapter.title}\n{chapter_word_count:,} 字"
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, chapter.output_line_index)
            item.setData(Qt.UserRole + 1, chapter.title)
            item.setData(Qt.UserRole + 2, None)
            self.result_chapter_list.addItem(item)

        self._apply_result_outline_filter()

    def _clear_result_outline(self, message: str) -> None:
        self.result_chapter_list.clear()
        self.result_outline_summary_label.setText("整理后章节：0")
        self._set_result_html(f"<div class='meta'>{escape(message)}</div>")

    def _mark_diagnostics_stale(self) -> None:
        """Flag diagnostics as outdated without paying the (heavy) analysis now.

        Called on every import/edit. The actual analysis is deferred until the
        诊断 tab is viewed (or, if it is already visible, until edits settle via a
        short debounce) — keeping the simhash pass off the import/edit hot path.
        """
        self._diagnostics_stale = True
        if self._diagnostics_tab_visible():
            # The user is looking at diagnostics: recompute, but debounce so a
            # burst of edits triggers a single run after they pause.
            self._diag_debounce_timer.start()
        else:
            self.diagnostics_summary_label.setText("内容已更新，切换到「诊断」页将重新分析。")

    def _diagnostics_tab_visible(self) -> bool:
        return self.preview_tabs.currentWidget() is self.diagnostics_tab

    def _on_preview_tab_changed(self, _index: int) -> None:
        if self._diagnostics_tab_visible() and self._diagnostics_stale and not self._busy:
            self._refresh_diagnostics()

    def _run_diagnostics_if_visible(self) -> None:
        if self._diagnostics_tab_visible() and self._diagnostics_stale and not self._busy:
            self._refresh_diagnostics()

    def _refresh_diagnostics(self) -> None:
        if not self.document_state.lines:
            self._clear_diagnostics("诊断：请先打开文件并扫描。")
            self._diagnostics_stale = False
            return

        # Diagnostics (esp. duplicate-content simhash) are heavy on large documents,
        # so run them off the UI thread. A generation token drops superseded results;
        # the previous run's cancel flag is set so an outdated analysis stops promptly.
        self._diagnostics_stale = False
        self._diag_generation += 1
        generation = self._diag_generation
        if self._diag_cancel_event is not None:
            self._diag_cancel_event.set()
        self._diag_cancel_event = threading.Event()
        self.diagnostics_summary_label.setText("诊断分析中…")

        task = DiagnosticTask(
            document=self.document_state,
            detections=[replace(item) for item in self.detections],
            sections=self.chapter_sections,
            rule_set=self.rule_set,
            cancel_event=self._diag_cancel_event,
            record_cache=self._dup_record_cache,
        )
        self._diag_tasks.append(task)
        task.signals.finished.connect(
            lambda items, g=generation, t=task: self._on_diagnostics_ready(g, items, t)
        )
        task.signals.error.connect(
            lambda message, g=generation, t=task: self._on_diagnostics_error(g, message, t)
        )
        task.signals.cancelled.connect(lambda t=task: self._forget_diag_task(t))
        self.thread_pool.start(task)

    def _forget_diag_task(self, task) -> None:
        try:
            self._diag_tasks.remove(task)
        except ValueError:
            pass

    def _on_diagnostics_ready(self, generation: int, items: list, task=None) -> None:
        self._forget_diag_task(task)
        if generation != self._diag_generation:
            return  # superseded by a newer scan / edit
        self.diagnostic_items = sorted(items, key=self._diagnostic_sort_key)
        self._populate_diagnostics()

    def _on_diagnostics_error(self, generation: int, message: str, task=None) -> None:
        self._forget_diag_task(task)
        if generation != self._diag_generation:
            return
        self.diagnostic_items = []
        self._clear_diagnostics(f"诊断分析失败：{message}")

    def _clear_diagnostics(self, message: str) -> None:
        self.diagnostic_items = []
        if hasattr(self, "diagnostics_table"):
            self.diagnostics_table.setRowCount(0)
            self.diagnostics_summary_label.setText(message)
            self._set_diag_html(f"<div class='meta'>{escape(message)}</div>")

    def _populate_diagnostics(self) -> None:
        self.diagnostics_table.blockSignals(True)
        self.diagnostics_table.setRowCount(0)
        for row, item in enumerate(self.diagnostic_items):
            self.diagnostics_table.insertRow(row)

            severity_item = QTableWidgetItem(item.severity.label)
            severity_item.setTextAlignment(Qt.AlignCenter)
            severity_item.setData(Qt.UserRole, row)
            self.diagnostics_table.setItem(row, 0, severity_item)

            category_item = QTableWidgetItem(item.category.label)
            category_item.setTextAlignment(Qt.AlignCenter)
            self.diagnostics_table.setItem(row, 1, category_item)

            line_text = str(item.line_number) if item.line_number is not None else ""
            line_item = QTableWidgetItem(line_text)
            line_item.setTextAlignment(Qt.AlignCenter)
            self.diagnostics_table.setItem(row, 2, line_item)

            title_item = QTableWidgetItem(item.title)
            title_item.setToolTip(item.message)
            self.diagnostics_table.setItem(row, 3, title_item)
        self.diagnostics_table.blockSignals(False)

        self.diagnostics_summary_label.setText(self._diagnostic_summary_text())
        if self.diagnostic_items:
            # Select the first row WITHOUT emitting selectionChanged — otherwise
            # _handle_selected_diagnostic would yank the source preview to the first
            # diagnostic's line on every scan/edit. User clicks still navigate.
            self.diagnostics_table.blockSignals(True)
            self.diagnostics_table.selectRow(0)
            self.diagnostics_table.blockSignals(False)
            self._render_diagnostic_detail(self.diagnostic_items[0])
        else:
            self._set_diag_html("<div class='meta'>未发现明显结构、重复内容或规则风险。</div>")

    def _handle_selected_diagnostic(self) -> None:
        rows = self.diagnostics_table.selectionModel().selectedRows() if self.diagnostics_table.selectionModel() else []
        if not rows:
            return
        row = rows[0].row()
        if not (0 <= row < len(self.diagnostic_items)):
            return
        item = self.diagnostic_items[row]
        self._render_diagnostic_detail(item)
        focus_line = item.line_number or (item.related_lines[0] if item.related_lines else None)
        if focus_line is not None and self.document_state.lines:
            self._focus_line_for_edit(focus_line, switch_to_source_preview=False)

    def _render_diagnostic_detail(self, item: DiagnosticItem) -> None:
        related = ", ".join(str(line) for line in item.related_lines[:20]) or "无"
        detail = escape(item.detail).replace("\n", "<br/>") if item.detail else ""
        source_line = ""
        if item.line_number is not None and 1 <= item.line_number <= len(self.document_state.lines):
            source_line = escape(self.document_state.lines[item.line_number - 1])
        body = (
            f"<div class='meta'>{escape(item.category.label)} / {escape(item.severity.label)}</div>"
            f"<div class='line'><strong>{escape(item.title)}</strong></div>"
            f"<div class='line'>{escape(item.message)}</div>"
            f"<div class='line'><strong>建议：</strong>{escape(item.suggestion or '人工复核后处理。')}</div>"
            f"<div class='line'><strong>定位：</strong>{escape(str(item.line_number or '无'))}</div>"
            f"<div class='line'><strong>相关行：</strong>{escape(related)}</div>"
        )
        if source_line:
            body += f"<div class='line'><strong>原文：</strong>{source_line}</div>"
        if detail:
            body += f"<div class='line'><strong>详情：</strong><br/>{detail}</div>"
        self._set_diag_html(body)

    def _diagnostic_summary_text(self) -> str:
        total = len(self.diagnostic_items)
        if total == 0:
            return "诊断：未发现明显问题"
        error_count = sum(1 for item in self.diagnostic_items if item.severity == DiagnosticSeverity.ERROR)
        warning_count = sum(1 for item in self.diagnostic_items if item.severity == DiagnosticSeverity.WARNING)
        info_count = total - error_count - warning_count
        chapter_count = sum(1 for item in self.diagnostic_items if item.category == DiagnosticCategory.CHAPTER)
        duplicate_count = sum(1 for item in self.diagnostic_items if item.category == DiagnosticCategory.DUPLICATE)
        rule_count = sum(1 for item in self.diagnostic_items if item.category == DiagnosticCategory.RULE)
        return (
            f"诊断：共 {total} 项 | 严重 {error_count} | 警告 {warning_count} | 提示 {info_count} "
            f"| 章节结构 {chapter_count} | 重复内容 {duplicate_count} | 规则体检 {rule_count}"
        )

    @staticmethod
    def _diagnostic_sort_key(item: DiagnosticItem) -> tuple[int, int, int]:
        severity_order = {
            DiagnosticSeverity.ERROR: 0,
            DiagnosticSeverity.WARNING: 1,
            DiagnosticSeverity.INFO: 2,
        }
        category_order = {
            DiagnosticCategory.CHAPTER: 0,
            DiagnosticCategory.DUPLICATE: 1,
            DiagnosticCategory.RULE: 2,
        }
        return (
            severity_order[item.severity],
            category_order[item.category],
            item.line_number or 10**9,
        )

    def _handle_selected_result_chapter(self, row: int) -> None:
        if self.processed_document is None:
            return
        item = self.result_chapter_list.item(row)
        if item is None:
            return

        preface_content = item.data(Qt.UserRole + 2)
        if isinstance(preface_content, str):
            if self.diff_checkbox.isChecked():
                self._render_chapter_diff(
                    self._preface_before_lines(),
                    preface_content.split("\n"),
                    "前言（第一章之前的内容）— 前后对照",
                )
            else:
                body = (
                    "<div class='meta'>前言（第一章之前的内容）</div>"
                    f"<div class='line'><span>{escape(preface_content).replace(chr(10), '<br/>')}</span></div>"
                )
                self._set_result_html(body)
            self._refresh_editor_panel()
            return

        output_line_index = item.data(Qt.UserRole)
        chapter = next(
            (c for c in self.processed_document.chapters if c.output_line_index == output_line_index),
            None,
        )
        if chapter is None:
            return
        if chapter.source_line_number is not None:
            self.source_focus_line = chapter.source_line_number
            self.result_focus_source_line = chapter.source_line_number
            self.current_paragraph_line = chapter.source_line_number
        if self.diff_checkbox.isChecked():
            before_lines, after_lines = self._chapter_before_after(chapter)
            self._render_chapter_diff(before_lines, after_lines, f"{chapter.title} — 前后对照")
        else:
            self._render_result_chapter_preview(chapter)
        self._refresh_editor_panel()

    def _on_diff_toggled(self, _checked: bool) -> None:
        self.view_store.set_diff_view(self.diff_checkbox.isChecked())
        row = self.result_chapter_list.currentRow()
        if row >= 0:
            self._handle_selected_result_chapter(row)

    def _preface_before_lines(self) -> list[str]:
        """Original source lines that precede the first detected chapter title."""
        chapters = self.processed_document.chapters if self.processed_document else []
        first_src = next((c.source_line_number for c in chapters if c.source_line_number), None)
        if first_src is None:
            return list(self.document_state.lines)
        return self.document_state.lines[: first_src - 1]

    def _chapter_before_after(self, chapter) -> tuple[list[str], list[str]]:
        """Return (original source lines, integrated lines) for one chapter.

        'before' is the raw source range from this chapter's title up to (but not
        including) the next chapter's title — so it still contains removed noise
        and the un-normalized title. 'after' is the integrated chapter content.
        """
        chapters = self.processed_document.chapters
        idx = next(
            (i for i, c in enumerate(chapters) if c.output_line_index == chapter.output_line_index),
            -1,
        )
        after_lines = chapter.content_text.split("\n")
        before_lines: list[str] = []
        start = chapter.source_line_number
        if start is not None:
            next_src = None
            if 0 <= idx and idx + 1 < len(chapters):
                next_src = chapters[idx + 1].source_line_number
            end = next_src if next_src else len(self.document_state.lines) + 1
            before_lines = self.document_state.lines[start - 1 : end - 1]
        return before_lines, after_lines

    def _render_chapter_diff(self, before_lines: list[str], after_lines: list[str], meta_text: str) -> None:
        # Compare on stripped, non-blank lines so pure indentation / blank-line changes
        # count as "unchanged" (white) and the diff highlights real content changes.
        before = [line.strip() for line in before_lines if line.strip()]
        after = [line.strip() for line in after_lines if line.strip()]
        matcher = difflib.SequenceMatcher(a=before, b=after, autojunk=False)
        rows: list[str] = []
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "equal":
                rows.extend(self._diff_row("diff-ctx", " ", line) for line in after[j1:j2])
            elif tag == "delete":
                rows.extend(self._diff_row("diff-del", "-", line) for line in before[i1:i2])
            elif tag == "insert":
                rows.extend(self._diff_row("diff-add", "+", line) for line in after[j1:j2])
            elif tag == "replace":
                # Interleave: each original line (red) immediately followed by its
                # modified counterpart (green); any leftover lines trail as pure +/-.
                old, new = before[i1:i2], after[j1:j2]
                paired = min(len(old), len(new))
                for k in range(paired):
                    rows.append(self._diff_row("diff-del", "-", old[k]))
                    rows.append(self._diff_row("diff-add", "+", new[k]))
                rows.extend(self._diff_row("diff-del", "-", line) for line in old[paired:])
                rows.extend(self._diff_row("diff-add", "+", line) for line in new[paired:])
        body = f"<div class='meta'>{escape(meta_text)}</div>"
        if rows:
            body += "".join(rows)
        else:
            body += "<div class='meta'>本章整理前后没有差异。</div>"
        self._set_result_html(body)

    @staticmethod
    def _diff_row(css_class: str, prefix: str, text: str) -> str:
        shown = escape(text) if text.strip() else "&nbsp;"
        return (
            f"<div class='diff-row {css_class}'>"
            f"<span class='diff-prefix'>{escape(prefix)}</span>{shown}</div>"
        )

    def _apply_chapter_list_filter(self) -> None:
        query = self.chapter_search_input.text().strip().lower()
        visible_count = 0

        for row in range(self.chapter_list.count()):
            item = self.chapter_list.item(row)
            title = str(item.data(Qt.UserRole + 1) or "")
            matched = not query or query in title.lower()
            item.setHidden(not matched)
            if matched:
                visible_count += 1

        self.chapter_summary_label.setText(
            f"已识别 {self.chapter_count} 个章节候选，当前显示 {visible_count} 个"
        )
        self._ensure_visible_list_selection(self.chapter_list)

    def _apply_result_outline_filter(self) -> None:
        query = self.result_outline_search_input.text().strip().lower()
        visible_count = 0

        for row in range(self.result_chapter_list.count()):
            item = self.result_chapter_list.item(row)
            title = str(item.data(Qt.UserRole + 1) or "")
            matched = not query or query in title.lower()
            item.setHidden(not matched)
            if matched:
                visible_count += 1

        self.result_outline_summary_label.setText(f"整理后章节：{visible_count}")
        selected_row = self._ensure_visible_list_selection(self.result_chapter_list)
        if visible_count == 0:
            self._set_result_html("<div class='meta'>未找到匹配的整理后章节。</div>")
        elif selected_row == -1 and self.processed_document is not None:
            self._handle_selected_result_chapter(self.result_chapter_list.currentRow())

    def _apply_detection_filter(self) -> None:
        self.detection_filter_proxy_model.set_query(self.detection_search_input.text())
        self.detection_filter_proxy_model.set_kind_filter(
            self.detection_kind_combo.currentData()
        )
        self.detection_filter_proxy_model.set_status_filter(
            self.detection_status_combo.currentData()
        )
        self.detection_filter_proxy_model.set_dup_only(
            self.detection_dup_checkbox.isChecked()
        )
        self._update_detection_filter_summary()
        if self.detection_filter_proxy_model.rowCount() == 0:
            self.detection_table.clearSelection()
            return

        self._ensure_detection_selection()

    def _update_detection_filter_summary(self) -> None:
        visible_count = self.detection_filter_proxy_model.rowCount()
        total_count = len(self.detections)
        self.detection_filter_summary_label.setText(f"显示 {visible_count} / {total_count} 条")

    def _ensure_detection_selection(self) -> None:
        selection_model = self.detection_table.selectionModel()
        if selection_model is None:
            return

        selected_rows = selection_model.selectedRows()
        if selected_rows:
            proxy_index = selected_rows[0]
            if proxy_index.isValid():
                return

        if self.detection_filter_proxy_model.rowCount() > 0:
            self.detection_table.selectionModel().blockSignals(True)
            self.detection_table.selectRow(0)
            self.detection_table.selectionModel().blockSignals(False)

    def _current_section(self) -> ChapterSection | None:
        return self.editor_service.section_for_line(self.chapter_sections, self.source_focus_line)

    def _refresh_editor_panel(self) -> None:
        if not self.document_state.lines:
            self.editor_current_line_label.setText("当前行：未选中")
            self.editor_paragraph_input.clear()
            self.save_paragraph_button.setEnabled(False)
            self.edit_section_button.setEnabled(False)
            self.delete_selected_button.setEnabled(False)
            self._update_undo_redo_controls()
            return

        max_line = len(self.document_state.lines)
        self.current_paragraph_line = max(1, min(self.source_focus_line, max_line))
        self.editor_current_line_label.setText(f"当前行：第 {self.current_paragraph_line} 行")
        self.editor_paragraph_input.setPlainText(self.document_state.lines[self.current_paragraph_line - 1])

        self.save_paragraph_button.setEnabled(not self._busy)
        self.edit_section_button.setEnabled(not self._busy)
        self.delete_selected_button.setEnabled(not self._busy)
        self._update_undo_redo_controls()

    def save_current_paragraph(self) -> None:
        if self.current_paragraph_line is None:
            QMessageBox.information(self, "没有选中行", "请先在内容预览中点击一行，或在右侧列表中选中一行。")
            return

        new_text = self.editor_paragraph_input.toPlainText().strip()
        if not new_text:
            QMessageBox.information(self, "当前行为空", "当前行内容不能为空；如需删除请使用“删除选中行”。")
            return

        new_document = self.editor_service.update_line(
            self.document_state,
            self.current_paragraph_line,
            new_text,
        )
        self._commit_document_edit(
            description="修改当前行",
            new_document=new_document,
            focus_line=self.current_paragraph_line,
            edit_kind="update",
            affected_line=self.current_paragraph_line,
        )

    def undo_last_edit(self) -> None:
        if self._busy:
            return
        if not self.undo_stack:
            QMessageBox.information(self, "无法撤销", "当前没有可撤销的修改。")
            return

        operation = self.undo_stack.pop()
        # Snapshot the current state so it can be restored by redo.
        self.redo_stack.append(
            EditOperation(
                description=operation.description,
                document=self.document_state,
                focus_line=self.source_focus_line,
                detections=[replace(item) for item in self.detections],
            )
        )
        self.document_state = operation.document
        self.detections = operation.detections
        self.processed_document = None
        self._refresh_after_local_edit(operation.focus_line)
        self._update_undo_redo_controls()

    def redo_last_edit(self) -> None:
        if self._busy:
            return
        if not self.redo_stack:
            QMessageBox.information(self, "无法重做", "当前没有可重做的修改。")
            return

        operation = self.redo_stack.pop()
        # Snapshot the current state back onto the undo stack.
        self.undo_stack.append(
            EditOperation(
                description=operation.description,
                document=self.document_state,
                focus_line=self.source_focus_line,
                detections=[replace(item) for item in self.detections],
            )
        )
        self.document_state = operation.document
        self.detections = operation.detections
        self.processed_document = None
        self._refresh_after_local_edit(operation.focus_line)
        self._update_undo_redo_controls()

    def _update_undo_redo_controls(self) -> None:
        """Refresh undo/redo button enablement (text stays fixed)."""
        self.undo_edit_button.setEnabled((not self._busy) and bool(self.undo_stack))
        self.redo_edit_button.setEnabled((not self._busy) and bool(self.redo_stack))

    def edit_current_section(self) -> None:
        if self._busy:
            return
        if not self.document_state.lines:
            QMessageBox.information(self, "无法编辑", "当前没有可编辑的内容。")
            return

        anchor = self.current_paragraph_line or self.source_focus_line or 1
        sections = self.editor_service.build_sections(self.document_state, self.detections)
        section = self.editor_service.section_for_line(sections, anchor)
        if section is None:
            QMessageBox.information(self, "无法编辑", "未找到当前所在的章节区段。")
            return

        text = "\n".join(self.document_state.lines[section.start_line - 1: section.end_line])
        dialog = ChapterEditDialog(section.title, text, self)
        if dialog.exec() != QDialog.Accepted:
            return

        new_document = self.editor_service.replace_range(
            self.document_state,
            section.start_line,
            section.end_line,
            dialog.edited_text(),
        )
        self._commit_bulk_edit(
            description="整段编辑",
            new_document=new_document,
            focus_line=section.start_line,
        )

    def delete_selected_lines(self) -> None:
        if self._busy:
            return
        selection_model = self.source_preview_view.selectionModel()
        if selection_model is None:
            return

        line_numbers: set[int] = set()
        for index in selection_model.selectedIndexes():
            row = self.source_preview_model.row_at(index.row())
            if row is not None:
                line_numbers.add(row.line_number)

        if not line_numbers:
            QMessageBox.information(
                self,
                "未选择",
                "请先在原文预览中选中要删除的行（按住 Ctrl/Shift 可多选）。",
            )
            return

        count = len(line_numbers)
        confirm = QMessageBox.question(
            self,
            "确认删除",
            f"确定删除选中的 {count} 行吗？此操作可撤销。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return

        new_document, focus_line = self.editor_service.delete_lines(
            self.document_state,
            line_numbers,
        )
        self._commit_bulk_edit(
            description=f"删除 {count} 行",
            new_document=new_document,
            focus_line=focus_line,
        )

    def _commit_bulk_edit(
        self,
        *,
        description: str,
        new_document: DocumentState,
        focus_line: int,
    ) -> None:
        """Commit a multi-line edit as one undo step, then re-scan.

        Unlike single-line edits (which patch detections incrementally), bulk
        edits change too many line numbers to track in place, so we snapshot for
        undo and trigger a full re-scan; _carry_over_statuses re-applies the
        user's confirm/ignore decisions by (kind, text).
        """
        self.undo_stack.append(
            EditOperation(
                description=description,
                document=self.document_state,
                focus_line=self.source_focus_line,
                detections=[replace(item) for item in self.detections],
            )
        )
        self.redo_stack.clear()
        self._update_undo_redo_controls()
        self.document_state = new_document
        self.processed_document = None
        self._start_scan_task(document=new_document, focus_line=focus_line)

    def _commit_document_edit(
        self,
        *,
        description: str,
        new_document: DocumentState,
        focus_line: int,
        edit_kind: str,
        affected_line: int,
    ) -> None:
        # snapshot the pre-edit document AND the current review decisions so that
        # undo restores both text and confirm/ignore state without a re-scan.
        self.undo_stack.append(
            EditOperation(
                description=description,
                document=self.document_state,
                focus_line=self.source_focus_line,
                detections=[replace(item) for item in self.detections],
            )
        )
        self.redo_stack.clear()
        self._update_undo_redo_controls()
        # A pure content edit (update, line not a chapter title before or after)
        # leaves the chapter list unchanged, so it can skip the list rebuild.
        # insert/delete shift line numbers (and thus every chapter label), so they
        # always rebuild.
        was_chapter = any(
            d.kind == DetectionKind.CHAPTER and d.line_number == affected_line
            for d in self.detections
        )
        self.document_state = new_document
        self._apply_incremental_detection_change(edit_kind, affected_line)
        is_chapter = any(
            d.kind == DetectionKind.CHAPTER and d.line_number == affected_line
            for d in self.detections
        )
        structure_changed = edit_kind != "update" or was_chapter or is_chapter
        self.processed_document = None
        self._refresh_after_local_edit(focus_line, rebuild_chapter_list=structure_changed)

    def _apply_incremental_detection_change(self, edit_kind: str, affected_line: int) -> None:
        """Maintain self.detections in place for a single-line edit, without a full re-scan.

        Existing detections keep their confirm/ignore status; only the affected line is
        re-detected and line numbers below an insert/delete are shifted to stay aligned.
        """
        if edit_kind == "update":
            self.detections = [d for d in self.detections if d.line_number != affected_line]
            self._detect_single_line(affected_line)
        elif edit_kind == "insert":
            for d in self.detections:
                if d.line_number >= affected_line:
                    d.line_number += 1
            self._detect_single_line(affected_line)
        elif edit_kind == "delete":
            kept: list[DetectionItem] = []
            for d in self.detections:
                if d.line_number == affected_line:
                    continue
                if d.line_number > affected_line:
                    d.line_number -= 1
                kept.append(d)
            self.detections = kept

        # keep the same ordering a full scan would produce, for stable table display
        self.detections.sort(key=lambda item: (item.line_number, item.kind.value, item.text.lower()))

    def _detect_single_line(self, line_number: int) -> None:
        if not (1 <= line_number <= len(self.document_state.lines)):
            return
        text = self.document_state.lines[line_number - 1]
        if self.detect_chapter_checkbox.isChecked():
            item = ChapterScanService(self.rule_set.chapter_rules).detect_line(line_number, text)
            if item is not None:
                self.detections.append(item)
        if self.detect_ads_checkbox.isChecked():
            item = NoiseScanService(self.rule_set.noise_rules).detect_line(line_number, text)
            if item is not None:
                if self.auto_confirm_noise_checkbox.isChecked():
                    item.status = DetectionStatus.CONFIRMED
                self.detections.append(item)

    def _refresh_after_local_edit(self, focus_line: int, *, rebuild_chapter_list: bool = True) -> None:
        """Synchronously refresh all views after an in-place edit/undo (no background scan).

        ``rebuild_chapter_list`` is False for a pure content edit that leaves the
        chapter structure untouched: the chapter list is identical, so we only move
        the highlight instead of recreating every QListWidgetItem (O(n) on the UI
        thread). Undo/redo and structure-changing edits pass True.
        """
        self.processed_document = None
        # clear any stale duplicate-warning suffix before re-annotating, since we reuse
        # detection objects across edits (a full scan would start from fresh reasons).
        for item in self.detections:
            if item.kind == DetectionKind.CHAPTER and "⚠" in item.reason:
                item.reason = item.reason[: item.reason.index("⚠")].strip()
        annotate_duplicates(self.detections)

        max_line = max(1, len(self.document_state.lines))
        focus_line = max(1, min(focus_line, max_line))
        self.source_focus_line = focus_line
        self.result_focus_source_line = focus_line
        self.current_paragraph_line = focus_line

        self._rebuild_detection_caches()
        if rebuild_chapter_list:
            self._populate_chapter_list()
        else:
            self._select_chapter_row_for_line(self.source_focus_line)
        self.detection_table_model.set_detections(self.detections)
        self._update_detection_filter_summary()
        self._render_source_preview()
        self._refresh_editor_panel()
        self._clear_result_outline("已修改，整理结果需重新执行整理。")
        self._mark_diagnostics_stale()
        self._refresh_summary_labels()
        self._ensure_detection_selection()
        self._recompute_search_matches(jump_to_first=False)

    def _ensure_visible_list_selection(self, list_widget: QListWidget) -> int:
        current_item = list_widget.currentItem()
        if current_item is not None and not current_item.isHidden():
            return list_widget.currentRow()

        for row in range(list_widget.count()):
            item = list_widget.item(row)
            if not item.isHidden():
                list_widget.setCurrentRow(row)
                return row

        list_widget.setCurrentRow(-1)
        return -1

    def _render_result_chapter_preview(self, chapter) -> None:
        body = (
            f"<div class='meta'>标题：{escape(chapter.title)}<br/>"
            f"整理后位置：第 {chapter.output_line_index} 行</div>"
            f"<div class='line'><span>{escape(chapter.content_text).replace(chr(10), '<br/>')}</span></div>"
        )
        self._set_result_html(body)

    def _render_source_preview(self, *, preserve_view: bool = False) -> None:
        preview_range, preserve_scroll, meta_text = self._resolve_source_preview_context(
            preserve_view=preserve_view,
        )
        start_line, end_line = preview_range
        self.source_preview_range = preview_range

        rows: list[PreviewRow] = []
        for line_number in range(start_line, end_line + 1):
            rows.append(
                PreviewRow(
                    line_number=line_number,
                    text=self.document_state.lines[line_number - 1],
                    style=self._css_class_for_line(self.detections_by_line.get(line_number, [])),
                    badges=self._preview_badges(self.detections_by_line.get(line_number, [])),
                    source_line_number=line_number,
                )
            )

        self._render_preview_rows(
            meta_label=self.source_preview_meta_label,
            view=self.source_preview_view,
            model=self.source_preview_model,
            rows=rows,
            selected_line_number=self.current_paragraph_line,
            focus_line_number=self.source_focus_line,
            meta_text=meta_text,
            preserve_scroll=preserve_scroll,
        )


    def _slice_window(self, *, total_lines: int, focus_line: int, window_size: int) -> tuple[int, int]:
        if total_lines <= 0:
            return 1, 0

        window_size = max(1, window_size)
        focus_line = max(1, min(focus_line, total_lines))
        half_window = window_size // 2
        start_line = max(1, focus_line - half_window)
        end_line = min(total_lines, start_line + window_size - 1)
        start_line = max(1, end_line - window_size + 1)
        return start_line, end_line

    def _resolve_preview_range(
        self,
        *,
        current_range: tuple[int, int] | None,
        total_lines: int,
        focus_line: int,
        window_size: int,
        preserve_view: bool,
    ) -> tuple[tuple[int, int], bool]:
        if total_lines <= 0:
            return (1, 0), False

        if preserve_view and current_range is not None:
            start_line = max(1, min(current_range[0], total_lines))
            end_line = max(start_line, min(current_range[1], total_lines))
            if start_line <= focus_line <= end_line:
                return (start_line, end_line), True

        return self._slice_window(
            total_lines=total_lines,
            focus_line=focus_line,
            window_size=window_size,
        ), False

    def _resolve_source_preview_context(
        self,
        *,
        preserve_view: bool,
    ) -> tuple[tuple[int, int], bool, str]:
        total_lines = len(self.document_state.lines)
        section = self._current_section()
        if section is not None:
            start_line, end_line = section.start_line, section.end_line
            truncated = False
            if end_line - start_line + 1 > _MAX_PREVIEW_LINES:
                # Window an oversized section around the focus line so we never render
                # tens of thousands of rows; keep the window clamped inside the section.
                win_start, win_end = self._slice_window(
                    total_lines=total_lines,
                    focus_line=self.source_focus_line,
                    window_size=_MAX_PREVIEW_LINES,
                )
                start_line = max(win_start, section.start_line)
                end_line = min(win_end, section.end_line)
                truncated = True
            preview_range = (start_line, end_line)
            preserve_scroll = preserve_view and self.source_preview_range == preview_range
            meta = self._chapter_preview_meta_text(
                "原文章节",
                section.title,
                start_line,
                end_line,
                total_lines,
            )
            if truncated:
                meta += "（章节过长，仅显示当前位置附近；可用搜索或点击章节定位）"
            return (preview_range, preserve_scroll, meta)

        preview_range, preserve_scroll = self._resolve_preview_range(
            current_range=self.source_preview_range,
            total_lines=total_lines,
            focus_line=self.source_focus_line,
            window_size=SOURCE_PREVIEW_WINDOW,
            preserve_view=preserve_view,
        )
        start_line, end_line = preview_range
        return (
            preview_range,
            preserve_scroll,
            self._preview_meta_text(start_line, end_line, total_lines, "原文"),
        )

    def _render_preview_rows(
        self,
        *,
        meta_label: QLabel,
        view: PreviewListView,
        model: PreviewListModel,
        rows: list[PreviewRow],
        selected_line_number: int | None,
        selected_source_line_number: int | None = None,
        focus_line_number: int | None = None,
        focus_source_line_number: int | None = None,
        meta_text: str,
        preserve_scroll: bool,
    ) -> None:
        scrollbar = view.verticalScrollBar()
        previous_value = scrollbar.value()
        previous_maximum = scrollbar.maximum()

        meta_label.setText(meta_text)
        model.set_rows(rows)
        selected_index = model.index_for_line_number(selected_line_number)
        if not selected_index.isValid():
            selected_index = model.index_for_source_line_number(selected_source_line_number)
        focus_index = model.index_for_line_number(focus_line_number)
        if not focus_index.isValid():
            focus_index = model.index_for_source_line_number(focus_source_line_number)
        self._set_preview_selection(view, selected_index)

        if preserve_scroll:
            self._restore_preview_scroll(view, previous_value, previous_maximum)
        elif focus_index.isValid():
            view.scrollTo(focus_index, PreviewListView.PositionAtCenter)
        else:
            scrollbar.setValue(0)

    def _set_preview_selection(self, view: PreviewListView, index: QModelIndex) -> None:
        selection_model = view.selectionModel()
        if selection_model is None:
            return

        if not index.isValid():
            selection_model.clearSelection()
            selection_model.clearCurrentIndex()
            return

        selection_model.setCurrentIndex(
            index,
            QItemSelectionModel.ClearAndSelect,
        )

    def _restore_preview_scroll(
        self,
        view: PreviewListView,
        previous_value: int,
        previous_maximum: int,
    ) -> None:
        def restore() -> None:
            scrollbar = view.verticalScrollBar()
            current_maximum = scrollbar.maximum()
            if previous_maximum > 0 and current_maximum > 0:
                target_value = round(previous_value / previous_maximum * current_maximum)
            else:
                target_value = min(previous_value, current_maximum)
            scrollbar.setValue(max(0, min(target_value, current_maximum)))

        QTimer.singleShot(0, restore)

    def _preview_meta_text(self, start_line: int, end_line: int, total_lines: int, label: str) -> str:
        return (
            f"{label}预览：当前显示第 {start_line} - {end_line} 行，"
            f"全文共 {total_lines} 行。为保证流畅，只显示局部片段。"
        )

    def _chapter_preview_meta_text(
        self,
        label: str,
        title: str,
        start_line: int,
        end_line: int,
        total_lines: int,
    ) -> str:
        chapter_title = title.strip() or "当前章节"
        return (
            f"{label}：{chapter_title}。当前显示第 {start_line} - {end_line} 行，"
            f"全文共 {total_lines} 行。"
        )

    def _preview_badges(self, items: list[DetectionItem]) -> list[PreviewBadge]:
        badges: list[PreviewBadge] = []
        for item in items:
            if item.kind == DetectionKind.CHAPTER:
                badges.append(PreviewBadge("章节", "chapter-badge"))
            else:
                badges.append(PreviewBadge(item.status.label, f"status-{item.status.value}"))
        return badges

    def _css_class_for_line(self, items: list[DetectionItem]) -> str:
        if not items:
            return "default"
        if any(item.kind == DetectionKind.CHAPTER for item in items):
            return "chapter-line"
        if any(item.status == DetectionStatus.CONFIRMED for item in items):
            return "confirmed-line"
        if any(item.status == DetectionStatus.IGNORED for item in items):
            return "ignored-line"
        return "pending-line"

    def _html_document(self, body: str) -> str:
        # Build the stylesheet with the zoomed font sizes baked in. (Qt's rich-text
        # CSS does not honour a later same-selector override, so the sizes must be
        # substituted into the base rules rather than appended afterwards.)
        scale = getattr(self, "preview_scale", 1.0)
        css = _build_result_html_css(scale)
        return f"""
        <html>
            <head><style>{css}</style></head>
            <body>{body}</body>
        </html>
        """

    def _set_result_html(self, body: str) -> None:
        """Render the result-chapter preview, remembering the body so a later zoom
        change can re-render it at the new scale."""
        self._last_result_html_body = body
        self.result_chapter_preview.setHtml(self._html_document(body))

    def _set_diag_html(self, body: str) -> None:
        """Render the diagnostics detail pane, remembering the body for re-zoom."""
        self._last_diag_html_body = body
        self.diagnostics_detail.setHtml(self._html_document(body))

    # ------------------------------------------------------------------
    # Preview zoom (Ctrl+wheel over the reading panes)
    # ------------------------------------------------------------------
    def _capture_preview_base_font(self) -> None:
        """Record the unscaled point size of the source preview list font."""
        base_pt = self.source_preview_view.font().pointSizeF()
        if base_pt <= 0:
            base_pt = 10.0
        self._preview_base_pt = base_pt

    def _install_preview_zoom_filters(self) -> None:
        """Route Ctrl+wheel over the reading panes to the zoom handler."""
        for widget in (
            self.source_preview_view,
            self.result_chapter_preview,
            self.diagnostics_detail,
        ):
            widget.viewport().installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt override
        if event.type() == QEvent.Wheel and (event.modifiers() & Qt.ControlModifier):
            delta = event.angleDelta().y()
            if delta:
                self._adjust_preview_scale(1 if delta > 0 else -1)
            return True  # consume so the pane doesn't also scroll
        return super().eventFilter(obj, event)

    def _adjust_preview_scale(self, steps: int) -> None:
        self._set_preview_scale(self.preview_scale + steps * 0.1)

    def _set_preview_scale(self, scale: float) -> None:
        # round to avoid float drift accumulating across many wheel notches
        new_scale = round(clamp_preview_scale(scale), 2)
        if abs(new_scale - self.preview_scale) < 1e-6:
            return
        self.preview_scale = new_scale
        self._apply_preview_font()
        self._preview_scale_save_timer.start()
        self.statusBar().showMessage(
            f"预览缩放：{int(round(new_scale * 100))}%（Ctrl+滚轮调整）"
        )

    def _apply_preview_font(self) -> None:
        """Apply the current preview scale to the list font and re-render HTML panes."""
        if self._preview_base_pt > 0:
            font = QFont(self.source_preview_view.font())
            font.setPointSizeF(self._preview_base_pt * self.preview_scale)
            self.source_preview_view.setFont(font)
            self.source_preview_view.doItemsLayout()
            self.source_preview_view.viewport().update()
        # result / diagnostic HTML panes: re-render the remembered body at the new scale
        self._set_result_html(self._last_result_html_body)
        self._set_diag_html(self._last_diag_html_body)

    def _persist_preview_scale(self) -> None:
        self.view_store.save_preview_scale(self.preview_scale)

    def _show_placeholder_previews(self, message: str) -> None:
        self.source_preview_range = None
        self._render_preview_rows(
            meta_label=self.source_preview_meta_label,
            view=self.source_preview_view,
            model=self.source_preview_model,
            rows=[],
            selected_line_number=None,
            selected_source_line_number=None,
            focus_line_number=None,
            focus_source_line_number=None,
            meta_text=message,
            preserve_scroll=False,
        )

    def _refresh_summary_labels(self) -> None:
        source_label = self.document_state.source_path.name if self.document_state.source_path else "未打开"
        self.file_label.setText(f"当前文件：{source_label}")
        self.encoding_label.setText(f"编码：{self.document_state.encoding}")

        source_word_count = sum(len(line.strip()) for line in self.document_state.lines)
        summary = f"章节 {self.chapter_count} | 冗余 {self.noise_count} | 待处理 {self.pending_count} | 原文字数 {source_word_count:,}"
        if self.processed_document is not None:
            result_word_count = sum(len(line.strip()) for line in self.processed_document.lines)
            summary += f" | 整理后字数 {result_word_count:,}"
        self.summary_label.setText(summary)
