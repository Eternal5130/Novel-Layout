from __future__ import annotations

import json
import re
from pathlib import Path

from core.app_paths import user_data_path
from core.safe_regex import RegexSafetyError, compile_keyword, compile_pattern
from models.rule_set import (
    NoiseAction,
    NoiseConfidence,
    ReplaceRule,
    RuleSet,
    ScanRule,
    coerce_noise_action,
    coerce_noise_confidence,
)

_RULES_PATH = user_data_path("rules.json")

_DEFAULT_CHAPTER_RULES: list[dict] = [
    {
        "kind": "regex",
        "pattern": r"^(?![【（(\[])(?:正文[ \t　:：·]*)?第[\d零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟０-９]{1,7}[章节卷集部篇回话幕折](?:$|[ \t　:：·、._—\-！!？?（(\[【].{0,80}(?<![。；])|.{1,80}[（(\[【]\s*(?:[\d０-９]{1,3}(?:\s*[/／]\s*[\d０-９]{1,3})?|[一二三四五六七八九十上中下续完终]{1,3})\s*[）)\]】]$|(?![的])[一-龥\w０-９《“‘「『【（(…—].{0,80}(?<![。；]))$",
        "enabled": True,
        "built_in": True,
        "description": "第X章/节/卷/集/部/篇/回/话/幕/折（含“正文”前缀、无间隔及（1）分页标题）",
    },
    {
        "kind": "regex",
        "pattern": r"^(?:【\s*第[\d零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟０-９]{1,7}[章节卷集部篇回话幕折]\s*】|（\s*第[\d零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟０-９]{1,7}[章节卷集部篇回话幕折]\s*）|\(\s*第[\d零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟０-９]{1,7}[章节卷集部篇回话幕折]\s*\)|\[\s*第[\d零〇一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟０-９]{1,7}[章节卷集部篇回话幕折]\s*\])(?:$|[ \t　:：·、._—\-！!？?（(\[【].{0,80}(?<![。；])|(?![的])[一-龥\w０-９《“‘「『【（(…—].{0,80}(?<![。；]))$",
        "enabled": True,
        "built_in": True,
        "description": "成对括号包裹章节头：【第X章】、（第X章）、(第X章)、[第X章]",
    },
    {
        "kind": "regex",
        "pattern": r"^(\s*)(\d+)(\s*)$",
        "enabled": True,
        "built_in": True,
        "description": "纯数字行（章节编号）",
    },
    {
        "kind": "regex",
        "pattern": r"^[ 　\t]{0,4}\d{1,5}(?:[:：](?!\d{2}(?:\D|$))|[.．、· _—\-])[ 　\t]{0,4}.{1,60}(?<![。；，,])$",
        "enabled": True,
        "built_in": True,
        "description": "数字+分隔符+标题，如 12. 深渊、12·雨夜、3：觉醒（排除时间与逗号/句末正文）",
    },
    {
        "kind": "regex",
        "pattern": r"^[ 　\t]{0,4}(?:(?:(?:内容|文章|作品)?简介|文案|前言|自序|序言|导言|序章|楔子|引子|终章|终幕|大结局|后记|尾声|间章|幕间|特别篇|(?:外传|番外篇?)[\d零一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟]{0,4}|卷之[\d零一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟]{1,6}|[卷章][\d零一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟]{1,8})(?:$|[ 　\t:：·、._—\-（(\[【].{0,60}(?<![。；，,]))|(?:序|正文)(?:$|[ 　\t]{0,2}[:：·、._—\-（(\[【](?![ 　\t:：·、._—\-]*(?:完|结)(?:$|[。！!？?）)】\]\s])).{0,60}(?<![。；，,])))$",
        "enabled": True,
        "built_in": True,
        "description": "关键词/卷章N/卷之N开头的标题（含序/引子/大结局/外传/间章等，收紧单字序与正文）",
    },
    {
        "kind": "regex",
        "pattern": r"^[ 　\t]{0,4}(?:[零一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟]{1,6}章?(?:[.．:：·、_—\-][ 　\t]{0,4}.{1,50}(?<![。；，,]))|[零一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟]{1,6}章[ 　\t]+.{1,50}(?<![。；，,])|[零一二两三四五六七八九十百千万壹贰叁肆伍陆柒捌玖拾佰仟]{2,6}[ 　\t]+(?!不要|不能|不会|不可|别|也|都|就|还|又|再|在|是|有|把|被|让|给|个|只|条|位|名|次|遍|天|日|年|月|周|小时|分钟|秒|步|眼|口|声|下|几|万|千|百|切|路).{1,50}(?<![。；，,]))$",
        "enabled": True,
        "built_in": True,
        "description": "中文数字开头的标题，如 一. 风起、一：归途、一章 开头、十一 归途（排除单字中文数词加空格误判）",
    },
    {
        "kind": "regex",
        "pattern": r"^[ \t　]{0,4}(?:(?:vol(?:ume)?[.、]?\s{0,2}\d{1,3}\s+)?(?:chapter|ch[.、]?|section|part|episode|ep[.、]?|act|extra|no[.、]|ＰＡＲＴ)\s{0,4}(?:\d{1,4}|(?=[ivxlcdm])m{0,3}(?:cm|cd|d?c{0,3})(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3}))(?:$|[ \t　:：·、._—\-（(\[【].{0,60}(?<![。；.!?]))|(?:prologue|epilogue|interlude)(?:$|[ \t　:：·、._—\-（(\[【].{0,40}(?<![。；.!?])))$",
        "enabled": True,
        "built_in": True,
        "description": "英文章节头：Chapter/Ch./Part/EP/Extra/Act/Vol./Prologue 等（含合法罗马数字，排除句末标点）",
    },
    {
        "kind": "regex",
        "pattern": r"^[ 　\t]{0,4}(?:（[零一二两三四五六七八九十百千万0-9]{1,8}）|\([零一二两三四五六七八九十百千万0-9]{1,8}\)|【[零一二两三四五六七八九十百千万0-9]{1,8}】|\[[零一二两三四五六七八九十百千万0-9]{1,8}\]|「[零一二两三四五六七八九十百千万0-9]{1,8}」)[ 、_—\-:：·]?\s*.{0,40}(?<![。；，,])$",
        "enabled": True,
        "built_in": True,
        "description": "括号标题类：（一）、(二)、【一】、「一」、[01]、【01】、（01）等（排除句末标点）",
    },
]

_DEFAULT_NOISE_RULES: list[dict] = [
    {
        "kind": "regex",
        "pattern": r"https?://",
        "enabled": True,
        "built_in": True,
        "description": "HTTP/HTTPS 网址",
        "confidence": "medium",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"\bwww\.",
        "enabled": True,
        "built_in": True,
        "description": "www. 开头网址",
        "confidence": "medium",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"(?i)(?:笔趣阁|biquge|www\.biquge\w*\.\w+)",
        "enabled": True,
        "built_in": True,
        "description": "笔趣阁相关推广与网址",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"(?i)(?:顶点小说|23us)",
        "enabled": True,
        "built_in": True,
        "description": "顶点小说相关推广",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "keyword",
        "pattern": "飞卢小说网",
        "enabled": True,
        "built_in": True,
        "description": "飞卢小说网",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"飘天文学|看书啦(?:网|\.com|\.net)|看书网|无错小说(?:网)?|全本小说网|铅笔小说",
        "enabled": True,
        "built_in": True,
        "description": "常见小说网站名",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"(?i)本书(?:首发|来自|首发于).*?(?:起点|晋江|创世|纵横|17k)",
        "enabled": True,
        "built_in": True,
        "description": "平台首发声明提示",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"天才一秒(?:记住|认准)|一秒记住",
        "enabled": True,
        "built_in": True,
        "description": "“天才一秒记住”等口头广告",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"(?:最新章节|无错章节)(?:请访问|全文阅读|在线阅读|发布|更新)|[【\[（(]最快更新|(?:手机|站内|全网)?最快更新(?:章节|地址|小说|无弹窗|阅读|[:：])",
        "enabled": True,
        "built_in": True,
        "description": "最新章节/最快更新套话",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"(?:请?牢记|记住|收藏)(?:本站)?(?:网址|域名|永久地址)",
        "enabled": True,
        "built_in": True,
        "description": "收藏本站/牢记网址提示",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"无弹窗(?:免费)?阅读",
        "enabled": True,
        "built_in": True,
        "description": "无弹窗免费阅读",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"(?i)(?:(?:关注|添加|加|搜|搜索)\s*(?:微信|威信|微芯|薇信|维信|v\s?信)\s*公[众重粽]号(?:\s*[:：\-—]?\s*[\w\u4e00-\u9fff]{2,30})?|(?:微信|威信|微芯|薇信|维信|v\s?信)\s*(?:公[众重粽]号|搜一搜|搜索|号)\s*[:：\-—]?\s*[\w\u4e00-\u9fff]{2,30}|(?:关注|添加|加|搜|搜索)\s*(?:微信|威信|微芯|薇信|维信|v\s?信)\s*[:：\-—]?\s*(?!公[众重粽]号)[a-zA-Z0-9_]{3,30}|(?<![a-zA-Z0-9])(?:微信|v\s?信)\s*[:：]\s*[a-zA-Z0-9_]{5,30}(?=\s*$|[，,。.！!？?；;、)）】\]]))",
        "enabled": True,
        "built_in": True,
        "description": "微信公众号/威信/薇信/v信谐音引流",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"(?i)(?:(?<![a-zA-Z0-9])(?:关注|添加|加|搜|搜索)\s*(?:v\s?x|w\s?x|gzh)\s*号?\s*[:：\-—]?\s*[a-zA-Z0-9_.\-]{4,30}|(?<![a-zA-Z0-9])(?:v\s?x|w\s?x|gzh)\s*[:：]\s*[a-zA-Z0-9_.\-]{5,30}|(?:关注|添加|加|搜|搜索)\s*公[众重粽]号\s*(?:[:：\-—]|[ \t]+)\s*[\w\u4e00-\u9fff]{2,30}|(?<!信)(?<!芯)公[众重粽]号\s*[:：\-—]\s*[\w\u4e00-\u9fff]{2,30})",
        "enabled": True,
        "built_in": True,
        "description": "vx/wx/gzh 与公众号引流",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"(?i)(?:(?:加|交流|书友|粉丝|官方|扣\s{0,2}扣|企\s{0,2}鹅|(?<![a-zA-Z0-9])q(?:\s{0,2}q)?)\s{0,2}(?:群|裙|君\s?羊)|(?:扣\s{0,2}扣|企\s{0,2}鹅|(?<![a-zA-Z0-9])q\s{0,2}q)\s{0,2}号)\s*号?\s*[:：\-—]?\s*(?:[0-9零〇一二两三四五六七八九壹贰叁肆伍陆柒捌玖○●◎⊙⊚⨀◯◌][\s._\-·•]{0,2}){5,12}",
        "enabled": True,
        "built_in": True,
        "description": "QQ群/书友群号（含裙/君羊/汉字与圆圈数字混淆）",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"(?:关注|敬请关注)(?:微信(?!公[众重粽]号)|微博|头条)",
        "enabled": True,
        "built_in": True,
        "description": "关注微博/头条",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"(?i)(?:关注|添加|加)?卫星号[:：]?\s*[a-zA-Z][a-zA-Z0-9_\-]{4,29}|(?:关注|添加|加)卫星[:：]?\s*[a-zA-Z0-9_\-]+",
        "enabled": True,
        "built_in": True,
        "description": "卫星号谐音引流",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"(?:下载\s*)?(?:爱阅小说|追书神器|掌阅|番茄小说|七猫|书旗)\s*(?:APP|客户端)|下载\s*(?:爱阅小说|追书神器|掌阅|番茄小说|七猫|书旗)",
        "enabled": True,
        "built_in": True,
        "description": "小说阅读APP推广",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"(?:手机|客户端|APP)(?:用户)?(?:请)?(?:访问|浏览|阅读|免费看)",
        "enabled": True,
        "built_in": True,
        "description": "手机/客户端访问提示",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"下载(?:本书|本站|最新)?(?:APP|客户端)",
        "enabled": True,
        "built_in": True,
        "description": "下载客户端/APP",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"本章未完[，,]?请?点击下一页继续阅读",
        "enabled": True,
        "built_in": True,
        "description": "本章未完点击下一页",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"加入书签[，,]?方便(?:下次)?阅读",
        "enabled": True,
        "built_in": True,
        "description": "加入书签提示",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"(?:求|投)(?:推荐票|月票|打赏|鲜花|评价票|催更)",
        "enabled": True,
        "built_in": True,
        "description": "求月票/打赏/推荐票套话",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"^[（(【\[]?(?:本章完|全文完)[）)】\]]?$",
        "enabled": True,
        "built_in": True,
        "description": "本章完/全文完单行标记",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"^(?:翻页|请翻页|上一页|下一页|返回目录|返回书架)$",
        "enabled": True,
        "built_in": True,
        "description": "翻页/目录导航单行",
        "confidence": "medium",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"【[^】]*(?:顶点|笔趣阁|全本小说网|飞卢小说网|无错小说|看书网|免费阅读|最快更新|更新最快(?:章节|小说|阅读|无弹窗)|下载(?:APP|客户端|电子书|全集)|无弹窗|关注(?:微信|公众号|微博|头条)|公众号|加群)[^】]*】",
        "enabled": True,
        "built_in": True,
        "description": "方括号【...】夹带广告片段",
        "confidence": "high",
        "action": "remove_match",
    },
    {
        "kind": "regex",
        "pattern": r"（[^）]*(?:顶点|笔趣阁|全本小说网|飞卢小说网|无错小说|看书网|免费阅读|最快更新|更新最快(?:章节|小说|阅读|无弹窗)|下载(?:APP|客户端|电子书|全集)|无弹窗|关注(?:微信|公众号|微博|头条)|公众号|加群)[^）]*）",
        "enabled": True,
        "built_in": True,
        "description": "中文圆括号（...）夹带广告片段",
        "confidence": "high",
        "action": "remove_match",
    },
    {
        "kind": "regex",
        "pattern": r"\([^\)]*(?:顶点|笔趣阁|全本小说网|飞卢小说网|无错小说|看书网|免费阅读|最快更新|更新最快(?:章节|小说|阅读|无弹窗)|下载(?:APP|客户端|电子书|全集)|无弹窗|关注(?:微信|公众号|微博|头条)|公众号|加群)[^\)]*\)",
        "enabled": True,
        "built_in": True,
        "description": "英文圆括号(...)夹带广告片段",
        "confidence": "high",
        "action": "remove_match",
    },
    {
        "kind": "regex",
        "pattern": r"\[[^\]]*(?:顶点|笔趣阁|全本小说网|飞卢小说网|无错小说|看书网|免费阅读|最快更新|更新最快(?:章节|小说|阅读|无弹窗)|下载(?:APP|客户端|电子书|全集)|无弹窗|关注(?:微信|公众号|微博|头条)|公众号|加群)[^\]]*\]",
        "enabled": True,
        "built_in": True,
        "description": "英文方括号[...]夹带广告片段",
        "confidence": "high",
        "action": "remove_match",
    },
    {
        "kind": "regex",
        "pattern": r"(?i)(?<![a-zA-Z0-9])[（(【\[]\s*PS[:：](?=[^）)】\]\n]{0,80}(?:求[个点些]?[票月推收订打催鲜评追关首均全盟]|月票|推荐票?|打赏|加更|爆更|补更|[两三]更|万字|捉虫|请假|书友群|加群|交流群|粉丝群|官方群|扣扣群|QQ群|收藏|订阅|投票|催更|上架|盟主|新书|感谢(?:订阅|打赏|支持|投票|月票|推荐|盟主|各位|大家|书友)|(?:恢复|[今明]天|晚点|延迟|暂停)更新))[^）)】\]\n]*[）)】\]]",
        "enabled": True,
        "built_in": True,
        "description": "括号内求票/更新类 PS 备注",
        "confidence": "medium",
        "action": "remove_match",
    },
    {
        "kind": "regex",
        "pattern": r"(?i)^\s*PS[:：](?=[^\n]{0,80}(?:求[个点些]?[票月推收订打催鲜评追关首均全盟]|月票|推荐票?|打赏|加更|爆更|补更|[两三]更|万字|捉虫|请假|书友群|加群|交流群|收藏|订阅|投票|催更|上架|盟主|新书|感谢(?:订阅|打赏|支持|投票|月票|推荐|盟主|各位|大家|书友)|(?:恢复|[今明]天|延迟|暂停)更新))[^\n]*$",
        "enabled": True,
        "built_in": True,
        "description": "行首求票/更新类 PS 备注",
        "confidence": "medium",
        "action": "remove_match",
    },
    {
        "kind": "regex",
        "pattern": r"(?i)(?<=[。！？!?\s])PS[:：][^\n。！？!?]{0,80}(?:求[个点些]?[票月推收订打催鲜评追关首均全盟]|月票|推荐票?|打赏|加更|爆更|补更|[两三]更|万字|捉虫|请假|书友群|加群|交流群|收藏|订阅|投票|催更|上架|盟主|新书|感谢(?:订阅|打赏|支持|投票|月票|推荐|盟主|各位|大家|书友)|(?:恢复|[今明]天|延迟|暂停)更新)[^\n。！？!?]{0,40}[。！？!?~～…]*$",
        "enabled": True,
        "built_in": True,
        "description": "句末求票/更新类 PS 备注",
        "confidence": "medium",
        "action": "remove_match",
    },
    {
        "kind": "regex",
        "pattern": r"(?<![a-zA-Z0-9])(?:wap|m|bbs|novel|book)\.[a-zA-Z0-9\-]+\.[a-zA-Z]{2,6}(?![a-zA-Z0-9])",
        "enabled": True,
        "built_in": True,
        "description": "移动版或论坛子域名",
        "confidence": "high",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"(?<![a-zA-Z0-9])[a-zA-Z0-9\-]{3,25}\.(?:com|cn|net|org|cc|me|xyz|vip|top|la|app|pw|info|co)(?![a-zA-Z0-9])",
        "enabled": False,
        "built_in": True,
        "description": "各类常见后缀网址（默认关闭，按需启用）",
        "confidence": "medium",
        "action": "remove_line",
    },
    {
        "kind": "regex",
        "pattern": r"(?:txt|epub|pdf)(?:全集|精校)?(?:电子书)?下载",
        "enabled": True,
        "built_in": True,
        "description": "TXT/EPUB 电子书下载字样",
        "confidence": "high",
        "action": "remove_line",
    },
]

_DEFAULT_REPLACE_RULES: list[dict] = [
    # --- 重复符号压缩 ---
    {
        "pattern": r"([~～])\1{3,}",
        "replacement": r"\1\1\1",
        "enabled": False,
        "built_in": True,
        "description": "连续 4 个以上波浪号压缩为 3 个（默认关闭）",
    },
    # --- 分隔符修正 ---
    {
        "pattern": r"(?<![！？。…])---+(?![！？。…])",
        "replacement": "——",
        "enabled": True,
        "built_in": True,
        "description": "三个以上连字符 → 破折号",
    },
    {
        "pattern": r"(?<![！？。…])--(?![！？。…])",
        "replacement": "——",
        "enabled": True,
        "built_in": True,
        "description": "双连字符 -- → 破折号",
    },
    {
        "pattern": r"\.{6,}",
        "replacement": "……",
        "enabled": True,
        "built_in": True,
        "description": "六个以上英文点 → 省略号",
    },
    {
        "pattern": r"\.{3,5}",
        "replacement": "……",
        "enabled": True,
        "built_in": True,
        "description": "三到五个英文点 → 省略号",
    },
    {
        "pattern": r"…{3,}",
        "replacement": "……",
        "enabled": True,
        "built_in": True,
        "description": "三个以上省略号字符 → 标准双省略号",
    },
    # --- 引号修正 ---
    {
        "pattern": r'"([^"]*?)"',
        "replacement": "\u201c\\1\u201d",
        "enabled": False,
        "built_in": True,
        "description": '直双引号 \"...\" → 中文弯引号 \u201c...\u201d（默认关闭，需确认文本引号配对正确）',
    },
    {
        "pattern": r"'([^']*?)'",
        "replacement": "\u2018\\1\u2019",
        "enabled": False,
        "built_in": True,
        "description": "直单引号 '...' → 中文弯引号 \u2018...\u2019（默认关闭）",
    },
]


def _rule_from_dict(d: dict) -> ScanRule:
    return ScanRule(
        kind=d.get("kind", "regex"),
        pattern=d.get("pattern", ""),
        enabled=d.get("enabled", True),
        built_in=d.get("built_in", False),
        description=d.get("description", ""),
        confidence=d.get("confidence", NoiseConfidence.MEDIUM.value),
        action=d.get("action", NoiseAction.REMOVE_LINE.value),
    )


def _rule_to_dict(rule: ScanRule, *, include_noise_settings: bool = False) -> dict:
    data = {
        "kind": rule.kind,
        "pattern": rule.pattern,
        "enabled": rule.enabled,
        "built_in": rule.built_in,
        "description": rule.description,
    }
    if include_noise_settings:
        data["confidence"] = coerce_noise_confidence(rule.confidence).value
        data["action"] = coerce_noise_action(rule.action).value
    return data


def _replace_rule_from_dict(d: dict) -> ReplaceRule:
    return ReplaceRule(
        pattern=d.get("pattern", ""),
        replacement=d.get("replacement", ""),
        enabled=d.get("enabled", True),
        built_in=d.get("built_in", False),
        description=d.get("description", ""),
    )


def _replace_rule_to_dict(rule: ReplaceRule) -> dict:
    return {
        "pattern": rule.pattern,
        "replacement": rule.replacement,
        "enabled": rule.enabled,
        "built_in": rule.built_in,
        "description": rule.description,
    }


def _default_rule_set() -> RuleSet:
    return RuleSet(
        chapter_rules=[_rule_from_dict(d) for d in _DEFAULT_CHAPTER_RULES],
        noise_rules=[_rule_from_dict(d) for d in _DEFAULT_NOISE_RULES],
        replace_rules=[_replace_rule_from_dict(d) for d in _DEFAULT_REPLACE_RULES],
    )


class RuleStore:
    def to_dict(self, rule_set: RuleSet) -> dict:
        return {
            "chapter_rules": [_rule_to_dict(r) for r in rule_set.chapter_rules],
            "noise_rules": [_rule_to_dict(r, include_noise_settings=True) for r in rule_set.noise_rules],
            "replace_rules": [_replace_rule_to_dict(r) for r in rule_set.replace_rules],
        }

    def from_dict(self, data: dict) -> RuleSet:
        if not isinstance(data, dict):
            raise ValueError("规则文件内容格式不正确（必须为 JSON 对象）。")

        def _is_valid_scan_rule(rule: ScanRule) -> bool:
            if not rule.pattern or not rule.pattern.strip():
                return False
            try:
                if rule.kind == "keyword":
                    compile_keyword(rule.pattern, re.IGNORECASE)
                else:
                    compile_pattern(rule.pattern, re.IGNORECASE)
                return True
            except (RegexSafetyError, re.error):
                return False

        def _is_valid_replace_rule(rule: ReplaceRule) -> bool:
            if not rule.pattern or not rule.pattern.strip():
                return False
            try:
                compile_pattern(rule.pattern, re.IGNORECASE)
                return True
            except (RegexSafetyError, re.error):
                return False

        return RuleSet(
            chapter_rules=[
                rule
                for d in data.get("chapter_rules", [])
                if isinstance(d, dict) and _is_valid_scan_rule(rule := _rule_from_dict(d))
            ],
            noise_rules=[
                rule
                for d in data.get("noise_rules", [])
                if isinstance(d, dict) and _is_valid_scan_rule(rule := _rule_from_dict(d))
            ],
            replace_rules=[
                rule
                for d in data.get("replace_rules", [])
                if isinstance(d, dict) and _is_valid_replace_rule(rule := _replace_rule_from_dict(d))
            ],
        )

    def export_to_file(self, file_path: str | Path, rule_set: RuleSet) -> None:
        data = self.to_dict(rule_set)
        path = Path(file_path)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def import_from_file(self, file_path: str | Path) -> RuleSet:
        path = Path(file_path)
        data = json.loads(path.read_text(encoding="utf-8"))
        return self.from_dict(data)

    def merge_rules(self, target: RuleSet, incoming: RuleSet) -> int:
        """Merge incoming rules into target RuleSet in-place without duplicates.

        Returns the number of rules added.
        """
        existing_ch = {(r.kind, r.pattern) for r in target.chapter_rules}
        existing_no = {(r.kind, r.pattern) for r in target.noise_rules}
        existing_re = {r.pattern for r in target.replace_rules}

        added = 0
        for r in incoming.chapter_rules:
            if (r.kind, r.pattern) not in existing_ch:
                target.chapter_rules.append(r)
                existing_ch.add((r.kind, r.pattern))
                added += 1
        for r in incoming.noise_rules:
            if (r.kind, r.pattern) not in existing_no:
                target.noise_rules.append(r)
                existing_no.add((r.kind, r.pattern))
                added += 1
        for r in incoming.replace_rules:
            if r.pattern not in existing_re:
                target.replace_rules.append(r)
                existing_re.add(r.pattern)
                added += 1
        return added

    def load(self) -> RuleSet:
        if not _RULES_PATH.exists():
            return _default_rule_set()
        try:
            data = json.loads(_RULES_PATH.read_text(encoding="utf-8"))
            replace_rules_data = data.get("replace_rules")
            if replace_rules_data is None:
                # Existing rules.json without replace_rules: seed with defaults
                replace_rules = [_replace_rule_from_dict(d) for d in _DEFAULT_REPLACE_RULES]
            else:
                replace_rules = [
                    _replace_rule_from_dict(d)
                    for d in replace_rules_data
                    if isinstance(d, dict)
                ]
            return RuleSet(
                chapter_rules=[
                    _rule_from_dict(d)
                    for d in data.get("chapter_rules", [])
                    if isinstance(d, dict)
                ],
                noise_rules=[
                    _rule_from_dict(d)
                    for d in data.get("noise_rules", [])
                    if isinstance(d, dict)
                ],
                replace_rules=replace_rules,
            )
        except Exception:
            return _default_rule_set()

    def save(self, rule_set: RuleSet) -> None:
        data = self.to_dict(rule_set)
        _RULES_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
