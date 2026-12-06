from __future__ import annotations

from typing import Any

from fastapi import Request

from .errors import ApiError
from .security import ApiPrincipal


async def reserve_toc_request(
    request: Request,
    principal: ApiPrincipal,
    *,
    alias: str,
    operation: str,
    payload: dict[str, Any],
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    wallet = request.app.state.toc_wallet
    if wallet.account_for_key(principal.id) is None:
        return {"reservationId": None, "accountId": None, "payload": payload, "replay": False}
    if operation in {"image", "video"} and not idempotency_key:
        raise ApiError("ToC图片和视频请求必须提供Idempotency-Key", 422, "idempotency_key_required")
    model = request.app.state.toc_model_catalog.get_model(principal.project_name, alias)
    if model is None:
        raise ApiError("该模型或调用模式尚未开放ToC计费", 422, "toc_model_not_billable")
    request_bytes = len(await request.body())
    return wallet.reserve_model_request(
        principal.id,
        str(getattr(request.state, "request_id", "")),
        model,
        operation,
        payload,
        request_bytes=request_bytes,
        idempotency_key=idempotency_key,
    )


def failed_request_outcome(error: BaseException) -> str:
    details = getattr(error, "details", None)
    if isinstance(details, dict):
        if details.get("outcomeUnknown") is True:
            return "unknown"
        if details.get("outcomeUnknown") is False:
            return "rejected"
    status = getattr(error, "status_code", None)
    if isinstance(status, int) and status < 500:
        return "rejected"
    return "unknown"
