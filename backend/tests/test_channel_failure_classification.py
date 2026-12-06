import pytest

from app.channel_health import classify_failure
from app.errors import ApiError


@pytest.mark.parametrize("error,category,safe", [
    (ApiError("", 502, "provider_unreachable", details={"phase": "connect", "outcomeUnknown": False}), "connect", True),
    (ApiError("", 504, "provider_connect_timeout", details={"phase": "connect", "outcomeUnknown": False}), "connect", True),
    (ApiError("", 504, "provider_response_timeout", details={"phase": "read", "outcomeUnknown": True}), "transport", False),
    (ApiError("", 504, "provider_response_timeout", details={"phase": "write", "outcomeUnknown": True}), "transport", False),
    (ApiError("", 504, "provider_response_timeout", details={"phase": "pool", "outcomeUnknown": False}), None, False),
    (ApiError("", 429, "provider_request_failed"), "rate_limit", False),
    (ApiError("", 401, "provider_request_failed"), "authentication", False),
    (ApiError("", 403, "provider_request_failed"), None, False),
    (ApiError("", 401, "invalid_api_key"), None, False),
    (ApiError("", 503, "provider_request_failed"), "server", False),
    (ApiError("", 502, "tokenhub_request_failed"), None, False),
    (ApiError("", 400, "provider_request_failed"), None, False),
    (ApiError("", 503, "model_capacity_exceeded"), None, False),
    (ApiError("", 429, "provider_channel_capacity_limited", headers={"Retry-After": "1"}), None, False),
    (ApiError("", 502, "provider_response_invalid"), "invalid_response", False),
])
def test_failure_classification_requires_positive_unsent_evidence(error, category, safe):
    result = classify_failure(error)
    assert result.category == category
    assert result.safe_to_retry is safe


@pytest.mark.parametrize("status,expected", [(400, None), (401, "authentication"), (403, None), (429, "rate_limit"), (503, "server")])
def test_tokenhub_classification_uses_original_status(status, expected):
    error = ApiError("", 502, "tokenhub_request_failed")
    error.upstream_status = status
    assert classify_failure(error).category == expected
