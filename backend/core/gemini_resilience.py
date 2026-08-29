"""Process-wide Gemini failure cooldown to keep local workflows responsive."""
from __future__ import annotations

import threading
import time


class GeminiCircuitBreaker:
    _lock = threading.Lock()
    _unavailable_until = 0.0
    _reason: str | None = None

    @classmethod
    def available(cls) -> bool:
        with cls._lock:
            return time.monotonic() >= cls._unavailable_until

    @classmethod
    def current_warning(cls) -> str | None:
        with cls._lock:
            if time.monotonic() < cls._unavailable_until:
                return cls._reason or "Gemini is temporarily unavailable; deterministic analysis was retained."
            return None

    @classmethod
    def record_failure(cls, exc: Exception) -> None:
        code = getattr(exc, "code", None)
        cooldown = 60.0 if code == 429 else 15.0
        label = f"HTTP {code}" if code else type(exc).__name__
        with cls._lock:
            cls._unavailable_until = time.monotonic() + cooldown
            cls._reason = f"Gemini is temporarily unavailable ({label}); deterministic analysis was retained."

    @classmethod
    def record_success(cls) -> None:
        with cls._lock:
            cls._unavailable_until = 0.0
            cls._reason = None
