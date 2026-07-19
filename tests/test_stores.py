from __future__ import annotations

import json

from core.rule_store import RuleStore
from core.settings_store import SettingsStore
from core.shortcut_store import ShortcutStore
from core.view_store import ViewStore
from models.ai_settings import AiSettings
from models.rule_set import NoiseAction, NoiseConfidence, ReplaceRule, RuleSet, ScanRule
from models.shortcut_settings import DEFAULT_SHORTCUTS, ShortcutSettings


def test_rule_store_round_trip_preserves_all_rule_types(isolated_app_storage) -> None:
    rules = RuleSet(
        chapter_rules=[ScanRule(kind="keyword", pattern="序章", description="章节")],
        noise_rules=[
            ScanRule(
                kind="regex",
                pattern=r"广告$",
                confidence=NoiseConfidence.HIGH,
                action=NoiseAction.REMOVE_MATCH,
                description="广告",
            )
        ],
        replace_rules=[ReplaceRule(pattern="--", replacement="——", description="标点")],
    )

    RuleStore().save(rules)
    loaded = RuleStore().load()

    assert loaded == rules


def test_rule_store_falls_back_to_defaults_for_invalid_json(isolated_app_storage) -> None:
    path = isolated_app_storage / "rules.json"
    path.write_text("not json", encoding="utf-8")

    loaded = RuleStore().load()

    assert loaded.chapter_rules
    assert loaded.noise_rules
    assert loaded.replace_rules


def test_settings_store_round_trip_and_invalid_fallback(isolated_app_storage) -> None:
    settings = AiSettings(
        enabled=True,
        base_url="https://api.example.com/v1",
        api_key="secret",
        model="test-model",
        chunk_size=50,
        temperature=0.4,
        extra_instructions="保守",
        system_prompt="system",
        chapter_instruction="chapter",
        noise_instruction="noise",
        replace_instruction="replace",
    )

    SettingsStore().save(settings)
    assert SettingsStore().load() == settings

    (isolated_app_storage / "ai_settings.json").write_text("[]", encoding="utf-8")
    assert SettingsStore().load() == AiSettings()


def test_shortcut_store_merges_defaults_and_round_trips(isolated_app_storage) -> None:
    path = isolated_app_storage / "shortcuts.json"
    path.write_text(json.dumps({"open": "Alt+O"}), encoding="utf-8")

    loaded = ShortcutStore().load()

    assert loaded.get("open") == "Alt+O"
    assert loaded.get("scan") == DEFAULT_SHORTCUTS["scan"]

    settings = ShortcutSettings.with_defaults()
    settings.bindings["export"] = "Alt+S"
    ShortcutStore().save(settings)
    assert ShortcutStore().load().get("export") == "Alt+S"


def test_view_store_persists_window_and_processing_state(isolated_app_storage) -> None:
    store = ViewStore()
    store.save_preview_scale(1.5)
    store.set_window_geometry("geometry")
    store.set_main_splitter_sizes([1, 2, 3])
    store.set_outline_splitter_sizes([4, 5])
    store.set_options({"detect_chapter": False})
    store.set_last_open_dir("C:/books")
    store.set_diff_view(True)

    loaded = ViewStore()

    assert loaded.load_preview_scale() == 1.5
    assert loaded.get_window_geometry() == "geometry"
    assert loaded.get_main_splitter_sizes() == [1, 2, 3]
    assert loaded.get_outline_splitter_sizes() == [4, 5]
    assert loaded.get_options() == {"detect_chapter": False}
    assert loaded.get_last_open_dir() == "C:/books"
    assert loaded.get_diff_view() is True
