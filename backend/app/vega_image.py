"""TokenHub Vega image payloads plus historical usage measurement."""
from __future__ import annotations

import base64
import binascii
import io
import json
from decimal import Decimal
from typing import Any
from urllib.parse import urlsplit

from PIL import Image

from .errors import ApiError

VERSION = "2026-10-22"
MODEL_CATALOG = tuple(
    (f"vega-image-1.0-{tier}", f"Vega-Image 1.0 {tier.title()}", "vega", "image", "async_image", f"wand-vega-image-{tier}",
     {"generations": True, "imageInput": True, "maxInputImages": 10,
      "maxInputImageBytes": 20 * 1024 * 1024, "maxInlineImageBytes": 0,
      "maxN": 1, "maxPromptCharacters": 8192,
      "sizes": ["1K", "2K", "4K"], "asyncTasks": True, "billingMetric": "image", "billingUnit": 1,
      "inputFreeCount": 3 if tier == "pro" else None})
    for tier in ("lite", "flash", "pro")
)
MODELS = {row[0]: row for row in MODEL_CATALOG}
RATES = {
    f"vega-image-1.0-{tier}": (("image", "domestic:output", 1, Decimal(price)),
        ("image", "domestic:input:after_three", 1, Decimal("0.1" if tier == "pro" else "0")))
    for tier, price in (("lite", ".162"), ("flash", ".45"), ("pro", ".95"))
}
# The supplied image PDFs contain no international output prices. Those rates
# remain unconfigured rather than converting domestic prices into invented USD.
RATE_DIMENSIONS = ("domestic:output", "domestic:input:after_three", "international:output", "international:input:after_three")
PRESETS = {
    "1:1": (("1024x1024", "1080x1080"), ("2048x2048", "2160x2160"), ("4096x4096",)),
    "2:3": (("1024x1536", "1080x1620"), ("1440x2160",), ("3328x4992",)),
    "3:2": (("1536x1024", "1620x1080"), ("2160x1440",), ("4992x3328",)),
    "3:4": (("1080x1440",), ("1440x1920", "2160x2880"), ("3584x4800",)),
    "4:3": (("1440x1080",), ("1920x1440", "2880x2160"), ("4800x3584",)),
    "9:16": (("720x1280", "1080x1920"), ("1440x2560",), ("2160x3840",)),
    "16:9": (("1280x720", "1920x1080"), ("2560x1440",), ("3840x2160",)),
    "21:9": (("1512x648",), ("2520x1080",), ("5040x2160",)),
}


def invalid(message: str, code: str = "vega_image_parameter_invalid") -> None:
    raise ApiError(message, 422, code)


def output_size(size: Any, ratio: Any = None) -> tuple[str, str]:
    if not isinstance(size, str):
        invalid("size须为1K、2K、4K或文档中的像素预设")
    if ratio is not None and (not isinstance(ratio, str) or ratio not in PRESETS):
        invalid("aspect_ratio无效")
    if size.upper() in ("1K", "2K", "4K", "1080P"):
        return size.upper(), ratio or "1:1"
    for preset_ratio, tiers in PRESETS.items():
        for index, values in enumerate(tiers):
            if size.lower() in values:
                if ratio is not None and ratio != preset_ratio:
                    invalid("size像素预设与aspect_ratio不一致")
                return ("1K", "2K", "4K")[index], preset_ratio
    invalid("size不属于Vega-Image支持的像素预设")


def input_file(value: Any) -> tuple[dict[str, str], int]:
    if not isinstance(value, str) or not value or any(ord(c) < 32 for c in value):
        invalid("参考图片地址无效", "image_input_invalid")
    if value.startswith("data:"):
        header, separator, encoded = value.partition(",")
        mime = header.split(";")[0][5:]
        if not separator or header != f"data:{mime};base64" or mime not in ("image/jpeg", "image/png", "image/webp"):
            invalid("参考图Data URL须为JPEG、PNG或WebP Base64", "image_input_invalid")
        limit = 7 * 1024 * 1024
        if len(encoded) > ((limit + 2) // 3) * 4:
            invalid("内联图片总大小不能超过7 MiB", "image_input_too_large")
        try:
            raw = base64.b64decode(encoded, validate=True)
            with Image.open(io.BytesIO(raw)) as image:
                expected = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}[mime]
                if image.format != expected:
                    invalid("参考图真实格式与Data URL不一致", "image_input_invalid")
                image.verify()
        except (ValueError, OSError, binascii.Error, Image.DecompressionBombError):
            invalid("参考图片Base64或真实媒体内容无效", "image_input_invalid")
        if not raw or len(raw) > limit:
            invalid("内联图片为空或大于7 MiB", "image_input_too_large")
        return {"Type": "Base64", "Base64": encoded}, len(raw)
    try:
        url = urlsplit(value)
        if url.scheme in ("https", "http") and url.hostname and not url.username and not url.password:
            return {"Type": "Url", "Url": value}, 0
    except ValueError:
        pass
    invalid("参考图须为HTTP(S) URL或图片Data URL", "image_input_invalid")




def tokenhub_submit_payload(route: Any, payload: dict[str, Any]) -> dict[str, Any]:
    allowed = {"model", "prompt", "image", "n", "size", "aspect_ratio", "response_format", "stream"}
    if set(payload) - allowed:
        invalid("TokenHub Vega-Image请求包含未确认的字段", "image_parameter_unsupported")
    if payload.get("stream", False) is not False:
        invalid("TokenHub Vega-Image不支持流式输出", "image_stream_unsupported")
    if payload.get("response_format", "url") != "url":
        invalid("TokenHub Vega-Image仅支持临时URL响应", "image_response_format_invalid")
    prompt = payload.get("prompt")
    if not isinstance(prompt, str) or len(prompt) > 8192 or not prompt.strip():
        invalid("TokenHub Vega-Image要求非空prompt且最多8192字符", "image_prompt_invalid")
    if "n" in payload and (type(payload["n"]) is not int or payload["n"] != 1):
        invalid("TokenHub Vega-Image接口未提供批量张数参数", "image_count_unsupported")
    sources = payload.get("image", [])
    if isinstance(sources, str):
        sources = [sources]
    image_limit = min(10, int(route.capabilities.get("maxInputImages", 10)))
    if not isinstance(sources, list) or len(sources) > image_limit:
        invalid(f"TokenHub Vega-Image当前模型最多支持{image_limit}张参考图", "image_input_count_invalid")
    image_parts = []
    for source in sources:
        item, _ = input_file(source)
        if item["Type"] != "Url":
            invalid("TokenHub参考图只接受HTTP(S) URL，不支持Data URL", "image_input_invalid")
        image_parts.append({"type": "input_image", "image_url": item["Url"]})
    size = payload.get("size", "1K")
    ratio = payload.get("aspect_ratio")
    resolution, ratio = output_size(size, ratio)
    all_presets = {value for tiers in PRESETS.values() for group in tiers for value in group}
    # 1080P is a legacy size alias; TokenHub accepts the matching 1K preset.
    tier = "1K" if resolution == "1080P" else resolution
    pixel_size = size if size in all_presets else PRESETS[ratio][{"1K": 0, "2K": 1, "4K": 2}[tier]][0]
    body: dict[str, Any] = {"model": route.upstream_model, "prompt": prompt, "size": pixel_size}
    if image_parts:
        body["input"] = [{"content": image_parts}]
    return body




def tokenhub_task_result(data: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ApiError("TokenHub未返回生图任务详情", 502, "provider_response_invalid")
    status_map = {"queued": "queued", "in_progress": "running", "completed": "succeeded",
                  "failed": "failed", "cancelled": "canceled", "incomplete": "failed"}
    upstream_status = str(data.get("status") or "").lower()
    if upstream_status not in status_map:
        raise ApiError("TokenHub返回未知生图任务状态", 502, "provider_response_invalid")
    status = status_map[upstream_status]
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    if status != "succeeded":
        error = data.get("error") if isinstance(data.get("error"), dict) else {}
        return {"status": status, "data": [], "progress": 100 if status in {"failed", "canceled"} else 0,
                "usage": usage, "error_code": str(error.get("code") or "provider_task_failed") if status in {"failed", "canceled"} else None,
                "error": str(error.get("message") or "TokenHub生图任务失败")[:500] if status == "failed" else None}
    rows = data.get("data")
    if not isinstance(rows, list) or not rows:
        raise ApiError("TokenHub生图任务成功但没有图片结果", 502, "provider_response_invalid")
    images = []
    for row in rows:
        url = row.get("url") if isinstance(row, dict) else None
        try:
            parsed = urlsplit(url) if isinstance(url, str) else None
            if parsed is None or parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError
        except ValueError as error:
            raise ApiError("TokenHub返回无效图片URL", 502, "provider_response_invalid") from error
        images.append({"url": url})
    return {"status": "succeeded", "data": images, "input_count": None, "progress": 100, "usage": usage}


def measurements(row: dict[str, Any]):
    billing = json.loads(row.get("billing_metadata_json") or "{}")
    metadata = json.loads(row.get("metadata_json") or "{}")
    site = billing.get("vegaSite")
    if billing.get("providerTransport") == "tokenhub":
        site = "domestic"
    if site not in ("domestic", "international"):
        return None, "usage_dimension_unknown"
    count = row.get("generated_images")
    if type(count) is not int or count <= 0:
        return None, "usage_unknown"
    result = [("image", f"{site}:output", Decimal(count))]
    if row["model_alias"] == "vega-image-1.0-pro":
        inputs = metadata.get("vegaInputImageCount")
        # The accepted request proves the free allowance wasn't exceeded;
        # chargeable input counts require the supplier-confirmed Input.FileInfos.
        if inputs is None and type(billing.get("inputImageCount")) is int and 0 <= billing["inputImageCount"] <= 3:
            inputs = 0
        if type(inputs) is not int or inputs < 0:
            return None, "usage_unknown"
        result.append(("image", f"{site}:input:after_three", Decimal(max(0, inputs - 3))))
    return result, None
