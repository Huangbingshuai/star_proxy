"""Transactional storage for platform measurements.

Callers own the transaction, so a measurement can be recorded atomically with
its inference usage. Supplier measurements remain in their historical table.
"""

import json
import math
import sqlite3
from decimal import Decimal, InvalidOperation
from datetime import datetime, timedelta, timezone
from typing import Any


def platform_meter_is_active(database: Any, started_at: int | float | str) -> bool:
    """Return whether a request began in the immutable platform-meter period."""
    with database.connect() as connection:
        row = connection.execute("SELECT MIN(effective_month) FROM platform_meter_cutovers").fetchone()
    cutoff = row[0] if row else None
    if not cutoff:
        return False
    try:
        if isinstance(started_at, str) and not started_at.isdigit():
            parsed = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
        else:
            numeric = float(started_at)
            if numeric > 10_000_000_000:
                numeric /= 1000
            parsed = datetime.fromtimestamp(numeric, timezone.utc)
        local = parsed.astimezone(timezone(timedelta(hours=8)))
    except (TypeError, ValueError, OverflowError, OSError):
        return False
    return f"{local.year:04d}-{local.month:02d}" >= str(cutoff)




def _metrics_json(metrics: dict[str, Any]) -> str:
    if not isinstance(metrics, dict):
        raise ValueError("平台计量必须是对象")
    normalized: dict[str, int | float | str] = {}
    for key, value in metrics.items():
        if not isinstance(key, str) or not key:
            raise ValueError("平台计量指标无效")
        if isinstance(value, Decimal):
            if not value.is_finite() or value < 0 or value > 2**63 - 1:
                raise ValueError("平台计量数值无效")
            normalized[key] = str(value)
            continue
        if isinstance(value, str):
            if not value or len(value) > 128 or value.strip() != value:
                raise ValueError("平台计量数值无效")
            try:
                decimal_value = Decimal(value)
            except InvalidOperation as error:
                raise ValueError("平台计量数值无效") from error
            if not decimal_value.is_finite() or decimal_value < 0 or decimal_value > 2**63 - 1:
                raise ValueError("平台计量数值无效")
            normalized[key] = str(decimal_value)
            continue
        if (isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0
                or value > 2**63 - 1 or (isinstance(value, float) and not math.isfinite(value))):
            raise ValueError("平台计量数值无效")
        normalized[key] = value
    return json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def record_platform_measurement(
    connection: sqlite3.Connection,
    *,
    usage_id: str,
    model_alias: str,
    channel_id: str,
    operation: str,
    metrics: dict[str, Any],
    meter_version: str,
    measurement_method: str,
    tokenizer_version: str | None = None,
    pending_reason: str | None = None,
) -> None:
    """Insert once; allow a pending measurement to become complete once.

    Exact replays are harmless. A conflicting completed measurement cannot be
    overwritten by a retry or a later rule version.
    """
    if not all(isinstance(v, str) and v for v in (usage_id, model_alias, channel_id, operation, meter_version, measurement_method)):
        raise ValueError("平台计量身份或规则无效")
    if tokenizer_version is not None and (not isinstance(tokenizer_version, str) or not tokenizer_version):
        raise ValueError("平台 tokenizer 版本无效")
    if pending_reason is not None and (not isinstance(pending_reason, str) or not pending_reason):
        raise ValueError("平台待核算原因无效")
    status = "pending" if pending_reason is not None else "complete"
    if status == "complete" and not metrics:
        raise ValueError("完整平台计量不能为空")
    metrics_value = _metrics_json(metrics)
    parent = connection.execute(
        "SELECT status FROM inference_usage WHERE id=? AND model_alias=? AND channel_id=?",
        (usage_id, model_alias, channel_id),
    ).fetchone()
    if parent is None or parent[0] != "succeeded":
        raise ValueError("平台计量必须关联成功的原始用量")
    values = (usage_id, model_alias, channel_id, operation, status, metrics_value, meter_version,
              tokenizer_version, measurement_method, pending_reason)
    changed = connection.execute(
        "INSERT INTO platform_usage_measurements "
        "(usage_id,model_alias,channel_id,operation,status,metrics_json,meter_version,"
        "tokenizer_version,measurement_method,pending_reason) VALUES (?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(usage_id) DO NOTHING", values,
    ).rowcount
    if changed:
        return
    current = connection.execute(
        "SELECT usage_id,model_alias,channel_id,operation,status,metrics_json,meter_version,"
        "tokenizer_version,measurement_method,pending_reason FROM platform_usage_measurements WHERE usage_id=?",
        (usage_id,),
    ).fetchone()
    if current is None:
        raise RuntimeError("平台计量写入失败")
    existing = tuple(current)
    if existing == values:
        return
    same_rule = existing[:4] == values[:4] and existing[6:9] == values[6:9]
    if existing[4] == "pending" and status == "complete" and same_rule:
        existing_metrics = json.loads(existing[5])
        final_metrics = json.loads(metrics_value)
        if any(key not in final_metrics or final_metrics[key] != value for key, value in existing_metrics.items()):
            raise ValueError("平台计量与待核算记录冲突")
        changed = connection.execute(
            "UPDATE platform_usage_measurements SET status='complete',metrics_json=?,pending_reason=NULL "
            "WHERE usage_id=? AND status='pending'", (metrics_value, usage_id),
        ).rowcount
        if changed == 1:
            return
    raise ValueError("平台计量与现有记录冲突")
