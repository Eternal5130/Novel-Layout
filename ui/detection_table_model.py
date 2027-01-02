from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QStyledItemDelegate, QStyleOptionViewItem

from models.review_item import DetectionItem, DetectionKind
from ui import tokens

_WARN_BG = QColor(tokens.WARN_BG)
_ANOMALY_BG = QColor(tokens.LINE_PENDING_BG)


class DetectionTableModel(QAbstractTableModel):
    HEADERS = ("类型", "状态", "可信度", "内容预览")

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._detections: list[DetectionItem] = []

    def set_detections(self, detections: list[DetectionItem]) -> None:
        self.beginResetModel()
        self._detections = detections
        self.endResetModel()

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._detections)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self.HEADERS)

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        if not index.isValid():
            return None

        detection = self._detections[index.row()]
        column = index.column()
        has_warn = "⚠" in detection.reason
        has_anomaly = bool(detection.anomaly_reason)

        if role == Qt.DisplayRole:
            if column == 0:
                return detection.kind.label
            if column == 1:
                return detection.status.label
            if column == 2:
                return detection.confidence.label if detection.kind == DetectionKind.NOISE else ""
            if column == 3:
                prefix = ""
                if has_warn and has_anomaly:
                    prefix = "⚠ [异常] "
                elif has_warn:
                    prefix = "⚠ "
                elif has_anomaly:
                    prefix = "[异常] "
                return f"{prefix}{detection.text}"

        if role == Qt.BackgroundRole:
            if has_warn:
                return _WARN_BG
            if has_anomaly:
                return _ANOMALY_BG

        if role == Qt.TextAlignmentRole:
            if column in (0, 1, 2):
                return int(Qt.AlignCenter)
            return int(Qt.AlignLeft | Qt.AlignVCenter)

        if role == Qt.ToolTipRole:
            parts: list[str] = []
            if has_anomaly:
                parts.append(f"异常提示：{detection.anomaly_reason}")
            parts.append(detection.reason if detection.reason else detection.text)
            if detection.rule_pattern:
                parts.append(f"规则：{detection.rule_pattern}")
            if detection.rule_description:
                parts.append(f"说明：{detection.rule_description}")
            if detection.matched_text:
                parts.append(f"命中片段：{detection.matched_text}")
            if detection.kind == DetectionKind.NOISE:
                parts.append(f"可信度：{detection.confidence.label}")
                parts.append(f"处理方式：{detection.action.label}")
            return "\n".join(parts)

        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.DisplayRole):
        if role == Qt.DisplayRole:
            if orientation == Qt.Horizontal and 0 <= section < len(self.HEADERS):
                return self.HEADERS[section]
            return super().headerData(section, orientation, role)
        if role == Qt.TextAlignmentRole and orientation == Qt.Horizontal:
            return int(Qt.AlignCenter)
        return None

    def detection_at(self, row: int) -> DetectionItem | None:
        if 0 <= row < len(self._detections):
            return self._detections[row]
        return None

    def refresh_row(self, row: int) -> None:
        if 0 <= row < len(self._detections):
            top_left = self.index(row, 0)
            bottom_right = self.index(row, len(self.HEADERS) - 1)
            self.dataChanged.emit(top_left, bottom_right, [Qt.DisplayRole, Qt.ToolTipRole, Qt.BackgroundRole, Qt.ForegroundRole])


class DetectionFilterProxyModel(QSortFilterProxyModel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._query = ""
        self._kind_filter: str | None = None
        self._status_filter: str | None = None
        self._confidence_filter: str | None = None
        self._dup_only: bool = False
        self._anomaly_only: bool = False
        self.setFilterCaseSensitivity(Qt.CaseInsensitive)

    def _invalidate_filter(self) -> None:
        if hasattr(self, "beginFilterChange") and hasattr(self, "endFilterChange"):
            self.beginFilterChange()
            self.endFilterChange(QSortFilterProxyModel.Direction.Rows)
        else:
            self.invalidateFilter()

    def set_query(self, query: str) -> None:
        normalized = query.strip().lower()
        if normalized == self._query:
            return
        self._query = normalized
        self._invalidate_filter()

    def set_kind_filter(self, kind: str | None) -> None:
        if kind == self._kind_filter:
            return
        self._kind_filter = kind
        self._invalidate_filter()

    def set_status_filter(self, status: str | None) -> None:
        if status == self._status_filter:
            return
        self._status_filter = status
        self._invalidate_filter()

    def set_confidence_filter(self, confidence: str | None) -> None:
        if confidence == self._confidence_filter:
            return
        self._confidence_filter = confidence
        self._invalidate_filter()

    def set_dup_only(self, enabled: bool) -> None:
        if enabled == self._dup_only:
            return
        self._dup_only = enabled
        self._invalidate_filter()

    def set_anomaly_only(self, enabled: bool) -> None:
        if enabled == self._anomaly_only:
            return
        self._anomaly_only = enabled
        self._invalidate_filter()

    def refresh_filter(self) -> None:
        self._invalidate_filter()

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        model = self.sourceModel()
        if model is None:
            return True

        detection = model.detection_at(source_row)
        if detection is None:
            return True

        if self._kind_filter is not None and detection.kind.value != self._kind_filter:
            return False

        if self._status_filter is not None and detection.status.value != self._status_filter:
            return False

        if self._confidence_filter is not None:
            if detection.kind != DetectionKind.NOISE or detection.confidence.value != self._confidence_filter:
                return False

        if self._dup_only and (detection.kind != DetectionKind.CHAPTER or "⚠" not in detection.reason):
            return False

        if self._anomaly_only and (detection.kind != DetectionKind.CHAPTER or not detection.anomaly_reason):
            return False

        if self._query:
            for column in range(model.columnCount()):
                index = model.index(source_row, column, source_parent)
                value = model.data(index, Qt.DisplayRole)
                if value is not None and self._query in str(value).lower():
                    return True
            return False

        return True


class DetectionTableDelegate(QStyledItemDelegate):
    """Keep warn-row foreground fixed under hover and selection."""

    def initStyleOption(self, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        super().initStyleOption(option, index)
        fg = index.data(Qt.ForegroundRole)
        if fg is not None:
            option.palette.setColor(option.palette.ColorRole.Text, fg)
