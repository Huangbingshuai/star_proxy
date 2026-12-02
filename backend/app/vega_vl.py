"""Historical Vega-VL catalogue and billing dimensions; runtime access retired."""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from .vega import VEGA_FX

VERSION = "2026-10-22"
MODEL_CATALOG = tuple(
    (f"wand-vega-vl-1.0-{tier}", f"Vega-VL 1.0 {tier.title()}", "vega", "text", "openai_text",
     f"wand-vega-vl-1.0-{tier}", {"chat": True, "responses": False, "stream": True,
         "imageInput": True, "videoInput": True, "audioInput": True, "fileInput": True,
         "textOnly": tier != "pro", "maxVideos": 10, "thinking": True,
         "billingMetric": "input_tokens", "billingUnit": 1_000_000})
    for tier in ("lite", "flash", "pro")
)
MODELS = {row[0]: row for row in MODEL_CATALOG}
RATES = {}
for _tier, _domestic, _international in (
    ("lite", ("0.7", "2.6", "0.14"), ("0.14", "0.45", "0.028")),
    ("flash", ("3", "15", "0.6"), ("0.44", "2.21", "0.088")),
    ("pro", ("8", "40", "1"), ("1.25", "6.25", "0.15")),
):
    RATES[f"wand-vega-vl-1.0-{_tier}"] = tuple(
        (metric, site, 1_000_000, (Decimal(price) * multiplier).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP))
        for site, prices, multiplier in (("domestic", _domestic, Decimal(1)), ("international", _international, VEGA_FX))
        for metric, price in zip(("input_tokens", "output_tokens", "cached_input_tokens"), prices)
    )


def measurements(row: dict[str, Any]):
    site = row.get("usage_dimension")
    if site not in ("domestic", "international"):
        return None, "usage_dimension_unknown"
    values = [row.get(k) for k in ("input_tokens", "output_tokens", "cached_input_tokens")]
    if any(type(value) is not int or value < 0 for value in values):
        return None, "usage_unknown"
    inputs, outputs, cached = values
    if cached > inputs:
        return None, "usage_invalid"
    return [("input_tokens", site, Decimal(inputs - cached)), ("output_tokens", site, Decimal(outputs)),
            ("cached_input_tokens", site, Decimal(cached))], None
