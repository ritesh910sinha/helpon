import json
from collections.abc import Iterator
from functools import lru_cache
from typing import Any

from openai import OpenAI
from tenacity import retry, stop_after_attempt, wait_exponential

from helpon.core.config import get_settings
from helpon.core.logging import get_logger

log = get_logger(__name__)


class LLMClient:
    def __init__(self, model: str, api_key: str, temperature: float, max_tokens: int):
        self.client = OpenAI(api_key=api_key)
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens

    def _log_usage(self, usage: Any, kind: str) -> None:
        if usage:
            log.info("llm %s tokens: prompt=%s completion=%s", kind,
                     getattr(usage, "prompt_tokens", "?"), getattr(usage, "completion_tokens", "?"))

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=10), reraise=True)
    def complete(self, messages: list[dict], **kw) -> str:
        resp = self.client.chat.completions.create(
            model=self.model, messages=messages,
            temperature=kw.get("temperature", self.temperature),
            max_tokens=kw.get("max_tokens", self.max_tokens),
        )
        self._log_usage(resp.usage, "answer")
        return resp.choices[0].message.content or ""

    @retry(stop=stop_after_attempt(2), wait=wait_exponential(min=1, max=4), reraise=True)
    def complete_json(self, messages: list[dict], max_tokens: int = 300) -> dict[str, Any]:
        """JSON mode: the model must return a JSON object (used for query understanding)."""
        resp = self.client.chat.completions.create(
            model=self.model, messages=messages, temperature=0, max_tokens=max_tokens,
            response_format={"type": "json_object"},
        )
        self._log_usage(resp.usage, "json")
        data = json.loads(resp.choices[0].message.content or "{}")
        return data if isinstance(data, dict) else {}

    def stream(self, messages: list[dict]) -> Iterator[str]:
        stream = self.client.chat.completions.create(
            model=self.model, messages=messages, temperature=self.temperature,
            max_tokens=self.max_tokens, stream=True, stream_options={"include_usage": True},
        )
        for event in stream:
            if getattr(event, "usage", None):
                self._log_usage(event.usage, "stream")
            delta = event.choices[0].delta.content if event.choices else None
            if delta:
                yield delta


@lru_cache
def get_llm() -> LLMClient:
    s = get_settings()
    g = s.section("generation")
    return LLMClient(s.llm_model, s.openai_api_key, g.get("temperature", 0.1), g.get("max_tokens", 800))
