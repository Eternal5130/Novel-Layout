from __future__ import annotations

from dataclasses import dataclass, field


# Each entry: action_id -> (display label, default key sequence).
# The display label is shown in the customization dialog; the key sequence uses
# Qt's portable QKeySequence string form (e.g. "Ctrl+O", "F5", "Return").
SHORTCUT_DEFS: list[tuple[str, str, str]] = [
    ("open", "打开文件", "Ctrl+O"),
    ("scan", "重新扫描", "F5"),
    ("apply", "执行整理", "Ctrl+R"),
    ("export", "导出 TXT", "Ctrl+S"),
    ("rules", "规则管理", "Ctrl+M"),
    ("undo", "撤销", "Ctrl+Z"),
    ("redo", "重做", "Ctrl+Y"),
    ("confirm_detection", "确认识别结果（识别表格内）", "Return"),
    ("ignore_detection", "忽略识别结果（识别表格内）", "Delete"),
    ("reset_detection", "重置识别结果（识别表格内）", "Backspace"),
]

DEFAULT_SHORTCUTS: dict[str, str] = {key: seq for key, _, seq in SHORTCUT_DEFS}
SHORTCUT_LABELS: dict[str, str] = {key: label for key, label, _ in SHORTCUT_DEFS}


@dataclass(slots=True)
class ShortcutSettings:
    """User-configurable keyboard shortcuts, keyed by action id."""

    bindings: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_SHORTCUTS))

    def get(self, action_id: str) -> str:
        return self.bindings.get(action_id, DEFAULT_SHORTCUTS.get(action_id, ""))

    @classmethod
    def with_defaults(cls) -> "ShortcutSettings":
        return cls(bindings=dict(DEFAULT_SHORTCUTS))
