from __future__ import annotations

import pytest

from core.cancellation import OperationCancelled
from core.noise_scan_service import NoiseScanService
from models.document_state import DocumentState
from models.rule_set import NoiseAction, NoiseConfidence, ScanRule


def _document(text: str) -> DocumentState:
    return DocumentState.from_text(text, source_path=None, encoding="UTF-8")


def test_default_rules_detect_urls_case_insensitively() -> None:
    items = NoiseScanService().detect(
        _document("正文\n访问 HTTPS://example.com\n镜像 WWW.example.com")
    )

    assert [(item.line_number, item.matched_text) for item in items] == [
        (2, "HTTPS://"),
        (3, "WWW."),
    ]


def test_returns_all_same_line_hits_in_rule_order_with_metadata() -> None:
    rules = [
        ScanRule(
            kind="keyword",
            pattern="广告A",
            description="广告 A",
            confidence="high",
            action="remove_match",
        ),
        ScanRule(kind="regex", pattern=r"广告B+", description="广告 B"),
    ]

    items = NoiseScanService(rules).detect_line_all(7, "  正文广告A中间广告BBB结束  ")

    assert [item.matched_text for item in items] == ["广告A", "广告BBB"]
    assert [item.rule_index for item in items] == [0, 1]
    assert items[0].text == "正文广告A中间广告BBB结束"
    assert items[0].confidence is NoiseConfidence.HIGH
    assert items[0].action is NoiseAction.REMOVE_MATCH
    assert items[0].reason == "匹配冗余内容规则：广告 A"


def test_ignores_disabled_empty_and_unsafe_rules() -> None:
    service = NoiseScanService(
        [
            ScanRule(kind="keyword", pattern="广告", enabled=False),
            ScanRule(kind="regex", pattern=""),
            ScanRule(kind="regex", pattern=r"(a+)+$"),
        ]
    )

    assert service.detect_line_all(1, "广告 aaaaa") == []
    assert service.detect_line(1, "广告 aaaaa") is None


def test_reports_progress_and_honors_cancellation() -> None:
    document = _document("\n".join(["正文"] * 1000))
    progress: list[tuple[int, int]] = []
    service = NoiseScanService([])

    service.detect(document, progress_cb=lambda current, total: progress.append((current, total)))
    assert progress == [(1000, 1000)]

    with pytest.raises(OperationCancelled):
        service.detect(document, should_cancel=lambda: True)


def test_detects_obfuscated_noise_without_duplicating_same_raw_bracket_span() -> None:
    rules = [
        ScanRule(
            kind="regex",
            pattern=r"（[^）]*笔趣阁[^）]*）",
            action="remove_match",
            confidence="high",
            description="中文括号广告",
        ),
        ScanRule(
            kind="regex",
            pattern=r"\([^\)]*笔趣阁[^\)]*\)",
            action="remove_match",
            confidence="high",
            description="英文括号广告",
        ),
        ScanRule(
            kind="keyword",
            pattern="一秒记住",
            confidence="high",
            description="口头广告",
        ),
    ]
    scanner = NoiseScanService(rules)

    normal_hits = scanner.detect_line_all(1, "正文（笔趣阁）结束")
    assert len(normal_hits) == 1
    assert normal_hits[0].matched_text == "（笔趣阁）"

    zw_hits = scanner.detect_line_all(2, "正文（笔\u200b趣\u200b阁）结束")
    assert len(zw_hits) == 1
    assert zw_hits[0].matched_text == "（笔\u200b趣\u200b阁）"
    assert "去混淆匹配" in zw_hits[0].reason

    html_hits = scanner.detect_line_all(3, "一&#160;秒&#160;记&#160;住本站")
    assert len(html_hits) == 1
    assert html_hits[0].matched_text == "一&#160;秒&#160;记&#160;住"


def test_auto_confirm_safety_valve_blocks_chapter_and_long_body_lines() -> None:
    from core.noise_scan_service import apply_auto_confirm_noise
    from models.review_item import DetectionItem, DetectionKind, DetectionStatus

    chapter = DetectionItem(
        kind=DetectionKind.CHAPTER,
        line_number=1,
        text="第5章 笔趣阁风波",
        reason="章节",
    )
    chapter_noise = DetectionItem(
        kind=DetectionKind.NOISE,
        line_number=1,
        text="第5章 笔趣阁风波",
        reason="冗余",
        matched_text="笔趣阁",
        confidence=NoiseConfidence.HIGH,
        action=NoiseAction.REMOVE_LINE,
    )
    long_body_noise = DetectionItem(
        kind=DetectionKind.NOISE,
        line_number=2,
        text="他推开门走进风雪里，看着远方渐渐亮起的灯火，心里想起很多年前的夏天，所有熟悉的声音仿佛又回到耳边，直到街角钟声响起。笔趣阁",
        reason="冗余",
        matched_text="笔趣阁",
        confidence=NoiseConfidence.HIGH,
        action=NoiseAction.REMOVE_LINE,
    )
    chapter_inline_noise = DetectionItem(
        kind=DetectionKind.NOISE,
        line_number=1,
        text="第5章 归途（笔趣阁）",
        reason="冗余",
        matched_text="（笔趣阁）",
        confidence=NoiseConfidence.HIGH,
        action=NoiseAction.REMOVE_MATCH,
    )
    short_ad = DetectionItem(
        kind=DetectionKind.NOISE,
        line_number=3,
        text="Qq裙⁷⁵⨀⑨⑤4三零",
        reason="冗余",
        matched_text="Qq裙⁷⁵⨀⑨⑤4三零",
        confidence=NoiseConfidence.HIGH,
        action=NoiseAction.REMOVE_LINE,
    )

    confirmed, blocked = apply_auto_confirm_noise(
        [chapter, chapter_noise, long_body_noise, chapter_inline_noise, short_ad]
    )

    assert (confirmed, blocked) == (2, 2)
    assert chapter_noise.status is DetectionStatus.PENDING
    assert "⚠" in chapter_noise.reason
    assert long_body_noise.status is DetectionStatus.PENDING
    assert "⚠" in long_body_noise.reason
    assert chapter_inline_noise.status is DetectionStatus.CONFIRMED
    assert short_ad.status is DetectionStatus.CONFIRMED


def test_auto_confirm_blocks_remove_line_on_same_line_as_remove_match_and_comma_prose() -> None:
    from core.noise_scan_service import apply_auto_confirm_noise
    from models.review_item import DetectionItem, DetectionKind, DetectionStatus

    inline_ad = DetectionItem(
        kind=DetectionKind.NOISE,
        line_number=1,
        text="她继续往前走（笔\u200b趣\u200b阁最快更新）没有回头。",
        reason="括号广告",
        matched_text="（笔\u200b趣\u200b阁最快更新）",
        confidence=NoiseConfidence.HIGH,
        action=NoiseAction.REMOVE_MATCH,
    )
    whole_line_ad = DetectionItem(
        kind=DetectionKind.NOISE,
        line_number=1,
        text="她继续往前走（笔\u200b趣\u200b阁最快更新）没有回头。",
        reason="站名",
        matched_text="笔\u200b趣\u200b阁",
        confidence=NoiseConfidence.HIGH,
        action=NoiseAction.REMOVE_LINE,
    )
    comma_prose = DetectionItem(
        kind=DetectionKind.NOISE,
        line_number=2,
        text="他推开门走进风雪里，看着远方渐渐亮起的灯火，心里忽然想起很多年前那个夏天的夜晚，笔趣阁",
        reason="站名",
        matched_text="笔趣阁",
        confidence=NoiseConfidence.HIGH,
        action=NoiseAction.REMOVE_LINE,
    )

    confirmed, blocked = apply_auto_confirm_noise([whole_line_ad, inline_ad, comma_prose])

    assert (confirmed, blocked) == (1, 2)
    assert inline_ad.status is DetectionStatus.CONFIRMED
    assert whole_line_ad.status is DetectionStatus.PENDING
    assert "⚠" in whole_line_ad.reason
    assert comma_prose.status is DetectionStatus.PENDING
    assert "⚠" in comma_prose.reason


def test_tightened_default_noise_and_chapter_rules() -> None:
    from core.chapter_scan_service import ChapterScanService
    from core.rule_store import _DEFAULT_CHAPTER_RULES, _DEFAULT_NOISE_RULES

    noise = NoiseScanService([ScanRule(**r) for r in _DEFAULT_NOISE_RULES])
    chapters = ChapterScanService([ScanRule(**r) for r in _DEFAULT_CHAPTER_RULES])

    # PS rule: keeps plot/letter notes and trailing prose, still removes author notes
    assert noise.detect_line_all(1, "（PS：这是一个重要的剧情伏笔）") == []
    assert noise.detect_line_all(1, "PS：以下是主角的信件内容。") == []
    assert not any(
        "PS" in h.rule_description
        for h in noise.detect_line_all(1, "他收起信纸。 PS：求月票！后面还有正文。")
    )
    assert any("PS" in h.rule_description for h in noise.detect_line_all(1, "天色微亮。PS：求月票！"))
    assert any("PS" in h.rule_description for h in noise.detect_line_all(1, "（PS：求月票！）"))

    # QQ rule: matches single Q/q group
    assert len(noise.detect_line_all(1, "加Q群：123456")) == 1
    assert len(noise.detect_line_all(1, "q群：12345")) == 1

    # WeChat rule: single hit for 关注微信公众号：中文, catches numeric/no-colon/vx号/v信, avoids narrative
    gzh_hits = noise.detect_line_all(1, "关注微信公众号：墨香阁")
    assert len(gzh_hits) == 1
    assert gzh_hits[0].matched_text == "关注微信公众号：墨香阁"
    assert len(noise.detect_line_all(1, "关注公众号 墨香阁")) == 1
    assert len(noise.detect_line_all(1, "搜索vx号：abc123")) == 1
    assert len(noise.detect_line_all(1, "微信：123456")) == 1
    assert len(noise.detect_line_all(1, "v信: abc123")) == 1
    assert noise.detect_line_all(1, "她的微信：abcde 突然震动了一下。") == []

    # Chapter rules: paired brackets, 正文 完, numeral classifiers, valid Roman numerals
    assert chapters.detect_line(1, "【第1章】 初遇") is not None
    assert chapters.detect_line(1, "（第2章） 暗流") is not None
    assert chapters.detect_line(1, "【第1章） 初遇") is None
    assert chapters.detect_line(1, "（第1章】 初遇") is None
    assert chapters.detect_line(1, "[第1章) 初遇") is None
    assert chapters.detect_line(1, "正文 完") is None
    assert chapters.detect_line(1, "正文：完") is None
    assert chapters.detect_line(1, "正文 开始了") is None
    assert chapters.detect_line(1, "序 他走了") is None
    assert chapters.detect_line(1, "一 个人") is None
    assert chapters.detect_line(1, "两 个人相对无言") is None
    assert chapters.detect_line(1, "两 难") is None
    assert chapters.detect_line(1, "三 天之后") is None
    assert chapters.detect_line(1, "三 言两语") is None
    assert chapters.detect_line(1, "五 颜六色") is None
    assert chapters.detect_line(1, "十 分高兴") is None
    assert chapters.detect_line(1, "Chapter IV: The End") is not None
    assert chapters.detect_line(1, "Chapter dim") is None
    assert chapters.detect_line(1, "Chapter lid") is None
    assert chapters.detect_line(1, "Chapter civil") is None


def test_wechat_dedup_and_ps_false_positive_guards() -> None:
    from core.rule_store import _DEFAULT_NOISE_RULES
    from core.safe_regex import MAX_PATTERN_LENGTH, validate_pattern
    from core.rule_store import _DEFAULT_CHAPTER_RULES

    for rule in (*_DEFAULT_CHAPTER_RULES, *_DEFAULT_NOISE_RULES):
        if rule["kind"] == "regex":
            assert validate_pattern(rule["pattern"]) is None
            assert len(rule["pattern"]) < MAX_PATTERN_LENGTH - 100

    noise = NoiseScanService([ScanRule(**r) for r in _DEFAULT_NOISE_RULES])

    # Single hit even after deobfuscation collapses CJK spaces or matches homophones
    for line in (
        "关注微信公众号 墨香阁",
        "关注微信公众号",
        "关注微\u200b信公\u200b众号 墨香阁",
        "关注微信公众号：墨香阁",
        "关注薇信公粽号：novel_123",
    ):
        assert len(noise.detect_line_all(1, line)) == 1, line

    # Narrative lines mentioning 公众号 or plot PS notes stay clean
    for line in (
        "他的公众号 写得不错",
        "（PS：主角明天会去求药）",
        "（PS：主角正在请求支援）",
        "（PS：以下是关于群山的故事）",
        "（PS：我们决定更新计划）",
        "PS：他非常感谢她的帮助。",
    ):
        assert noise.detect_line_all(1, line) == [], line

    # Legitimate author PS notes still match
    for line in (
        "（PS：求个推荐！）",
        "（PS：感谢盟主！）",
        "（PS：明天更新）",
        "（PS：恢复更新）",
        "正文。（PS：感谢大家的订阅！）",
    ):
        assert len(noise.detect_line_all(1, line)) == 1, line
