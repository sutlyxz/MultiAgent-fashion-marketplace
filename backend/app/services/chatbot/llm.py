"""Gemini LLM factory for Clothify's Customer Support Chatbot.

Never pretends an LLM call succeeded when GEMINI_API_KEY is missing or set to
the development placeholder ``"mock-gemini-key"``.
"""

import logging
import os
from typing import Any, Dict, Optional

from app.config import settings

logger = logging.getLogger(__name__)

MOCK_GEMINI_KEY_PLACEHOLDER = "mock-gemini-key"
DEFAULT_GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")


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


def create_gemini_llm(
    model: Optional[str] = None,
    temperature: float = 0.2,
    api_key: Optional[str] = None,
    raise_on_missing: bool = False,
) -> Optional[Any]:
    """Create a ``ChatGoogleGenerativeAI`` client using ``settings.GEMINI_API_KEY``.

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

    from langchain_google_genai import ChatGoogleGenerativeAI

    return ChatGoogleGenerativeAI(
        model=resolved_model,
        google_api_key=resolved_key.strip(),
        temperature=temperature,
    )
