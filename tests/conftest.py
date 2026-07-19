from __future__ import annotations

import os
from pathlib import Path

import pytest


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def isolated_app_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirect mutable application settings while preserving current rules."""
    import core.rule_store as rule_store
    import core.settings_store as settings_store
    import core.shortcut_store as shortcut_store
    import core.view_store as view_store

    current_rules = Path(__file__).resolve().parent.parent / "rules.json"
    rules_path = tmp_path / "rules.json"
    rules_path.write_bytes(current_rules.read_bytes())

    monkeypatch.setattr(rule_store, "_RULES_PATH", rules_path)
    monkeypatch.setattr(settings_store, "_SETTINGS_PATH", tmp_path / "ai_settings.json")
    monkeypatch.setattr(shortcut_store, "_SHORTCUTS_PATH", tmp_path / "shortcuts.json")
    monkeypatch.setattr(view_store, "_VIEW_SETTINGS_PATH", tmp_path / "view_settings.json")
    return tmp_path


@pytest.fixture
def app_window(qtbot, isolated_app_storage):
    from ui.app_window import AppWindow

    window = AppWindow()
    qtbot.addWidget(window)
    window.show()
    yield window
    if window._busy:
        window._request_cancel()
    window.thread_pool.waitForDone(5000)
    window.close()
