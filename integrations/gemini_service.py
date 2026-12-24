"""Google Gemini API service wrapper using python-dotenv and google-genai.

Loads GEMINI_API_KEY and GEMINI_MODEL from .env without ever exposing keys in
logs or return payloads, and classifies missing-key, invalid-key, quota,
network, and timeout errors cleanly.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

logger = logging.getLogger(__name__)

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_TIMEOUT_SECONDS = 30.0
_PLACEHOLDER_VALUES = {"", "your_gemini_api_key_here", "replace_me", "changeme"}


def load_gemini_config(env_path: str | Path | None = None) -> tuple[str | None, str]:
    """Load GEMINI_API_KEY and GEMINI_MODEL from .env / environment."""
    if env_path is not None:
        load_dotenv(dotenv_path=Path(env_path), override=False)
    else:
        load_dotenv(override=False)

    raw_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    api_key = raw_key.strip() if isinstance(raw_key, str) else None
    if api_key in _PLACEHOLDER_VALUES:
        api_key = None

    model = (os.environ.get("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip()
    return api_key, model


def _classify_gemini_error(exc: Exception) -> tuple[str, str]:
    """Map an exception to a safe (error_type, message) without leaking any API key."""
    msg = str(exc)
    lower = msg.lower()

    if "timeout" in lower or "timed out" in lower or isinstance(exc, TimeoutError):
        return "timeout_error", "Gemini API request timed out."
    if any(k in lower for k in ("api_key_invalid", "api key not valid", "invalid api key", "permission_denied", "401", "403", "unauthenticated")):
        return "invalid_api_key", "Gemini API key was rejected or lacks permission."
    if any(k in lower for k in ("resource_exhausted", "quota", "rate limit", "429")):
        return "quota_error", "Gemini API quota or rate limit exceeded."
    if any(k in lower for k in ("404", "not_found", "is no longer available", "model not found")):
        return "invalid_model", "Configured Gemini model was not found or is unavailable."
    if any(k in lower for k in ("connection", "network", "dns", "name or service not known", "getaddrinfo", "ssl", "unreachable")):
        return "network_error", f"Network error reaching Gemini API: {type(exc).__name__}."
    return "api_error", f"Gemini API call failed ({type(exc).__name__})."


def generate_gemini_response(
    prompt: str,
    *,
    model: str | None = None,
    api_key: str | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    env_path: str | Path | None = None,
) -> dict[str, Any]:
    """Send a prompt to Gemini and return a structured result dict (never exposes API key)."""
    if not str(prompt).strip():
        return {
            "status": "error",
            "error_type": "invalid_input",
            "message": "Prompt cannot be empty.",
            "model": model or DEFAULT_GEMINI_MODEL,
            "text": None,
        }

    loaded_key, loaded_model = load_gemini_config(env_path=env_path)
    effective_key = api_key if api_key is not None else loaded_key
    effective_model = model or loaded_model

    if not effective_key or effective_key.strip() in _PLACEHOLDER_VALUES:
        return {
            "status": "error",
            "error_type": "missing_api_key",
            "message": "GEMINI_API_KEY is missing or still set to a placeholder in .env.",
            "model": effective_model,
            "text": None,
        }

    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        return {
            "status": "error",
            "error_type": "missing_dependency",
            "message": f"google-genai SDK is not installed: {exc}",
            "model": effective_model,
            "text": None,
        }

    try:
        # google-genai HttpOptions timeout is in milliseconds.
        http_opts = types.HttpOptions(timeout=int(timeout_seconds * 1000))
        client = genai.Client(api_key=effective_key, http_options=http_opts)
        response = client.models.generate_content(
            model=effective_model,
            contents=prompt,
        )
        text = getattr(response, "text", None)
        if not text or not str(text).strip():
            return {
                "status": "error",
                "error_type": "empty_response",
                "message": "Gemini returned an empty response.",
                "model": effective_model,
                "text": None,
            }
        return {
            "status": "success",
            "error_type": None,
            "message": "Gemini API call succeeded.",
            "model": effective_model,
            "text": str(text).strip(),
        }
    except Exception as exc:
        err_type, safe_msg = _classify_gemini_error(exc)
        logger.warning("Gemini request failed [%s]: %s", err_type, safe_msg)
        return {
            "status": "error",
            "error_type": err_type,
            "message": safe_msg,
            "model": effective_model,
            "text": None,
        }
