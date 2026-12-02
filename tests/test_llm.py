import pytest

from agent import llm as llm_mod
from agent.llm import GeminiLLM, LLMError, MockLLM, build_llm

FIX_PAYLOAD = {"step": {"id": "s1", "tool": "web_search", "purpose": ""}, "args": {"query": "a"},
               "error": {"kind": "empty", "message": "x"}, "alternatives": [], "attempt": 0}


class R:
    def __init__(self, status=200, text_out=None, raw=None):
        self.status_code = status
        self.text = str(raw or text_out)
        self._j = raw if raw is not None else {"candidates": [{"content": {"parts": [{"text": text_out}]}}]}

    def json(self):
        return self._j


def patch_post(monkeypatch, responses):
    calls = []

    def fake(url, headers=None, json=None, timeout=None):
        calls.append({"url": url, "headers": headers, "body": json})
        return responses.pop(0)
    import requests
    monkeypatch.setattr(requests, "post", fake)
    return calls


@pytest.fixture
def gem(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k-test")
    sleeps = []
    return GeminiLLM(sleep=sleeps.append), sleeps


def test_gemini_requires_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(LLMError, match="GEMINI_API_KEY"):
        GeminiLLM()


def test_gemini_request_shape_and_parse(monkeypatch, gem):
    g, _ = gem
    calls = patch_post(monkeypatch, [R(text_out='{"action": "skip", "reason": "r"}')])
    assert g.call("fix", FIX_PAYLOAD)["action"] == "skip"
    c = calls[0]
    assert c["headers"]["x-goog-api-key"] == "k-test" and "gemini" in c["url"] and ":generateContent" in c["url"]
    assert c["body"]["generationConfig"]["responseMimeType"] == "application/json"


def test_gemini_retries_429_with_backoff(monkeypatch, gem):
    g, sleeps = gem
    patch_post(monkeypatch, [R(429, raw={"error": "quota"}), R(503, raw={"error": "busy"}), R(text_out='{"action": "skip"}')])
    assert g.call("fix", FIX_PAYLOAD)["action"] == "skip"
    assert sleeps == [3, 6]


def test_gemini_gives_up_after_persistent_429(monkeypatch, gem):
    g, _ = gem
    patch_post(monkeypatch, [R(429, raw={"e": 1}) for _ in range(5)])
    with pytest.raises(LLMError, match="429"):
        g.call("fix", FIX_PAYLOAD)


def test_gemini_http_error_is_clear(monkeypatch, gem):
    g, _ = gem
    patch_post(monkeypatch, [R(404, raw={"error": {"message": "model not found"}})])
    with pytest.raises(LLMError, match="HTTP 404"):
        g.call("fix", FIX_PAYLOAD)


def test_gemini_reasks_once_on_bad_json(monkeypatch, gem):
    g, _ = gem
    calls = patch_post(monkeypatch, [R(text_out="not json"), R(text_out='{"action": "skip"}')])
    assert g.call("fix", FIX_PAYLOAD)["action"] == "skip"
    assert "not valid JSON" in calls[1]["body"]["contents"][0]["parts"][0]["text"]


def test_gemini_blocked_prompt_is_reported(monkeypatch, gem):
    g, _ = gem
    patch_post(monkeypatch, [R(raw={"promptFeedback": {"blockReason": "SAFETY"}})])
    with pytest.raises(LLMError, match="SAFETY"):
        g.call("fix", FIX_PAYLOAD)


def test_build_llm_auto_selection(monkeypatch):
    for v in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(v, raising=False)
    assert isinstance(build_llm("auto"), MockLLM)
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    assert isinstance(build_llm("auto"), GeminiLLM)


def test_gemini_exhausted_error_includes_google_message(monkeypatch, gem):
    g, _ = gem
    patch_post(monkeypatch, [R(429, raw={"error": {"message": "Quota exceeded for model X, limit: 0"}}) for _ in range(5)])
    with pytest.raises(LLMError, match="limit: 0"):
        g.call("fix", FIX_PAYLOAD)
