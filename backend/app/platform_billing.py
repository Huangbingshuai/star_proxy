"""Translate finalized platform metrics into customer sales quantities."""

import json
from decimal import Decimal, InvalidOperation
from typing import Any


def platform_sales_measurements(
    measurement: dict[str, Any] | None,
    sales_rules: list[dict[str, Any]],
) -> tuple[list[tuple[str, str, Decimal]] | None, str | None]:
    """Resolve only configured sales dimensions without supplier fallbacks.

    Platform JSON keys use ``metric`` or ``metric:dimension``; quantities may
    be integer JSON numbers or decimal strings. Unpriced informational metrics
    such as total_tokens do not become billable components.
    """
    if measurement is None:
        return None, "platform_usage_unknown"
    if str(measurement.get("measurement_method") or "").startswith("shadow_"):
        return None, "platform_usage_shadow"
    if measurement.get("measurement_method") not in {"platform_tokenizer", "platform_media"}:
        return None, "platform_usage_invalid"
    if measurement.get("status") != "complete":
        return None, str(measurement.get("pending_reason") or "platform_usage_unknown")
    if not sales_rules:
        return None, "sales_price_missing"
    try:
        metrics = json.loads(measurement["metrics_json"])
    except (KeyError, TypeError, ValueError):
        return None, "platform_usage_invalid"
    if not isinstance(metrics, dict):
        return None, "platform_usage_invalid"
    result = []
    seen: set[tuple[str, str]] = set()
    groups: set[tuple[str, str]] = set()
    present_groups: set[tuple[str, str]] = set()
    priced_metrics: set[str] = set()
    for rule in sales_rules:
        metric, dimension = rule.get("metric"), rule.get("dimension", "")
        if not isinstance(metric, str) or not metric or not isinstance(dimension, str):
            return None, "sales_price_invalid"
        key = (metric, dimension)
        if key in seen:
            return None, "sales_price_invalid"
        seen.add(key)
        priced_metrics.add(metric)
        group = (metric, dimension.split(":", 1)[0])
        groups.add(group)
        name = f"{metric}:{dimension}" if dimension else metric
        raw = metrics.get(name)
        if raw is None:
            continue
        present_groups.add(group)
        if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
            return None, "platform_usage_invalid"
        try:
            quantity = Decimal(str(raw))
        except (InvalidOperation, ValueError):
            return None, "platform_usage_invalid"
        if not quantity.is_finite() or quantity < 0 or quantity > 2**63 - 1:
            return None, "platform_usage_invalid"
        if metric in {"input_tokens", "output_tokens", "image", "characters"} and quantity != quantity.to_integral_value():
            return None, "platform_usage_invalid"
        result.append((metric, dimension, quantity))
    for name in metrics:
        if not isinstance(name, str):
            return None, "platform_usage_invalid"
        metric, separator, dimension = name.partition(":")
        if metric in priced_metrics and (metric, dimension if separator else "") not in seen:
            return None, "sales_price_missing"
    if groups - present_groups:
        return None, "platform_usage_unknown"
    return result, None
