import pytest

from app.errors import ApiError
from app.platform_errors import public_model_error


@pytest.mark.parametrize("code", ["provider_request_failed", "tokenhub_request_failed"])
def test_provider_errors_are_normalized_and_do_not_expose_upstream(code):
    error = ApiError("secret provider xyz failed", 401, code,
                     details={"upstreamRequestId": "supplier-id", "upstreamCode": "supplier-code",
                              "automaticRetry": False, "outcomeUnknown": True},
                     headers={"X-Provider-Id": "supplier-id", "Retry-After": "5"})
    status, body, headers = public_model_error(error, "req-platform")
    assert status == 502
    assert body["error"]["code"] == "model_service_unavailable"
    assert body["error"]["details"] == {"automaticRetry": False, "outcomeUnknown": True}
    assert body["request_id"] == "req-platform"
    assert "supplier" not in str(body) and "provider xyz" not in str(body)
    assert headers == {"Retry-After": "5"}


def test_local_error_keeps_safe_recovery_information():
    error = ApiError("任务结果未确认", 409, "idempotency_outcome_unknown",
                     details={"taskId": "vid_123", "outcomeUnknown": True, "automaticRetry": False,
                              "upstreamRequestId": "private"})
    status, body, _ = public_model_error(error, "req-platform")
    assert status == 409
    assert body["error"]["code"] == "idempotency_outcome_unknown"
    assert body["error"]["details"] == {"taskId": "vid_123", "outcomeUnknown": True, "automaticRetry": False}


def test_local_provider_capacity_error_keeps_its_code_and_retry_after():
    error = ApiError(
        "所有渠道当前均达到容量上限，请稍后重试",
        429,
        "provider_channel_capacity_limited",
        headers={"Retry-After": "1"},
    )
    status, body, headers = public_model_error(error, "req")
    assert status == 429
    assert body["error"]["code"] == "provider_channel_capacity_limited"
    assert headers == {"Retry-After": "1"}


@pytest.mark.parametrize("status,code", [(429, "model_rate_limited"), (504, "model_request_timeout"),
                                         (400, "model_request_rejected"), (503, "model_service_unavailable")])
def test_upstream_error_classes_remain_useful(status, code):
    actual, body, _ = public_model_error(ApiError("upstream", status, "provider_request_failed"), "req")
    assert actual == status
    assert body["error"]["code"] == code
