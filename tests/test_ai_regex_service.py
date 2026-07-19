from __future__ import annotations

import json
import urllib.error

import pytest

from core.ai_regex_service import AiRegexError, AiRegexService
from models.ai_settings import AiSettings
from models.document_state import DocumentState


class _Response:
    def __init__(self, payload: dict) -> None:
        self._raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args) -> None:
        return None

    def read(self) -> bytes:
        return self._raw


def _settings() -> AiSettings:
    return AiSettings(
        enabled=True,
        base_url="api.example.com",
        api_key="token",
        model="test-model",
    )


def test_list_models_uses_normalized_url_and_authorization(monkeypatch) -> None:
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["method"] = request.get_method()
        captured["authorization"] = request.get_header("Authorization")
        captured["timeout"] = timeout
        return _Response({"data": [{"id": "z-model"}, {"id": "a-model"}]})

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    models = AiRegexService(_settings()).list_models()

    assert models == ["a-model", "z-model"]
    assert captured == {
        "url": "https://api.example.com/v1/models",
        "method": "GET",
        "authorization": "Bearer token",
        "timeout": 120,
    }


def test_generate_rules_parses_mock_chat_response(monkeypatch) -> None:
    content = {
        "rules": [
            {
                "name": "广告",
                "type": "noise",
                "pattern": "^广告$",
                "description": "整行广告",
                "confidence": 1.2,
            }
        ]
    }

    def fake_urlopen(request, timeout):
        body = json.loads(request.data.decode("utf-8"))
        assert request.full_url == "https://api.example.com/v1/chat/completions"
        assert body["model"] == "test-model"
        assert "广告" in body["messages"][1]["content"]
        return _Response({"choices": [{"message": {"content": json.dumps(content)}}]})

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    document = DocumentState.from_text("正文\n广告", None, "UTF-8")

    rules = AiRegexService(_settings()).generate_rules(
        rule_type="noise",
        document=document,
        selected_line_numbers=[2],
    )

    assert len(rules) == 1
    assert rules[0].pattern == "^广告$"
    assert rules[0].type == "noise"
    assert rules[0].confidence == 1.0


def test_network_and_invalid_response_errors_are_user_facing(monkeypatch) -> None:
    def fail_urlopen(_request, timeout):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr("urllib.request.urlopen", fail_urlopen)
    with pytest.raises(AiRegexError, match="无法连接"):
        AiRegexService(_settings()).list_models()

    monkeypatch.setattr(
        AiRegexService,
        "_request_json",
        lambda *_args, **_kwargs: {"choices": []},
    )
    with pytest.raises(AiRegexError, match="结构异常"):
        AiRegexService(_settings()).test_connection()
