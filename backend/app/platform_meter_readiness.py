"""Readiness checks shared by model publication and billing cutover."""

from __future__ import annotations

from typing import Any

from .billing import BillingManager
from .platform_meter_registry import get_meter_rule, meter_rule_ready
from .platform_tokenizer import TOKENIZER_VERSION


# Only algorithms that are implemented and exercised by the request path are
# publishable. Media algorithms are added here when their full lifecycle is
# integrated, rather than merely because a primitive parser exists.
AVAILABLE_ALGORITHMS = frozenset({
    TOKENIZER_VERSION,
    "image-items-v1",
    "local-duration-v1",
    "image-and-duration-v1",
    "unicode-characters-v1",
})


def catalog_operations(model: dict[str, Any]) -> tuple[str, ...]:
    modality = model.get("modality")
    capabilities = model.get("capabilities") or {}
    if modality == "text":
        return tuple(name for name in ("chat", "responses") if capabilities.get(name))
    if modality == "image":
        operations = ["image"] if capabilities.get("generations") else []
        if capabilities.get("asyncTasks"):
            operations.append("image_task")
        return tuple(operations)
    if modality == "video":
        return ("video",)
    if modality == "embedding":
        operations = ["embeddings"] if capabilities.get("embeddings") else []
        if capabilities.get("multimodal"):
            operations.append("embeddings_multimodal")
        return tuple(operations)
    if modality == "audio":
        protocol_to_operation = {
            "speech_tts": ("tts", "speech"),
            "speech_asr": ("transcription", "transcriptions"),
            "speech_audio_generation": ("audio_generation", "audioGenerations"),
        }
        result = protocol_to_operation.get(model.get("protocol"))
        return (result[0],) if result and capabilities.get(result[1]) else ()
    return ()


def _sales_rules(manager: BillingManager, alias: str, month: str, source: str) -> tuple[list[dict[str, Any]], set[tuple[str, str]]]:
    model = manager._catalog_model(alias)
    templates = manager._platform_rule_templates(model)
    dimensions = {(row["metric"], row["dimension"]) for row in templates}
    if source == "draft":
        with manager.database.connect() as connection:
            rows = connection.execute(
                "SELECT metric,dimension,unit_size,unit_price_micros FROM platform_sales_rate_drafts "
                "WHERE model_alias=? AND effective_month=? ORDER BY metric,dimension",
                (alias, month),
            ).fetchall()
        sale_rules = [{"metric": row["metric"], "dimension": row["dimension"],
                       "unit_size": row["unit_size"], "unit_price_micros": row["unit_price_micros"]}
                      for row in rows]
    else:
        rows = manager._resolved_sales_rates(alias, month)
        sale_rules = [{"metric": row["metric"], "dimension": row["dimension"],
                       "unit_size": row["unit_size"], "unit_price_micros": row["unit_price_micros"]}
                      for row in rows]
    return sale_rules, dimensions


def platform_operation_ready(
    manager: BillingManager,
    alias: str,
    operation: str,
    month: str,
    *,
    source: str = "live",
) -> bool:
    if get_meter_rule(alias, operation) is None:
        return False
    try:
        sales_rules, dimensions = _sales_rules(manager, alias, month, source)
    except (KeyError, ValueError):
        return False
    rule = get_meter_rule(alias, operation)
    assert rule is not None
    sales_rules = [price for price in sales_rules if price["metric"] in rule.permitted_metrics]
    dimensions = {(metric, dimension) for metric, dimension in dimensions if metric in rule.permitted_metrics}
    return meter_rule_ready(
        alias,
        operation,
        sales_rules,
        required_dimensions=frozenset(dimensions),
        available_algorithms=AVAILABLE_ALGORITHMS,
    )


def platform_operation_paused(database: Any, alias: str, operation: str) -> bool:
    with database.connect() as connection:
        row = connection.execute(
            "SELECT status FROM platform_meter_operation_controls WHERE model_alias=? AND operation=?",
            (alias, operation),
        ).fetchone()
    return bool(row and row["status"] == "paused")


def catalog_cutover_readiness(manager: BillingManager, month: str) -> dict[str, Any]:
    """Check every enabled catalog operation against complete draft prices."""
    with manager.database.connect() as connection:
        models = [dict(row) for row in connection.execute(
            "SELECT alias,modality,protocol,capabilities_json FROM model_catalog WHERE enabled=1 ORDER BY alias"
        ).fetchall()]
    import json

    operations: list[dict[str, Any]] = []
    for model in models:
        try:
            capabilities = json.loads(model.pop("capabilities_json") or "{}")
        except (TypeError, ValueError):
            capabilities = {}
        if not isinstance(capabilities, dict):
            capabilities = {}
        model["capabilities"] = capabilities
        model_ops = catalog_operations(model)
        if not model_ops:
            operations.append({"model": model["alias"], "operation": "catalog_operation_missing", "ready": False})
        for operation in model_ops:
            ready = platform_operation_ready(manager, model["alias"], operation, month, source="draft")
            operations.append({"model": model["alias"], "operation": operation, "ready": ready})
    return {"month": month, "ready": bool(operations) and all(item["ready"] for item in operations),
            "operations": operations}
