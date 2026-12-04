"""Public model error normalization without supplier identifiers."""

from typing import Any

from .errors import ApiError


_DETAIL_KEYS = {"param", "fields", "taskId", "outcomeUnknown", "automaticRetry", "phase"}
_UPSTREAM_PREFIXES = ("provider_", "tokenhub_", "vega_")
_LOCAL_PROVIDER_ERRORS = {"provider_channel_capacity_limited"}


def public_model_error(error: ApiError, request_id: str | None) -> tuple[int, dict[str, Any], dict[str, str]]:
    """Return a stable error body and a conservative response-header allowlist."""
    upstream = error.code.startswith(_UPSTREAM_PREFIXES) and error.code not in _LOCAL_PROVIDER_ERRORS
    status = error.status_code
    code = error.code
    message = error.message
    if upstream:
        if status in (401, 403):
            status = 502
        if status == 429:
            message, code = "模型服务请求过于频繁，请稍后重试", "model_rate_limited"
        elif status == 504:
            message, code = "模型服务请求超时", "model_request_timeout"
        elif status < 500:
            message, code = "模型服务无法处理该请求", "model_request_rejected"
        else:
            message, code = "模型服务暂时不可用", "model_service_unavailable"
    details = {key: value for key, value in error.details.items() if key in _DETAIL_KEYS}
    # Parameter names, task IDs, and retry flags originate from local validation.
    # Do not copy arbitrary nested upstream values through these fields.
    for key in list(details):
        value = details[key]
        if key in {"outcomeUnknown", "automaticRetry"}:
            if not isinstance(value, bool):
                del details[key]
        elif key == "fields":
            if not isinstance(value, list) or any(not isinstance(item, str) or len(item) > 128 for item in value):
                del details[key]
        elif not isinstance(value, str) or len(value) > 128:
            del details[key]
    body: dict[str, Any] = {
        "error": {"message": message, "type": "invalid_request_error" if status < 500 else "upstream_error",
                  "param": details.get("param"), "code": code},
        "request_id": request_id,
    }
    if details:
        body["error"]["details"] = details
    headers = {key: value for key, value in error.headers.items()
               if key.lower() == "retry-after" and isinstance(value, str) and value.isdecimal() and len(value) <= 10}
    return status, body, headers
