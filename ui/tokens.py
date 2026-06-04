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
TEXT_MUTED = "#888"
TEXT_LINE_NUMBER = "#64748b"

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
# QColor helpers for QPainter-based rendering
# ---------------------------------------------------------------------------
def qc(hex_color: str) -> QColor:
    """Return a QColor for a hex string token."""
    return QColor(hex_color)
