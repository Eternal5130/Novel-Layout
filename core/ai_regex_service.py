from __future__ import annotations

from dataclasses import dataclass
import json
import re
from urllib.parse import urlsplit, urlunsplit
import urllib.error
import urllib.request

from models.ai_settings import AiSettings
from models.document_state import DocumentState
from models.rule_set import ScanRule


_SYSTEM_PROMPT = (
    "你是中文小说文本规则助手。用户会给你多条从原文中选中的样例以及少量上下文。"
    "请根据指定的规则类型生成一条或多条 Python re 兼容的正则表达式。"
    "不要为了合并而生成过宽规则；如果多条规则更安全，就输出多条。"
    "正则应尽量匹配整行，可使用 ^ 和 $。pattern 不要带 / 分隔符。"
    "只输出 JSON 对象，格式严格为 "
    "{\"rules\":[{\"name\":\"规则名\",\"type\":\"chapter|noise|replace\",\"pattern\":\"正则\","
    "\"replacement\":\"替换内容\",\"description\":\"说明\",\"confidence\":0.8}]}。"
    "非替换规则的 replacement 可以为空字符串。"
    "不要输出 JSON 以外的文字。"
)

# Exposed as the built-in default so the UI can preview it and offer a
# "restore default" action. AiSettings stores an empty string to mean "use
# this default".
DEFAULT_SYSTEM_PROMPT = _SYSTEM_PROMPT

_RULE_TYPE_LABELS = {
    "chapter": "章节标题规则",
    "noise": "冗余内容规则",
    "replace": "替换规则",
}

_RULE_TYPE_INSTRUCTIONS = {
    "chapter": (
        "本次要生成章节标题规则。正则应该识别类似的章节标题行，例如 第N章、序章、番外、"
        "数字编号标题、Chapter N 等。不要匹配正文剧情、人物对话、广告、水印或长段正文。"
        "type 必须是 chapter。"
    ),
    "noise": (
        "本次要生成冗余内容规则。正则应该识别类似的整行冗余内容，例如广告、水印、站点提示、"
        "手机阅读提示、收藏推荐提示等。不要匹配正文剧情、人物对话或章节标题。type 必须是 noise。"
    ),
    "replace": (
        "本次要生成替换规则。用户会给出多组“原文本 -> 替换后”的样例对。"
        "请生成 Python re.sub 可用的 pattern 和 replacement，使原文本能转换成替换后。"
        "可以使用捕获组和反向引用；replacement 使用 Python re.sub 格式，例如 \\1。"
        "不要生成会改动大量无关正文的泛化规则。type 必须是 replace。"
    ),
}

# Exposed as built-in defaults for the same reason as DEFAULT_SYSTEM_PROMPT.
DEFAULT_RULE_TYPE_INSTRUCTIONS = dict(_RULE_TYPE_INSTRUCTIONS)

_JSON_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)


@dataclass(slots=True)
class GeneratedRegexRule:
    name: str
    type: str
    pattern: str
    replacement: str = ""
    description: str = ""
    confidence: float = 0.0


class AiRegexError(RuntimeError):
    """Raised for any user-facing failure while generating regex rules."""


class AiRegexService:
    def __init__(self, settings: AiSettings) -> None:
        self._settings = settings

    def list_models(self) -> list[str]:
        if not self._settings.base_url.strip():
            raise AiRegexError("请先填写接口地址。")

        payload = self._request_json(method="GET", path="/models")
        raw_models = payload.get("data")
        if not isinstance(raw_models, list):
            raw_models = payload.get("models")
        if not isinstance(raw_models, list):
            raise AiRegexError(f"AI 接口返回的模型列表结构异常：{str(payload)[:300]}")

        models: list[str] = []
        for item in raw_models:
            if isinstance(item, dict):
                model_id = item.get("id") or item.get("name")
            else:
                model_id = item
            if isinstance(model_id, str) and model_id.strip():
                models.append(model_id.strip())

        models = sorted(set(models), key=str.lower)
        if not models:
            raise AiRegexError("AI 接口未返回可用模型。")
        return models

    def chat_completions_url(self) -> str:
        if not self._settings.base_url.strip():
            return ""
        return self._api_url("/chat/completions")

    def generate_rules(
        self,
        *,
        rule_type: str,
        document: DocumentState,
        selected_line_numbers: list[int],
        existing_rules: list | None = None,
        replacement_samples: list[tuple[str, str]] | None = None,
    ) -> list[GeneratedRegexRule]:
        if not self._settings.is_configured():
            raise AiRegexError("请先在「AI 设置」里填写接口地址和模型名。")
        if rule_type not in _RULE_TYPE_LABELS:
            raise AiRegexError("不支持的规则类型。")
        if rule_type != "replace" and not selected_line_numbers:
            raise AiRegexError("请先在原文预览中选中要作为样例的文本。")
        if rule_type == "replace" and not replacement_samples:
            raise AiRegexError("请先填写替换规则样例。")

        user_prompt = self._build_user_prompt(
            rule_type=rule_type,
            document=document,
            selected_line_numbers=selected_line_numbers,
            existing_rules=existing_rules or [],
            replacement_samples=replacement_samples or [],
        )
        payload = self._post_chat(
            [
                {"role": "system", "content": self._system_prompt()},
                {"role": "user", "content": user_prompt},
            ]
        )
        return self._parse_rules(payload, expected_type=rule_type)

    def test_connection(self) -> None:
        if not self._settings.is_configured():
            raise AiRegexError("请先填写接口地址和模型名。")
        payload = self._post_chat(
            [
                {"role": "system", "content": self._system_prompt()},
                {
                    "role": "user",
                    "content": (
                        "规则类型：冗余内容规则\n"
                        "type 必须是 noise。\n"
                        "样例：\n1: 请收藏本站：www.example.com"
                    ),
                },
            ]
        )
        self._extract_content(payload)

    def _system_prompt(self) -> str:
        base = self._settings.system_prompt.strip() or _SYSTEM_PROMPT
        extra = self._settings.extra_instructions.strip()
        if extra:
            return f"{base}\n\n额外要求：{extra}"
        return base

    def _rule_type_instruction(self, rule_type: str) -> str:
        custom = {
            "chapter": self._settings.chapter_instruction,
            "noise": self._settings.noise_instruction,
            "replace": self._settings.replace_instruction,
        }.get(rule_type, "").strip()
        return custom or _RULE_TYPE_INSTRUCTIONS[rule_type]

    def _build_user_prompt(
        self,
        *,
        rule_type: str,
        document: DocumentState,
        selected_line_numbers: list[int],
        existing_rules: list,
        replacement_samples: list[tuple[str, str]],
    ) -> str:
        if rule_type == "replace":
            return self._build_replace_user_prompt(
                existing_rules=existing_rules,
                replacement_samples=replacement_samples,
            )

        lines = document.lines
        selected = sorted({n for n in selected_line_numbers if 1 <= n <= len(lines)})

        blocks: list[str] = []
        for line_number in selected:
            start = max(1, line_number - 2)
            end = min(len(lines), line_number + 2)
            context_lines = []
            for current in range(start, end + 1):
                marker = "样例" if current == line_number else "上下文"
                text = lines[current - 1].strip()
                if text:
                    context_lines.append(f"{marker} {current}: {text}")
            blocks.append("\n".join(context_lines))

        existing = [
            rule.pattern
            for rule in existing_rules
            if rule.enabled and rule.kind == "regex" and rule.pattern.strip()
        ][:20]
        existing_text = "\n".join(f"- {pattern}" for pattern in existing) or "无"

        return (
            f"规则类型：{_RULE_TYPE_LABELS[rule_type]}\n"
            f"{self._rule_type_instruction(rule_type)}\n\n"
            "请根据以下用户选中的样例生成正则。\n"
            "要求：\n"
            "- 可以输出多条规则，优先保守准确。\n"
            "- 每条规则至少应覆盖一个样例。\n"
            "- 不要生成会匹配大量普通正文的泛化规则。\n"
            "- 若现有规则已经能覆盖，请仍可生成更具体的新规则，但不要简单重复。\n"
            f"- 返回 JSON 中每条规则的 type 必须是 {rule_type}。\n\n"
            f"现有{_RULE_TYPE_LABELS[rule_type]}正则：\n{existing_text}\n\n"
            f"样例与上下文：\n\n{chr(10).join(blocks)}"
        )

    def _build_replace_user_prompt(
        self,
        *,
        existing_rules: list,
        replacement_samples: list[tuple[str, str]],
    ) -> str:
        existing: list[str] = []
        for rule in existing_rules:
            pattern = getattr(rule, "pattern", "").strip()
            if not getattr(rule, "enabled", True) or not pattern:
                continue
            replacement = getattr(rule, "replacement", "")
            existing.append(f"{pattern} -> {replacement}")
            if len(existing) >= 20:
                break
        existing_text = "\n".join(f"- {pattern}" for pattern in existing) or "无"

        sample_lines: list[str] = []
        for index, (before, after) in enumerate(replacement_samples, start=1):
            sample_lines.append(
                f"{index}. 原文本: {before}\n"
                f"   替换后: {after}"
            )

        return (
            f"规则类型：{_RULE_TYPE_LABELS['replace']}\n"
            f"{self._rule_type_instruction('replace')}\n\n"
            "要求：\n"
            "- 可以输出多条规则，优先保守准确。\n"
            "- 每条规则至少应能完成一个样例对的转换。\n"
            "- 返回 JSON 中每条规则的 type 必须是 replace。\n"
            "- 每条规则必须包含 pattern 和 replacement。\n\n"
            f"现有替换正则：\n{existing_text}\n\n"
            f"替换样例：\n\n{chr(10).join(sample_lines)}"
        )

    def _post_chat(self, messages: list[dict]) -> dict:
        body = json.dumps(
            {
                "model": self._settings.model.strip(),
                "messages": messages,
                "temperature": float(self._settings.temperature),
            }
        ).encode("utf-8")
        return self._request_json(method="POST", path="/chat/completions", body=body)

    def _request_json(self, *, method: str, path: str, body: bytes | None = None) -> dict:
        url = self._api_url(path)
        request = urllib.request.Request(url, data=body, method=method)
        request.add_header("Content-Type", "application/json")
        request.add_header("Accept", "application/json")
        request.add_header("User-Agent", "NovelLayout/1.0")
        request.add_header("X-Requested-With", "NovelLayout")
        api_key = self._settings.api_key.strip()
        if api_key:
            request.add_header("Authorization", f"Bearer {api_key}")

        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "ignore")[:500] if exc.fp else ""
            raise AiRegexError(f"AI 接口返回错误 {exc.code}：{detail or exc.reason}") from exc
        except urllib.error.URLError as exc:
            raise AiRegexError(f"无法连接 AI 接口：{exc.reason}") from exc
        except TimeoutError as exc:
            raise AiRegexError("AI 接口请求超时。") from exc

        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise AiRegexError(f"AI 接口返回内容无法解析为 JSON：{raw[:300]}") from exc

    def _api_url(self, path: str) -> str:
        base = self._normalized_base_url()
        return base.rstrip("/") + path

    def _normalized_base_url(self) -> str:
        base = self._settings.base_url.strip().rstrip("/")
        if base and not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", base):
            base = "https://" + base
        for suffix in ("/chat/completions", "/models"):
            if base.endswith(suffix):
                base = base[: -len(suffix)]
                break

        parts = urlsplit(base)
        normalized_path = parts.path.rstrip("/")
        segments = [segment for segment in normalized_path.split("/") if segment]
        if not segments or not re.fullmatch(r"v\d+(?:[a-zA-Z0-9_-]*)?", segments[-1]):
            normalized_path = normalized_path + "/v1"

        return urlunsplit((parts.scheme, parts.netloc, normalized_path, "", ""))

    @staticmethod
    def _extract_content(payload: dict) -> str:
        try:
            content = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AiRegexError(f"AI 接口返回结构异常：{str(payload)[:300]}") from exc
        if not isinstance(content, str):
            raise AiRegexError("AI 接口返回的内容不是文本。")
        return content

    def _parse_rules(self, payload: dict, *, expected_type: str) -> list[GeneratedRegexRule]:
        content = self._extract_content(payload).strip()
        parsed = self._loads_tolerant(content)
        if not isinstance(parsed, dict):
            raise AiRegexError(f"AI 未返回有效的规则 JSON：{content[:300]}")

        raw_rules = parsed.get("rules")
        if not isinstance(raw_rules, list):
            raise AiRegexError(f"AI 返回结构缺少 rules 数组：{content[:300]}")

        rules: list[GeneratedRegexRule] = []
        for raw in raw_rules:
            if not isinstance(raw, dict):
                continue
            pattern = str(raw.get("pattern", "")).strip()
            if not pattern:
                continue
            try:
                confidence = float(raw.get("confidence", 0.0))
            except (TypeError, ValueError):
                confidence = 0.0
            rules.append(
                GeneratedRegexRule(
                    name=str(raw.get("name", "AI生成规则")).strip() or "AI生成规则",
                    type=expected_type,
                    pattern=pattern,
                    replacement=str(raw.get("replacement", "")),
                    description=str(raw.get("description", "")).strip(),
                    confidence=max(0.0, min(1.0, confidence)),
                )
            )

        if not rules:
            raise AiRegexError("AI 未生成可用的正则规则。")
        return rules

    @staticmethod
    def _loads_tolerant(content: str):
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            pass
        match = _JSON_OBJECT_RE.search(content)
        if match:
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                return None
        return None
