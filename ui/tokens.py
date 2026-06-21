from __future__ import annotations

from PySide6.QtGui import QColor

# ---------------------------------------------------------------------------
# Background
# ---------------------------------------------------------------------------
BG_WHITE = "#ffffff"
BG_SURFACE = "#fafafa"
BG_ALT_ROW = "#f8fafc"
BG_HOVER = "#f1f5f9"
BG_SELECTED = "#dbeafe"
BG_SELECTED_HOVER = "#cfe1ff"

# ---------------------------------------------------------------------------
# Border
# ---------------------------------------------------------------------------
BORDER_LIGHT = "#dbe3ee"
BORDER_MID = "#e2e8f0"
BORDER_DASHED = "#cbd5e1"
BORDER_DEFAULT = "#d9d9d9"
BORDER_HOVER = "#94a3b8"

# ---------------------------------------------------------------------------
# Text
# ---------------------------------------------------------------------------
TEXT_PRIMARY = "#0f172a"
TEXT_SECONDARY = "#475569"
# Muted text used for small glyphs (HTML line numbers, diff prefixes). Kept at
# #6b7280 (~4.8:1 on the light surfaces) so it clears WCAG AA for normal text;
# the previous #888 was only ~3.5:1.
TEXT_MUTED = "#6b7280"
TEXT_LINE_NUMBER = "#64748b"
# Body copy inside the result/diagnostic HTML panes.
TEXT_HTML_BODY = "#1e293b"

# ---------------------------------------------------------------------------
# Semantic accent colors
# ---------------------------------------------------------------------------
ACCENT_BLUE = "#1d4ed8"
ACCENT_ORANGE = "#f97316"
ACCENT_RED = "#dc2626"
ACCENT_GRAY = "#6b7280"
ACCENT_TEAL = "#14b8a6"

# ---------------------------------------------------------------------------
# Line card styles  (background / border / left-accent)
# ---------------------------------------------------------------------------
LINE_DEFAULT_BG = BG_WHITE
LINE_DEFAULT_BORDER = BORDER_DEFAULT
LINE_DEFAULT_ACCENT = BORDER_DEFAULT

LINE_CHAPTER_BG = "#eef6ff"
LINE_CHAPTER_BORDER = "#bfdbfe"
LINE_CHAPTER_ACCENT = ACCENT_BLUE

LINE_PENDING_BG = "#fff7ed"
LINE_PENDING_BORDER = "#fdba74"
LINE_PENDING_ACCENT = ACCENT_ORANGE

LINE_CONFIRMED_BG = "#fef2f2"
LINE_CONFIRMED_BORDER = "#fca5a5"
LINE_CONFIRMED_ACCENT = ACCENT_RED

LINE_IGNORED_BG = "#f5f5f5"
LINE_IGNORED_BORDER = "#d1d5db"
LINE_IGNORED_ACCENT = ACCENT_GRAY

# ---------------------------------------------------------------------------
# Selected row (teal highlight in preview list)
# ---------------------------------------------------------------------------
SELECTED_BG = "#f0fdfa"
SELECTED_BORDER_COLOR = "#0f766e"
SELECTED_ACCENT = ACCENT_TEAL

# ---------------------------------------------------------------------------
# Badge styles  (background / foreground)
# ---------------------------------------------------------------------------
BADGE_CHAPTER_BG = BG_SELECTED
BADGE_CHAPTER_FG = "#1e40af"

BADGE_PENDING_BG = "#ffedd5"
BADGE_PENDING_FG = "#9a3412"

BADGE_CONFIRMED_BG = "#fee2e2"
BADGE_CONFIRMED_FG = "#991b1b"

BADGE_IGNORED_BG = "#e5e7eb"
BADGE_IGNORED_FG = "#374151"

# ---------------------------------------------------------------------------
# Active-edit line (editor HTML preview)
# ---------------------------------------------------------------------------
LINE_ACTIVE_EDIT_BG = "#f0fdfa"
LINE_ACTIVE_EDIT_BORDER = "#0f766e"
LINE_ACTIVE_EDIT_ACCENT = ACCENT_TEAL

# ---------------------------------------------------------------------------
# Diff rows (result HTML preview)
# ---------------------------------------------------------------------------
DIFF_ADD_BG = "#e7f7ec"
DIFF_ADD_ACCENT = "#2ea043"
DIFF_DEL_BG = "#fdecec"
DIFF_DEL_ACCENT = "#d1242f"
DIFF_DEL_FG = "#82071e"

# ---------------------------------------------------------------------------
# Status / feedback colors
# ---------------------------------------------------------------------------
# Body text inside the result/diagnostic HTML preview.
TEXT_BODY = "#1e293b"
# Warning row background (detection table) and warning hint text.
WARN_BG = "#fff3cd"
WARN_TEXT = "#b45309"
# Error / invalid-input feedback (rule preview, validation).
ERROR = DIFF_DEL_ACCENT

# ---------------------------------------------------------------------------
# QColor helpers for QPainter-based rendering
# ---------------------------------------------------------------------------
def qc(hex_color: str) -> QColor:
    """Return a QColor for a hex string token."""
    return QColor(hex_color)


# ---------------------------------------------------------------------------
# Shared QSS snippets
#
# These compose into the larger stylesheets in app_window / rule_manager so a
# visual tweak (e.g. scrollbar width, table row padding) lives in one place
# instead of being copy-pasted across modules.
# ---------------------------------------------------------------------------

# Thin, chromeless vertical scrollbar used by the preview list and tables.
SCROLLBAR_VERTICAL_QSS = f"""
    QScrollBar:vertical {{
        width: 6px;
        background: transparent;
        margin: 4px 0;
    }}
    QScrollBar::handle:vertical {{
        background: {BORDER_MID};
        border-radius: 3px;
        min-height: 24px;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0;
    }}
"""


def table_qss(selector: str, header_qss: str) -> str:
    """Build the shared table stylesheet for ``selector`` (QTableView / QTableWidget).

    The detection table (model/view) and the rule-manager table (item-based)
    want the same body/row/selection look but differ only in their header block,
    so the caller passes the matching ``QHeaderView::section`` snippet.
    """
    return f"""
    {selector} {{
        background: {BG_WHITE};
        alternate-background-color: {BG_ALT_ROW};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_LIGHT};
        border-radius: 8px;
        gridline-color: transparent;
        selection-background-color: {BG_SELECTED};
        selection-color: {TEXT_PRIMARY};
        outline: none;
    }}
    {selector}::item {{
        padding: 5px 10px;
        border: none;
        border-bottom: 1px solid {BORDER_MID};
    }}
    {selector}::item:hover {{
        background: {BG_HOVER};
        color: {TEXT_PRIMARY};
    }}
    {selector}::item:selected {{
        background: {BG_SELECTED};
        color: {TEXT_PRIMARY};
    }}
    {selector}::item:selected:hover {{
        background: {BG_SELECTED_HOVER};
        color: {TEXT_PRIMARY};
    }}
    {header_qss}
"""


# Header block for the detection table (heavier 2px underline, uppercase-ish spacing).
DETECTION_HEADER_QSS = f"""
    QHeaderView::section {{
        background: {BG_SURFACE};
        color: {TEXT_SECONDARY};
        border: none;
        border-bottom: 2px solid {BORDER_LIGHT};
        padding: 7px 10px;
        font-weight: 700;
        font-size: 12px;
        letter-spacing: 0.3px;
    }}
"""

# Header block for the rule-manager table (lighter 1px underline).
RULE_TABLE_HEADER_QSS = f"""
    QHeaderView::section {{
        background: {BG_ALT_ROW};
        color: {TEXT_SECONDARY};
        border: none;
        border-bottom: 1px solid {BORDER_LIGHT};
        padding: 5px 10px;
        font-weight: bold;
    }}
"""

# Muted 12px caption/hint label, reused by toolbar readouts and dialog hints.
HINT_LABEL_QSS = f"color: {TEXT_SECONDARY}; font-size: 12px;"
