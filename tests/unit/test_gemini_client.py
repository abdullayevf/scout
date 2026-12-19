import json

import pytest
import respx
from httpx import Response

from apps.shared.llm.gemini import GeminiClient, LLMUnavailable

BASE = "https://generativelanguage.googleapis.com/v1beta/models/"
GENERATE = f"{BASE}gemini-3.5-flash-lite:generateContent"


@pytest.fixture(autouse=True)
def _no_retry_wait(monkeypatch):
    monkeypatch.setattr("tenacity.nap.time.sleep", lambda _: None)


@respx.mock
def test_generate_json_sends_schema_and_ignores_thoughts():
    parts = [{"text": "hmm", "thought": True}, {"text": '{"x": '}, {"text": "1}"}]
    route = respx.post(GENERATE).mock(
        return_value=Response(200, json={"candidates": [{"content": {"parts": parts}}]})
    )
    assert GeminiClient().generate_json("hi", schema={"type": "object"}) == {"x": 1}
    request = route.calls.last.request
    assert request.headers["x-goog-api-key"] == "test"
    assert json.loads(request.content)["generationConfig"]["responseJsonSchema"] == {
        "type": "object"
    }


@respx.mock
def test_embed_returns_values():
    respx.post(f"{BASE}gemini-embedding-001:embedContent").mock(
        return_value=Response(200, json={"embedding": {"values": [0.5, 0.25]}})
    )
    assert GeminiClient().embed("hi") == [0.5, 0.25]


@respx.mock
def test_quota_errors_are_retried_then_reported_as_unavailable():
    route = respx.post(GENERATE).mock(return_value=Response(429))
    with pytest.raises(LLMUnavailable):
        GeminiClient().generate_json("hi", schema={})
    assert route.call_count == 3


@respx.mock
def test_bad_input_and_blocked_answers_are_the_inputs_fault():
    route = respx.post(GENERATE).mock(return_value=Response(400))
    with pytest.raises(ValueError):
        GeminiClient().generate_json("hi", schema={})
    assert route.call_count == 1
    route.mock(return_value=Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}}))
    with pytest.raises(ValueError):
        GeminiClient().generate_json("hi", schema={})
