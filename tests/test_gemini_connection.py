"""Real Gemini API connection and error-handling tests (never exposes API keys)."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from integrations.gemini_service import (
    _classify_gemini_error,
    generate_gemini_response,
    load_gemini_config,
)


def test_1_env_config_loaded() -> None:
    api_key, model = load_gemini_config(PROJECT_ROOT / ".env")
    assert bool(api_key), "GEMINI_API_KEY must be present and non-placeholder in .env"
    assert bool(model), "GEMINI_MODEL must be configured in .env"


def test_2_error_handling_checks() -> None:
    missing_res = generate_gemini_response("Hello", api_key="")
    assert missing_res["status"] == "error"
    assert missing_res["error_type"] == "missing_api_key"

    t1, _ = _classify_gemini_error(TimeoutError("request timed out"))
    t2, _ = _classify_gemini_error(RuntimeError("429 RESOURCE_EXHAUSTED quota exceeded"))
    t3, _ = _classify_gemini_error(RuntimeError("API_KEY_INVALID: API key not valid"))
    t4, _ = _classify_gemini_error(ConnectionError("Network unreachable"))

    assert t1 == "timeout_error"
    assert t2 == "quota_error"
    assert t3 == "invalid_api_key"
    assert t4 == "network_error"


def test_3_real_gemini_api_call() -> None:
    prompt = "Explain what business revenue means in simple English."
    res = generate_gemini_response(prompt, env_path=PROJECT_ROOT / ".env")
    assert res["status"] == "success", f"Gemini API call failed: {res.get('error_type')} - {res.get('message')}"
    assert res.get("text") and res["text"].strip(), "Gemini returned an empty response"


def main() -> int:
    tests = [
        ("1. .env GEMINI_API_KEY & GEMINI_MODEL loaded", test_1_env_config_loaded),
        ("2. Error handling (missing/invalid key, quota, network, timeout)", test_2_error_handling_checks),
        ("3. Real Gemini API test prompt", test_3_real_gemini_api_call),
    ]
    print("=" * 84)
    print("BusinessPulse Analytics - Gemini API Connection Test Suite")
    print("=" * 84)
    passed = 0
    for label, fn in tests:
        try:
            fn()
            passed += 1
            print(f"{label:<68} : PASS")
        except AssertionError as exc:
            print(f"{label:<68} : FAIL ({exc})")
    print("-" * 84)
    print(f"Summary: {passed}/{len(tests)} Gemini connection tests passed -> {'PASS' if passed == len(tests) else 'FAIL'}")
    print("=" * 84)
    return 0 if passed == len(tests) else 1


if __name__ == "__main__":
    sys.exit(main())
