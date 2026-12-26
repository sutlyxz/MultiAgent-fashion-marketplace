"""Gemini LLM factory for Clothify's Customer Support Chatbot.

Never pretends an LLM call succeeded when GEMINI_API_KEY is missing or set to
the development placeholder ``"mock-gemini-key"``.
"""

import logging
import os
from functools import lru_cache
from typing import Any, Dict, Optional

from app.config import settings

logger = logging.getLogger(__name__)

MOCK_GEMINI_KEY_PLACEHOLDER = "mock-gemini-key"
DEFAULT_GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
DEFAULT_GEMINI_TIMEOUT = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "15"))
DEFAULT_GEMINI_MAX_RETRIES = int(os.getenv("GEMINI_MAX_RETRIES", "1"))


class LLMConfigurationError(RuntimeError):
    """Raised when a live Gemini LLM client is required but not configured."""


def is_gemini_configured(api_key: Optional[str] = None) -> bool:
    """Return True only when a non-placeholder Gemini API key is configured."""
    raw_key = settings.GEMINI_API_KEY if api_key is None else api_key
    if not raw_key:
        return False
    cleaned = raw_key.strip()
    if not cleaned or cleaned.lower() == MOCK_GEMINI_KEY_PLACEHOLDER:
        return False
    return True


def get_llm_status(
    model: Optional[str] = None,
    api_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Return truthful metadata describing whether live Gemini calls are enabled."""
    configured = is_gemini_configured(api_key)
    return {
        "configured": configured,
        "mode": "live" if configured else "fallback_no_key",
        "model": model or DEFAULT_GEMINI_MODEL,
    }


def _resolve_thinking_budget(model: str) -> Optional[int]:
    """Return a minimal thinking budget when supported by the target model.

    ``gemini-3.5-flash-lite`` rejects ``thinking_budget=0`` with HTTP 400, so
    skip setting it for ``flash-lite`` unless explicitly overridden via env.
    """
    env_override = os.getenv("GEMINI_THINKING_BUDGET")
    if env_override is not None and env_override.strip() != "":
        try:
            return int(env_override.strip())
        except ValueError:
            logger.warning("Invalid GEMINI_THINKING_BUDGET=%r; ignoring.", env_override)

    model_lower = (model or "").lower()
    if "flash-lite" in model_lower:
        return None
    if "2.5" in model_lower or "3.5-flash" in model_lower:
        return 0
    return None


@lru_cache(maxsize=8)
def _build_cached_gemini_llm(model: str, api_key: str, temperature: float) -> Any:
    """Cache ChatGoogleGenerativeAI clients keyed by (model, api_key, temperature)."""
    from langchain_google_genai import ChatGoogleGenerativeAI

    thinking_budget = _resolve_thinking_budget(model)
    kwargs: Dict[str, Any] = {
        "model": model,
        "google_api_key": api_key,
        "temperature": temperature,
        "timeout": DEFAULT_GEMINI_TIMEOUT,
        "max_retries": DEFAULT_GEMINI_MAX_RETRIES,
    }
    if thinking_budget is not None:
        kwargs["thinking_budget"] = thinking_budget

    logger.info(
        "[chatbot.llm] initialized client model=%s timeout=%.1fs max_retries=%d thinking_budget=%s",
        model,
        DEFAULT_GEMINI_TIMEOUT,
        DEFAULT_GEMINI_MAX_RETRIES,
        thinking_budget,
    )
    return ChatGoogleGenerativeAI(**kwargs)


def clear_gemini_llm_cache() -> None:
    """Clear cached Gemini LLM client instances."""
    _build_cached_gemini_llm.cache_clear()


def create_gemini_llm(
    model: Optional[str] = None,
    temperature: float = 0.2,
    api_key: Optional[str] = None,
    raise_on_missing: bool = False,
) -> Optional[Any]:
    """Return a cached ``ChatGoogleGenerativeAI`` client using ``settings.GEMINI_API_KEY``.

    Returns ``None`` (and logs a warning) when no real API key is configured so
    callers explicitly enter deterministic fallback mode rather than pretending
    an LLM call succeeded. Set ``raise_on_missing=True`` to fail fast instead.
    """
    resolved_model = model or DEFAULT_GEMINI_MODEL
    resolved_key = settings.GEMINI_API_KEY if api_key is None else api_key

    if not is_gemini_configured(resolved_key):
        message = (
            "GEMINI_API_KEY is not configured or is set to the mock placeholder "
            f"('{MOCK_GEMINI_KEY_PLACEHOLDER}'). Live Gemini calls are disabled."
        )
        if raise_on_missing:
            raise LLMConfigurationError(message)
        logger.warning(message)
        return None

    return _build_cached_gemini_llm(
        resolved_model,
        resolved_key.strip(),
        temperature,
    )
