from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QAbstractListModel, QModelIndex, QRect, QSize, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QListView, QStyle, QStyledItemDelegate

from ui import tokens


@dataclass(slots=True)
class PreviewBadge:
    text: str
    style: str


@dataclass(slots=True)
class PreviewRow:
    line_number: int
    text: str
    style: str = "default"
    badges: list[PreviewBadge] = field(default_factory=list)
    source_line_number: int | None = None


class PreviewListModel(QAbstractListModel):
    ROW_ROLE = Qt.UserRole + 1

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._rows: list[PreviewRow] = []
        # line_number / source_line_number -> row index, so focus-jumps are O(1)
        # instead of scanning every row on each preview render.
        self._row_by_line_number: dict[int, int] = {}
        self._row_by_source_line_number: dict[int, int] = {}

    def set_rows(self, rows: list[PreviewRow]) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        self._row_by_line_number = {}
        self._row_by_source_line_number = {}
        for row_index, row in enumerate(self._rows):
            if (
                row.line_number is not None
                and row.line_number not in self._row_by_line_number
            ):
                self._row_by_line_number[row.line_number] = row_index
            if (
                row.source_line_number is not None
                and row.source_line_number not in self._row_by_source_line_number
            ):
                self._row_by_source_line_number[row.source_line_number] = row_index
        self.endResetModel()

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._rows)

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        if not index.isValid():
            return None

        row = self._rows[index.row()]
        if role == self.ROW_ROLE:
            return row
        if role == Qt.DisplayRole:
            return row.text
        if role == Qt.ToolTipRole:
            return row.text
        return None

    def row_at(self, row: int) -> PreviewRow | None:
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def index_for_line_number(self, line_number: int | None) -> QModelIndex:
        if line_number is None:
            return QModelIndex()
        row_index = self._row_by_line_number.get(line_number)
        if row_index is None:
            return QModelIndex()
        return self.index(row_index, 0)

    def index_for_source_line_number(self, line_number: int | None) -> QModelIndex:
        if line_number is None:
            return QModelIndex()
        row_index = self._row_by_source_line_number.get(line_number)
        if row_index is None:
            return QModelIndex()
        return self.index(row_index, 0)


class PreviewListView(QListView):
    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.doItemsLayout()


class PreviewListDelegate(QStyledItemDelegate):
    OUTER_MARGIN_X = 6
    OUTER_MARGIN_Y = 2
    CARD_RADIUS = 8
    CARD_PADDING_X = 10
    CARD_PADDING_Y = 6
    LEFT_BORDER_WIDTH = 4
    LINE_NUMBER_WIDTH = 0
    CONTENT_GAP = 0
    BADGE_PADDING_X = 8
    BADGE_PADDING_Y = 3
    BADGE_GAP_X = 8
    BADGE_GAP_Y = 6
    BADGE_TEXT_GAP = 8
    MIN_ROW_HEIGHT = 36

    LINE_STYLES = {
        "default": {
            "background": tokens.qc(tokens.LINE_DEFAULT_BG),
            "border": tokens.qc(tokens.LINE_DEFAULT_BORDER),
            "accent": tokens.qc(tokens.LINE_DEFAULT_ACCENT),
        },
        "chapter-line": {
            "background": tokens.qc(tokens.LINE_CHAPTER_BG),
            "border": tokens.qc(tokens.LINE_CHAPTER_BORDER),
            "accent": tokens.qc(tokens.LINE_CHAPTER_ACCENT),
        },
        "pending-line": {
            "background": tokens.qc(tokens.LINE_PENDING_BG),
            "border": tokens.qc(tokens.LINE_PENDING_BORDER),
            "accent": tokens.qc(tokens.LINE_PENDING_ACCENT),
        },
        "confirmed-line": {
            "background": tokens.qc(tokens.LINE_CONFIRMED_BG),
            "border": tokens.qc(tokens.LINE_CONFIRMED_BORDER),
            "accent": tokens.qc(tokens.LINE_CONFIRMED_ACCENT),
        },
        "ignored-line": {
            "background": tokens.qc(tokens.LINE_IGNORED_BG),
            "border": tokens.qc(tokens.LINE_IGNORED_BORDER),
            "accent": tokens.qc(tokens.LINE_IGNORED_ACCENT),
        },
    }

    BADGE_STYLES = {
        "chapter-badge": {
            "background": tokens.qc(tokens.BADGE_CHAPTER_BG),
            "foreground": tokens.qc(tokens.BADGE_CHAPTER_FG),
        },
        "status-pending": {
            "background": tokens.qc(tokens.BADGE_PENDING_BG),
            "foreground": tokens.qc(tokens.BADGE_PENDING_FG),
        },
        "status-confirmed": {
            "background": tokens.qc(tokens.BADGE_CONFIRMED_BG),
            "foreground": tokens.qc(tokens.BADGE_CONFIRMED_FG),
        },
        "status-ignored": {
            "background": tokens.qc(tokens.BADGE_IGNORED_BG),
            "foreground": tokens.qc(tokens.BADGE_IGNORED_FG),
        },
    }

    SELECTED_BACKGROUND = tokens.qc(tokens.SELECTED_BG)
    SELECTED_BORDER = tokens.qc(tokens.SELECTED_BORDER_COLOR)
    SELECTED_ACCENT = tokens.qc(tokens.SELECTED_ACCENT)
    TEXT_COLOR = tokens.qc(tokens.TEXT_PRIMARY)
    LINE_NUMBER_COLOR = tokens.qc(tokens.TEXT_LINE_NUMBER)

    def paint(self, painter: QPainter, option, index: QModelIndex) -> None:
        row = index.data(PreviewListModel.ROW_ROLE)
        if row is None:
            super().paint(painter, option, index)
            return

        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)

        card_rect = option.rect.adjusted(
            self.OUTER_MARGIN_X,
            self.OUTER_MARGIN_Y,
            -self.OUTER_MARGIN_X,
            -self.OUTER_MARGIN_Y,
        )
        colors = self._line_colors(row.style, bool(option.state & QStyle.State_Selected))

        painter.setPen(QPen(colors["border"], 1))
        painter.setBrush(colors["background"])
        painter.drawRoundedRect(card_rect, self.CARD_RADIUS, self.CARD_RADIUS)

        accent_rect = QRect(
            card_rect.left(),
            card_rect.top(),
            self.LEFT_BORDER_WIDTH,
            card_rect.height(),
        )
        painter.fillRect(accent_rect, colors["accent"])

        content_rect = card_rect.adjusted(
            self.CARD_PADDING_X,
            self.CARD_PADDING_Y,
            -self.CARD_PADDING_X,
            -self.CARD_PADDING_Y,
        )
        body_rect = content_rect

        # Use option.font (the view font) — NOT painter.font() (the viewport font,
        # which does not track view.setFont()). This keeps paint consistent with
        # sizeHint, so Ctrl+wheel zoom resizes the glyphs and not just the rows.
        text_font = option.font
        badge_font = self._badge_font(text_font)
        badge_metrics = QFontMetrics(badge_font)
        badge_layout, badge_height = self._layout_badges(body_rect, row.badges, badge_metrics)

        painter.setFont(badge_font)
        for badge, badge_rect in badge_layout:
            badge_colors = self.BADGE_STYLES.get(badge.style, self.BADGE_STYLES["status-ignored"])
            painter.setPen(Qt.NoPen)
            painter.setBrush(badge_colors["background"])
            painter.drawRoundedRect(badge_rect, badge_rect.height() / 2, badge_rect.height() / 2)
            painter.setPen(badge_colors["foreground"])
            painter.drawText(badge_rect, Qt.AlignCenter, badge.text)

        painter.setFont(text_font)
        painter.setPen(self.TEXT_COLOR)
        text_top = body_rect.top() + badge_height
        if badge_height:
            text_top += self.BADGE_TEXT_GAP
        text_rect = QRect(
            body_rect.left(),
            text_top,
            body_rect.width(),
            max(1, body_rect.bottom() - text_top + 1),
        )
        painter.drawText(
            text_rect,
            Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap,
            row.text or " ",
        )

        painter.restore()

    def sizeHint(self, option, index: QModelIndex) -> QSize:
        row = index.data(PreviewListModel.ROW_ROLE)
        if row is None:
            return super().sizeHint(option, index)

        view = self.parent()
        viewport_width = view.viewport().width() if isinstance(view, QListView) else 640
        card_width = max(180, viewport_width - self.OUTER_MARGIN_X * 2)
        body_width = max(
            80,
            card_width - self.CARD_PADDING_X * 2,
        )

        text_metrics = option.fontMetrics
        badge_metrics = QFontMetrics(self._badge_font(option.font))
        _, badge_height = self._layout_badges(
            QRect(0, 0, body_width, 0),
            row.badges,
            badge_metrics,
        )
        text_rect = text_metrics.boundingRect(
            QRect(0, 0, body_width, 10000),
            Qt.TextWordWrap,
            row.text or " ",
        )
        text_height = max(text_metrics.height(), text_rect.height())
        content_height = text_height + badge_height
        if badge_height:
            content_height += self.BADGE_TEXT_GAP
        total_height = (
            self.OUTER_MARGIN_Y * 2
            + self.CARD_PADDING_Y * 2
            + max(content_height, text_metrics.height())
        )
        return QSize(viewport_width, max(self.MIN_ROW_HEIGHT, total_height))

    def _line_colors(self, style: str, is_selected: bool) -> dict[str, QColor]:
        if is_selected:
            return {
                "background": self.SELECTED_BACKGROUND,
                "border": self.SELECTED_BORDER,
                "accent": self.SELECTED_ACCENT,
            }
        return self.LINE_STYLES.get(style, self.LINE_STYLES["default"])

    def _badge_font(self, base_font: QFont) -> QFont:
        badge_font = QFont(base_font)
        if badge_font.pointSizeF() > 0:
            badge_font.setPointSizeF(max(8.0, badge_font.pointSizeF() - 1.0))
        badge_font.setBold(True)
        return badge_font

    def _layout_badges(
        self,
        body_rect: QRect,
        badges: list[PreviewBadge],
        metrics: QFontMetrics,
    ) -> tuple[list[tuple[PreviewBadge, QRect]], int]:
        if not badges:
            return [], 0

        x = body_rect.left()
        y = body_rect.top()
        max_width = max(80, body_rect.width())
        line_height = metrics.height() + self.BADGE_PADDING_Y * 2
        right_edge = x + max_width
        layout: list[tuple[PreviewBadge, QRect]] = []

        for badge in badges:
            badge_width = metrics.horizontalAdvance(badge.text) + self.BADGE_PADDING_X * 2
            if layout and x + badge_width > right_edge:
                x = body_rect.left()
                y += line_height + self.BADGE_GAP_Y

            badge_rect = QRect(x, y, badge_width, line_height)
            layout.append((badge, badge_rect))
            x = badge_rect.right() + 1 + self.BADGE_GAP_X

        height = (y - body_rect.top()) + line_height
        return layout, height
