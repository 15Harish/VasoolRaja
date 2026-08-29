"""Bounded structured Gemini reasoning used only after deterministic retrieval."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Generic, TypeVar

from pydantic import BaseModel
from pydantic import Field

from core.settings import Settings, get_settings
from core.gemini_resilience import GeminiCircuitBreaker


OutputT = TypeVar("OutputT", bound=BaseModel)


class GeminiNarrative(BaseModel):
    summary: str = Field(min_length=1, max_length=700)
    confidence: float = Field(ge=0, le=1)


@dataclass(frozen=True)
class GeminiReasoningResult(Generic[OutputT]):
    output: OutputT | None
    warning: str | None = None


class GeminiStructuredReasoner:
    """Call Gemini with a Pydantic response schema and a bounded context."""

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()

    @property
    def enabled(self) -> bool:
        return self.settings.gemini_configured

    def reason(
        self,
        *,
        schema: type[OutputT],
        system_instruction: str,
        context: dict,
        max_output_tokens: int = 1200,
    ) -> GeminiReasoningResult[OutputT]:
        if not self.enabled:
            return GeminiReasoningResult(None)
        if not GeminiCircuitBreaker.available():
            return GeminiReasoningResult(None, GeminiCircuitBreaker.current_warning())
        try:
            from google import genai
            from google.genai import types
        except ImportError:
            return GeminiReasoningResult(None, "Gemini SDK is unavailable; deterministic reasoning was retained.")
        try:
            client = genai.Client(
                api_key=self.settings.gemini_api_key,
                http_options=types.HttpOptions(timeout=10_000),
            )
            response = client.models.generate_content(
                model=self.settings.gemini_model,
                contents=json.dumps(context, ensure_ascii=False, default=str)[:80_000],
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    temperature=0,
                    max_output_tokens=max_output_tokens,
                    response_mime_type="application/json",
                    response_schema=schema,
                ),
            )
            if isinstance(response.parsed, schema):
                GeminiCircuitBreaker.record_success()
                return GeminiReasoningResult(response.parsed)
            if isinstance(response.parsed, dict):
                GeminiCircuitBreaker.record_success()
                return GeminiReasoningResult(schema.model_validate(response.parsed))
            value = schema.model_validate_json(response.text)
            GeminiCircuitBreaker.record_success()
            return GeminiReasoningResult(value)
        except Exception as exc:
            GeminiCircuitBreaker.record_failure(exc)
            code = getattr(exc, "code", None)
            label = f"HTTP {code}" if code else type(exc).__name__
            return GeminiReasoningResult(None, f"Gemini reasoning was unavailable ({label}); deterministic evidence analysis was retained.")
