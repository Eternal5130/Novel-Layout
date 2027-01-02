from __future__ import annotations

import json
from PySide6.QtCore import QItemSelectionModel
from PySide6.QtWidgets import QFileDialog, QMessageBox

from models.review_item import DetectionKind
from models.rule_set import RuleSet, ScanRule
from ui.rule_manager_dialog import RuleManagerDialog


def test_delete_chapter_title_line_no_popup(qtbot, app_window, tmp_path) -> None:
    source = tmp_path / "dup_title.txt"
    source.write_text("第一章 起点\n第一章 起点\n天色阴暗下来。\n", encoding="utf-8")
    app_window._open_path(source)
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    # Find the duplicate chapter detection
    chapter_detections = [d for d in app_window.detections if d.kind == DetectionKind.CHAPTER]
    assert len(chapter_detections) == 2

    # Delete the second title line directly (NO popup)
    second_title = chapter_detections[1]
    app_window._delete_chapter_title_lines([second_title])
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    assert app_window.document_state.lines == ["第一章 起点", "天色阴暗下来。", ""]
    assert len([d for d in app_window.detections if d.kind == DetectionKind.CHAPTER]) == 1

    # Test undo
    app_window.undo_action.trigger()
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)
    assert len([d for d in app_window.detections if d.kind == DetectionKind.CHAPTER]) == 2


def test_delete_chapter_section_and_merge_no_popup(qtbot, app_window, tmp_path) -> None:
    source = tmp_path / "chapters.txt"
    source.write_text(
        "第一章 开始\n天色微亮。\n第二章 重复章\n重复段落一。\n重复段落二。\n第三章 终局\n全书终了。\n",
        encoding="utf-8",
    )
    app_window._open_path(source)
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    sections = app_window.chapter_sections
    assert len(sections) == 3
    sec2 = sections[1]
    assert "第二章" in sec2.title

    # Delete chapter 2 directly (NO popup)
    app_window._delete_chapter_section(sec2)
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    # Chapter 2 lines should be gone
    assert not any("第二章" in line for line in app_window.document_state.lines)
    assert not any("重复段落" in line for line in app_window.document_state.lines)
    assert len(app_window.chapter_sections) == 2

    # Test undo
    app_window.undo_action.trigger()
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)
    assert len(app_window.chapter_sections) == 3

    # Test merge chapter 2 into chapter 1 directly (NO popup)
    sec2_after_undo = app_window.chapter_sections[1]
    app_window._merge_chapter_into_previous(sec2_after_undo)
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    # Title of chapter 2 is deleted, body lines remain
    assert not any("第二章 重复章" == line for line in app_window.document_state.lines)
    assert any("重复段落一。" in line for line in app_window.document_state.lines)
    assert len(app_window.chapter_sections) == 2


def test_detection_selection_syncs_chapter_list(qtbot, app_window, tmp_path) -> None:
    source = tmp_path / "sync.txt"
    source.write_text(
        "第一章 开始\n天色阴暗。\n第二章 中间\n狂风呼啸。\n第三章 结尾\n一切平静。\n",
        encoding="utf-8",
    )
    app_window._open_path(source)
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    chapter_items = [d for d in app_window.detections if d.kind == DetectionKind.CHAPTER]
    assert len(chapter_items) == 3

    # Selecting line from 2nd chapter syncs list
    app_window._select_chapter_row_for_line(chapter_items[1].line_number)
    assert app_window.chapter_list.currentRow() == 1

    # Selecting line from 3rd chapter syncs list
    app_window._select_chapter_row_for_line(chapter_items[2].line_number)
    assert app_window.chapter_list.currentRow() == 2


def test_export_and_import_rules(monkeypatch, app_window, tmp_path) -> None:
    export_file = tmp_path / "my_rules.json"

    # Test Export
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kwargs: (str(export_file), "JSON"))
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: None)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: None)
    app_window.export_rules()

    assert export_file.exists()
    data = json.loads(export_file.read_text(encoding="utf-8"))
    assert "chapter_rules" in data
    assert "noise_rules" in data
    assert "replace_rules" in data

    # Add a custom rule to the file
    data["noise_rules"].append({
        "kind": "keyword",
        "pattern": "测试导入广告关键词",
        "description": "测试",
        "confidence": "high",
        "action": "remove_line",
    })
    export_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    # Test Import with incremental add (reply == No)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args, **kwargs: (str(export_file), "JSON"))
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.No)
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: None)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: None)

    app_window.import_rules()
    assert any(r.pattern == "测试导入广告关键词" for r in app_window.rule_set.noise_rules)


def test_rule_manager_dialog_import_export(qtbot, monkeypatch, tmp_path) -> None:
    export_file = tmp_path / "rm_rules.json"
    rules = RuleSet(
        chapter_rules=[],
        noise_rules=[ScanRule(kind="keyword", pattern="测试规则A", description="A")],
        replace_rules=[],
    )
    dialog = RuleManagerDialog(rules)
    qtbot.addWidget(dialog)

    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kwargs: (str(export_file), "JSON"))
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: None)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: None)
    dialog._on_export()

    assert export_file.exists()
    data = json.loads(export_file.read_text(encoding="utf-8"))
    assert len(data["noise_rules"]) == 1
    assert data["noise_rules"][0]["pattern"] == "测试规则A"

    # Modify export file to add another rule
    data["noise_rules"].append({
        "kind": "keyword",
        "pattern": "测试规则B",
        "description": "B",
    })
    export_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    # Import incrementally into dialog
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args, **kwargs: (str(export_file), "JSON"))
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.No)
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: None)
    dialog._on_import()

    current_rules = dialog._noise_tab.get_rules()
    assert len(current_rules) == 2
    patterns = [r.pattern for r in current_rules]
    assert "测试规则A" in patterns
    assert "测试规则B" in patterns


def test_batch_delete_chapter_sections(qtbot, app_window, tmp_path) -> None:
    source = tmp_path / "batch_chapters.txt"
    source.write_text(
        "第一章 留着\n内容一。\n第二章 删掉A\n内容A。\n第三章 删掉B\n内容B。\n第四章 留着\n内容四。\n",
        encoding="utf-8",
    )
    app_window._open_path(source)
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    sections = app_window.chapter_sections
    assert len(sections) == 4
    # Delete chapter 2 and chapter 3
    sec2 = sections[1]
    sec3 = sections[2]
    app_window._delete_chapter_sections([sec2, sec3])
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    assert len(app_window.chapter_sections) == 2
    assert not any("删掉A" in line for line in app_window.document_state.lines)
    assert not any("删掉B" in line for line in app_window.document_state.lines)
    assert any("第一章" in line for line in app_window.document_state.lines)
    assert any("第四章" in line for line in app_window.document_state.lines)

    # Undo
    app_window.undo_action.trigger()
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)
    assert len(app_window.chapter_sections) == 4


class MockAction:
    def __init__(self, text: str):
        self._text = text
        self._enabled = True

    def text(self) -> str:
        return self._text

    def setEnabled(self, enabled: bool) -> None:
        self._enabled = enabled


class MockMenu:
    chosen_pattern: str = ""
    last_actions: list[str] = []

    def __init__(self, *args, **kwargs):
        self._actions: list[MockAction] = []

    def addAction(self, text: str) -> MockAction:
        act = MockAction(text)
        self._actions.append(act)
        MockMenu.last_actions.append(text)
        return act

    def addSeparator(self) -> None:
        pass

    def addMenu(self, title: str) -> MockMenu:
        return MockMenu()

    def exec(self, *args, **kwargs) -> MockAction | None:
        for act in self._actions:
            if MockMenu.chosen_pattern and MockMenu.chosen_pattern in act.text():
                return act
        return None


def test_chapter_list_multi_selection_batch_delete(qtbot, monkeypatch, app_window, tmp_path) -> None:
    source = tmp_path / "multi_list.txt"
    source.write_text(
        "第一章 留着\n内容一。\n第二章 待删A\n内容A。\n第三章 待删B\n内容B。\n第四章 留着\n内容四。\n",
        encoding="utf-8",
    )
    app_window._open_path(source)
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    # Multi-select items in chapter_list
    assert app_window.chapter_list.count() == 4
    app_window.chapter_list.clearSelection()
    app_window.chapter_list.item(1).setSelected(True)
    app_window.chapter_list.item(2).setSelected(True)

    selected = app_window.chapter_list.selectedItems()
    assert len(selected) == 2

    MockMenu.chosen_pattern = "批量删除章节"
    MockMenu.last_actions = []
    monkeypatch.setattr("ui.app_window.QMenu", MockMenu)

    app_window._show_chapter_list_context_menu(app_window.chapter_list.visualItemRect(app_window.chapter_list.item(1)).center())
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    assert "批量删除章节" in MockMenu.last_actions
    assert len(app_window.chapter_sections) == 2


def test_detection_table_batch_delete_chapters(qtbot, monkeypatch, app_window, tmp_path) -> None:
    source = tmp_path / "dup_chaps.txt"
    source.write_text(
        "第一章 留着\n天色微亮。\n第二章 待删A\n狂风呼啸。\n第三章 待删B\n暴雨倾盆。\n第四章 留着\n一切平静。\n",
        encoding="utf-8",
    )
    app_window._open_path(source)
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    # Select chapter 2 and chapter 3 rows in detection table
    app_window.detection_table.clearSelection()
    selection_model = app_window.detection_table.selectionModel()
    # Find rows for chapter 2 and chapter 3
    rows_to_select = []
    for r in range(app_window.detection_filter_proxy_model.rowCount()):
        source_row = app_window.detection_filter_proxy_model.mapToSource(
            app_window.detection_filter_proxy_model.index(r, 0)
        ).row()
        det = app_window.detection_table_model.detection_at(source_row)
        if det is not None and ("待删A" in det.text or "待删B" in det.text):
            rows_to_select.append(r)

    assert len(rows_to_select) == 2
    for r in rows_to_select:
        idx = app_window.detection_filter_proxy_model.index(r, 0)
        selection_model.select(idx, QItemSelectionModel.Select | QItemSelectionModel.Rows)

    MockMenu.chosen_pattern = "批量删除章节"
    MockMenu.last_actions = []
    monkeypatch.setattr("ui.app_window.QMenu", MockMenu)

    click_idx = app_window.detection_filter_proxy_model.index(rows_to_select[0], 0)
    app_window._show_detection_table_context_menu(app_window.detection_table.visualRect(click_idx).center())
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    assert "批量删除标题行" in MockMenu.last_actions
    assert "批量删除章节" in MockMenu.last_actions
    assert len(app_window.chapter_sections) == 2
    assert not any("待删A" in line for line in app_window.document_state.lines)
    assert not any("待删B" in line for line in app_window.document_state.lines)
    assert any("第一章 留着" in line for line in app_window.document_state.lines)
    assert any("第四章 留着" in line for line in app_window.document_state.lines)


def test_detection_table_right_click_unselected_row_activates_menu(qtbot, monkeypatch, app_window, tmp_path) -> None:
    source = tmp_path / "single_click.txt"
    source.write_text("第一章 开始\n天色阴暗下来。\n第二章 待删\n狂风呼啸不停。\n", encoding="utf-8")
    app_window._open_path(source)
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    # Ensure table has clear selection initially
    app_window.detection_table.clearSelection()
    assert len(app_window.detection_table.selectionModel().selectedRows()) == 0

    MockMenu.chosen_pattern = "删除章节"
    MockMenu.last_actions = []
    monkeypatch.setattr("ui.app_window.QMenu", MockMenu)

    # Right-click directly on the unselected second chapter row
    idx = app_window.detection_filter_proxy_model.index(1, 0)
    pos = app_window.detection_table.visualRect(idx).center()
    app_window._show_detection_table_context_menu(pos)
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    # Verify that the right-click successfully selected the row and provided action
    assert "删除章节" in MockMenu.last_actions
    assert len(app_window.chapter_sections) == 1
    assert not any("第二章 待删" in line for line in app_window.document_state.lines)


def test_source_preview_context_menu_delete_chapter_uses_clicked_line(qtbot, monkeypatch, app_window, tmp_path) -> None:
    source = tmp_path / "preview_delete.txt"
    source.write_text("第一章 保留\n天色微亮。\n第二章 目标删除\n狂风呼啸。\n", encoding="utf-8")
    app_window._open_path(source)
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    # Focus on line 3 (Chapter 2)
    app_window._focus_line_for_edit(3, switch_to_source_preview=True)
    app_window.show()
    app_window.source_preview_view.doItemsLayout()

    MockMenu.chosen_pattern = "删除当前章节"
    MockMenu.last_actions = []
    monkeypatch.setattr("ui.app_window.QMenu", MockMenu)

    # Right click on the first visible row in Chapter 2 preview (line 3)
    model_idx = app_window.source_preview_model.index(0, 0)
    pos = app_window.source_preview_view.visualRect(model_idx).center()

    app_window._show_source_preview_context_menu(pos)
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    # Should delete Chapter 2, NOT Chapter 1
    assert len(app_window.chapter_sections) == 1
    assert any("第一章 保留" in line for line in app_window.document_state.lines)
    assert not any("第二章 目标删除" in line for line in app_window.document_state.lines)


def test_import_invalid_json_format_graceful_handling(monkeypatch, app_window, tmp_path) -> None:
    bad_file = tmp_path / "bad_rules.json"
    bad_file.write_text("[1, 2, 3]", encoding="utf-8")  # Non-dict JSON

    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args, **kwargs: (str(bad_file), "JSON"))
    captured_critical = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: captured_critical.append(args))

    app_window.import_rules()
    assert len(captured_critical) == 1


def test_noise_rules_improved_safety() -> None:
    from core.noise_scan_service import NoiseScanService
    from core.rule_store import RuleStore
    from pathlib import Path
    from models.document_state import DocumentState

    rule_set = RuleStore().load()
    scanner = NoiseScanService(rule_set.noise_rules)

    # 1. Test that legitimate text is NOT matched
    safe_lines = [
        "他在军中威信-一向极高",
        "主角此时暗中密切关注着他的动向。",
        "参考作者在战史论坛下载的笔记资料。",
        "院子里养了七猫一狗。",
        "老者顺手掌阅了一遍案宗。",
        "这是以最快更新速度冲出去的战马。",
        "“快回屋看书啦。”母亲催促道。",
        "这是一套全本小说。",
        "个人属性：威信：100点",
        "最快更新的纪录被打破了。",
        "这把武器（拥有全服更新最快的攻速），售价极高。",
        "（该设想参考了各大中文小说网的流行设定）",
    ]
    doc_safe = DocumentState(source_path=Path("safe.txt"), encoding="utf-8", lines=safe_lines)
    hits = scanner.detect(doc_safe)
    assert len(hits) == 0, f"Expected 0 hits on safe lines, got: {hits}"

    # 2. Test that real ads ARE matched (including Chinese-adjacent URLs and APP downloads)
    ad_lines = [
        "关注微信公众号：book_reader",
        "本站提供笔趣阁无弹窗免费阅读",
        "（下载APP免费阅读）",
        "天色微亮。（PS：求月票！）",
        "请访问wap.faloo.com观看小说",
        "请登录biquge.com阅读最新内容",
        "下载七猫APP免费看书",
        "番茄小说客户端下载",
        "飘天文学最新小说发布",
        "请登录看书啦网阅读全文",
        "全网最快更新章节：第10章",
        "加威信：abc1234",
    ]
    doc_ads = DocumentState(source_path=Path("ads.txt"), encoding="utf-8", lines=ad_lines)
    ad_hits = scanner.detect(doc_ads)
    hit_lines = {h.line_number for h in ad_hits}
    for line_idx in range(1, len(ad_lines) + 1):
        assert line_idx in hit_lines, f"Line {line_idx} ({ad_lines[line_idx-1]}) was expected to hit noise scanner"


def test_detection_table_right_click_noise_item_does_not_show_delete_chapter(qtbot, monkeypatch, app_window, tmp_path) -> None:
    source = tmp_path / "noise_click.txt"
    source.write_text("第一章 开始\n笔趣阁 www.biquge.com 精彩免费阅读\n一切平静。\n", encoding="utf-8")
    app_window._open_path(source)
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    # Table should have Chapter 1 and Noise item
    noise_rows = []
    for r in range(app_window.detection_filter_proxy_model.rowCount()):
        source_row = app_window.detection_filter_proxy_model.mapToSource(
            app_window.detection_filter_proxy_model.index(r, 0)
        ).row()
        det = app_window.detection_table_model.detection_at(source_row)
        if det is not None and det.kind != DetectionKind.CHAPTER:
            noise_rows.append(r)

    assert len(noise_rows) >= 1
    click_idx = app_window.detection_filter_proxy_model.index(noise_rows[0], 0)
    pos = app_window.detection_table.visualRect(click_idx).center()

    MockMenu.chosen_pattern = ""
    MockMenu.last_actions = []
    monkeypatch.setattr("ui.app_window.QMenu", MockMenu)

    app_window._show_detection_table_context_menu(pos)

    # "删除章节" and "删除标题行" MUST NOT appear for noise items
    assert "删除章节" not in MockMenu.last_actions
    assert "批量删除章节" not in MockMenu.last_actions
    assert "删除标题行" not in MockMenu.last_actions
    assert "确认" in MockMenu.last_actions


def test_rule_store_merge_rules_deduplicates_by_pattern() -> None:
    from core.rule_store import RuleStore
    from models.rule_set import ReplaceRule, RuleSet, ScanRule

    store = RuleStore()
    base = RuleSet(
        chapter_rules=[ScanRule(kind="regex", pattern="第.+章")],
        noise_rules=[ScanRule(kind="keyword", pattern="广告A")],
        replace_rules=[ReplaceRule(pattern="广告B", replacement="")],
    )
    incoming = RuleSet(
        chapter_rules=[
            ScanRule(kind="regex", pattern="第.+章"),  # Duplicate
            ScanRule(kind="regex", pattern="卷.+"),    # New
        ],
        noise_rules=[
            ScanRule(kind="keyword", pattern="广告A"),  # Duplicate
            ScanRule(kind="keyword", pattern="广告C"),  # New
        ],
        replace_rules=[
            ReplaceRule(pattern="广告B", replacement="新替换"),  # Duplicate pattern
            ReplaceRule(pattern="广告D", replacement=""),      # New
        ],
    )

    added = store.merge_rules(base, incoming)
    assert added == 3  # 1 chapter, 1 noise, 1 replace
    assert len(base.chapter_rules) == 2
    assert len(base.noise_rules) == 2
    assert len(base.replace_rules) == 2
    # Verify the first replace rule kept its original replacement
    assert base.replace_rules[0].replacement == ""


def test_rule_store_from_dict_validates_and_filters_invalid_regex() -> None:
    from core.rule_store import RuleStore

    store = RuleStore()
    raw_data = {
        "chapter_rules": [
            {"kind": "regex", "pattern": "第.+章", "enabled": True},
            {"kind": "regex", "pattern": "第[0-9+章", "enabled": True},  # Broken regex
            {"kind": "keyword", "pattern": "", "enabled": True},         # Empty pattern
        ],
        "noise_rules": [
            {"kind": "keyword", "pattern": "正常广告", "enabled": True},
            {"kind": "regex", "pattern": "*(?invalid)", "enabled": True},  # Broken regex
        ],
        "replace_rules": [
            {"pattern": "---", "replacement": "——", "enabled": True},
            {"pattern": "([a-z+", "replacement": "", "enabled": True},    # Broken regex
        ],
    }
    rule_set = store.from_dict(raw_data)
    assert len(rule_set.chapter_rules) == 1
    assert rule_set.chapter_rules[0].pattern == "第.+章"
    assert len(rule_set.noise_rules) == 1
    assert rule_set.noise_rules[0].pattern == "正常广告"
    assert len(rule_set.replace_rules) == 1
    assert rule_set.replace_rules[0].pattern == "---"






def test_auto_confirm_safety_valve_in_app_window(qtbot, app_window, tmp_path) -> None:
    from models.review_item import DetectionStatus

    source = tmp_path / "safety_valve.txt"
    long_body = (
        "他推开门走进风雪里，看着远方渐渐亮起的灯火，心里忽然想起很多年前那个夏天的夜晚，"
        "所有熟悉的声音仿佛又回到了耳边，连屋檐滴水的节奏都和当年一模一样，直到街角的钟声敲响才让他回过神来。笔趣阁"
    )
    source.write_text(
        f"第一章 起点\nQq裙⁷⁵⨀⑨⑤4三零\n第5章 笔趣阁风波\n{long_body}\n",
        encoding="utf-8",
    )
    app_window.auto_confirm_noise_checkbox.setChecked(True)
    app_window._open_path(source)
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    by_line = {
        (item.kind, item.line_number): item
        for item in app_window.detections
    }
    assert by_line[(DetectionKind.NOISE, 2)].status is DetectionStatus.CONFIRMED
    assert by_line[(DetectionKind.NOISE, 3)].status is DetectionStatus.PENDING
    assert "⚠" in by_line[(DetectionKind.NOISE, 3)].reason
    assert by_line[(DetectionKind.NOISE, 4)].status is DetectionStatus.PENDING
    assert "⚠" in by_line[(DetectionKind.NOISE, 4)].reason
    assert "拦截 2 条高风险未自动确认" in app_window.statusBar().currentMessage()


def test_source_preview_context_menu_add_and_remove_chapter_survives_rescan(qtbot, monkeypatch, app_window, tmp_path) -> None:
    from models.review_item import DetectionStatus

    source = tmp_path / "manual_chapter.txt"
    source.write_text(
        "第一章 起点\n普通正文。\n隐藏小节标题\n后续内容。\n",
        encoding="utf-8",
    )
    app_window._open_path(source)
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)
    assert [sec.title for sec in app_window.chapter_sections] == ["第一章 起点"]

    app_window._focus_line_for_edit(3, switch_to_source_preview=True)
    app_window.show()
    app_window.source_preview_view.doItemsLayout()

    # Find row index for line 3 in source preview model
    target_row = next(
        row for row in range(app_window.source_preview_model.rowCount())
        if app_window.source_preview_model.row_at(row).line_number == 3
    )
    model_idx = app_window.source_preview_model.index(target_row, 0)
    pos = app_window.source_preview_view.visualRect(model_idx).center()

    MockMenu.chosen_pattern = "添加到章节目录"
    MockMenu.last_actions = []
    monkeypatch.setattr("ui.app_window.QMenu", MockMenu)
    app_window._show_source_preview_context_menu(pos)

    assert "添加到章节目录" in MockMenu.last_actions
    assert [sec.title for sec in app_window.chapter_sections] == ["第一章 起点", "隐藏小节标题"]
    manual_det = next(d for d in app_window.detections if d.kind == DetectionKind.CHAPTER and d.line_number == 3)
    assert manual_det.rule_kind == "manual"
    assert manual_det.status is DetectionStatus.CONFIRMED

    # Re-scan must keep the manually added chapter
    app_window.refresh_detection_results()
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)
    assert [sec.title for sec in app_window.chapter_sections] == ["第一章 起点", "隐藏小节标题"]

    # Right-click again and remove from chapter directory
    target_row = next(
        row for row in range(app_window.source_preview_model.rowCount())
        if app_window.source_preview_model.row_at(row).line_number == 3
    )
    model_idx = app_window.source_preview_model.index(target_row, 0)
    pos = app_window.source_preview_view.visualRect(model_idx).center()
    MockMenu.chosen_pattern = "从章节目录移除"
    MockMenu.last_actions = []
    app_window._show_source_preview_context_menu(pos)

    assert "从章节目录移除" in MockMenu.last_actions
    assert [sec.title for sec in app_window.chapter_sections] == ["第一章 起点"]
    assert not any(d.kind == DetectionKind.CHAPTER and d.line_number == 3 for d in app_window.detections)


def test_detection_anomaly_checkbox_filters_discontinuous_list_headings(qtbot, app_window, tmp_path) -> None:
    source = tmp_path / "anomaly_filter.txt"
    source.write_text(
        "第一章 启程\n正文。\n"
        "第二章 赶路\n正文。\n"
        "第三章 遇袭\n正文。\n"
        "第四章 脱险\n正文。\n"
        "第五章 落脚\n"
        "1：甲路线\n"
        "2：乙路线\n"
        "3：丙路线\n"
        "第六章 破晓\n正文。\n",
        encoding="utf-8",
    )
    app_window._open_path(source)
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    assert "异常 3" in app_window.detection_filter_summary_label.text()
    app_window.detection_anomaly_checkbox.setChecked(True)
    visible_texts = [
        app_window.detection_table_model.detection_at(
            app_window.detection_filter_proxy_model.mapToSource(
                app_window.detection_filter_proxy_model.index(row, 0)
            ).row()
        ).text
        for row in range(app_window.detection_filter_proxy_model.rowCount())
    ]
    assert visible_texts == ["1：甲路线", "2：乙路线", "3：丙路线"]
    assert not app_window.detection_dup_checkbox.isChecked()


def test_ignoring_anomalous_chapter_recomputes_and_clears_counter(qtbot, app_window, tmp_path) -> None:
    source = tmp_path / "anomaly_ignore.txt"
    source.write_text(
        "第一章 A\n正文。\n"
        "第二章 B\n正文。\n"
        "第三章 C\n正文。\n"
        "第四章 D\n正文。\n"
        "第五章 E\n正文。\n"
        "1：误判项\n正文。\n"
        "第六章 F\n正文。\n",
        encoding="utf-8",
    )
    app_window._open_path(source)
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    assert "异常 1" in app_window.detection_filter_summary_label.text()
    app_window.detection_anomaly_checkbox.setChecked(True)
    assert app_window.detection_filter_proxy_model.rowCount() == 1

    app_window.detection_table.selectRow(0)
    app_window.ignore_selected_detection()

    assert app_window.detection_filter_proxy_model.rowCount() == 0
    assert "异常" not in app_window.detection_filter_summary_label.text()
    # Normal chapters stay clean
    assert all(not d.anomaly_reason for d in app_window.detections if d.kind == DetectionKind.CHAPTER)


def test_adding_line_to_chapters_ignores_confirmed_remove_line_noise(qtbot, app_window, tmp_path) -> None:
    from core.layout_processor import LayoutProcessor
    from models.processed_document import LayoutOptions
    from models.review_item import DetectionItem, DetectionStatus
    from models.rule_set import NoiseAction, NoiseConfidence

    source = tmp_path / "manual_chapter_noise.txt"
    source.write_text(
        "第一章 起点\n正文。\n特别番外 笔趣阁风波\n后续内容。\n",
        encoding="utf-8",
    )
    app_window._open_path(source)
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    # Simulate an additional confirmed REMOVE_LINE noise detection on line 3
    # alongside the scanned PENDING hit from "笔趣阁".
    noise_item = DetectionItem(
        kind=DetectionKind.NOISE,
        line_number=3,
        text="特别番外 笔趣阁风波",
        reason="笔趣阁",
        status=DetectionStatus.CONFIRMED,
        matched_text="笔趣阁",
        confidence=NoiseConfidence.HIGH,
        action=NoiseAction.REMOVE_LINE,
    )
    app_window.detections.append(noise_item)

    app_window._add_lines_to_chapters([3])

    line3_noise = [
        d for d in app_window.detections
        if d.kind == DetectionKind.NOISE and d.line_number == 3 and d.action == NoiseAction.REMOVE_LINE
    ]
    assert len(line3_noise) == 2
    assert all(d.status is DetectionStatus.IGNORED for d in line3_noise)
    assert "已自动忽略 2 条同行整行删除冗余" in app_window.statusBar().currentMessage()
    processed = LayoutProcessor().apply(
        app_window.document_state,
        app_window.detections,
        LayoutOptions(),
    )
    assert [sec.title for sec in processed.chapters] == ["第一章 起点", "特别番外 笔趣阁风波"]


def test_adding_line_to_chapters_ignores_pending_remove_line_noise_and_blocks_batch_confirm(
    qtbot, app_window, tmp_path
) -> None:
    from models.review_item import DetectionStatus
    from models.rule_set import NoiseAction

    source = tmp_path / "manual_chapter_pending_noise.txt"
    source.write_text(
        "第一章 起点\n正文。\n特别番外 笔趣阁风波\n后续内容。\n",
        encoding="utf-8",
    )
    app_window._open_path(source)
    qtbot.waitUntil(lambda: not app_window._busy, timeout=5000)

    scanned_noise = next(
        d for d in app_window.detections
        if d.kind == DetectionKind.NOISE and d.line_number == 3 and d.action == NoiseAction.REMOVE_LINE
    )
    assert scanned_noise.status is DetectionStatus.PENDING

    app_window._add_lines_to_chapters([3])
    assert scanned_noise.status is DetectionStatus.IGNORED
    assert "已自动忽略 1 条同行整行删除冗余" in app_window.statusBar().currentMessage()

    app_window._batch_change_status(DetectionKind.NOISE, DetectionStatus.CONFIRMED)
    assert scanned_noise.status is DetectionStatus.IGNORED
