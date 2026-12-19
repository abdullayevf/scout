"""Gemini over plain HTTP.

The official SDK adds over a second of CPU to every cold start, which matters
on hosts that meter CPU time, and Scout needs only two endpoints.
"""

import json
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from apps.shared.config import settings


class LLMUnavailable(Exception):
    """Quota, key, network or server trouble: the same input may work later."""


_retry_unavailable = retry(
    retry=retry_if_exception_type(LLMUnavailable),
    stop=stop_after_attempt(3),
    wait=wait_exponential(min=1, max=8),
    reraise=True,
)


class GeminiClient:
    def __init__(self) -> None:
        self._http = httpx.Client(
            base_url="https://generativelanguage.googleapis.com/v1beta/",
            headers={"x-goog-api-key": settings.google_api_key},
            timeout=60.0,
        )

    @_retry_unavailable
    def generate_json(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        """Generate an object matching `schema`, a standard JSON Schema."""
        body = self._post(
            settings.gemini_model,
            "generateContent",
            {
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "responseJsonSchema": schema,
                    "temperature": 0.1,
                },
            },
        )
        candidates = body.get("candidates") or []
        if not candidates:
            raise ValueError(f"Gemini returned no answer: {body.get('promptFeedback')}")
        parts = candidates[0].get("content", {}).get("parts", [])
        return json.loads("".join(p.get("text", "") for p in parts if not p.get("thought")))

    @_retry_unavailable
    def embed(self, text: str) -> list[float]:
        body = self._post(
            settings.gemini_embed_model, "embedContent", {"content": {"parts": [{"text": text}]}}
        )
        return body["embedding"]["values"]

    def _post(self, model: str, method: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            r = self._http.post(f"models/{model}:{method}", json=payload)
        except httpx.TransportError as e:
            raise LLMUnavailable(str(e)) from e
        if r.status_code in (401, 403, 429) or r.status_code >= 500:
            raise LLMUnavailable(f"HTTP {r.status_code}: {r.text[:300]}")
        if r.is_error:
            raise ValueError(f"Gemini rejected the request: HTTP {r.status_code}: {r.text[:300]}")
        return r.json()
