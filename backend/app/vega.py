"""TokenHub Vega adapter plus preserved historical pricing dimensions."""
from __future__ import annotations

import json
import math
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any
from urllib.parse import urlsplit

from .errors import ApiError

VEGA_VERSION = "2026-10-22"
VEGA_FX = Decimal("6.689327")
VEGA_FX_SOURCE = "https://open.er-api.com/v6/latest/USD"
VEGA_FX_TIMESTAMP = "2026-10-22T00:02:31Z"
VEGA_SOURCE = "https://doc.weixin.qq.com/smartpage/a1_AT4ACga-AMYCNn9hEbBjPT9OliRaA"
# Historical VOD billing dimensions remain available to reconcile old records.
HISTORICAL_SITES = ("domestic", "international")
VERSIONS = ("1.0-lite", "1.0-pro", "1.0-pro-fast", "1.0-pro-mini", "1.5-pro")
VEGA_MODEL_CATALOG = tuple(
    (f"vega-{version}", f"Vega {version}", "vega", "video", "async_video",
     "wand-vega-video-1.0-lite" if version == "1.0-lite" else version,
     {"text": True, "image": True, "video": True, "audio": True, "generateAudio": version != "1.0-lite",
      "durationMin": 4, "durationMax": 30 if version == "1.5-pro" else 15,
      "smartDuration": version != "1.0-lite", "resolutions": ["768P", "1080P", "2K", "4K"]
      if version == "1.0-lite" else ["720p", "1080p", "2k", "4k"],
      "defaultResolution": "768P" if version == "1.0-lite" else "720p",
      **({"maxContent": 51 if version == "1.5-pro" else 13,
          "maxImages": 30 if version == "1.5-pro" else 9,
          "maxVideos": 10 if version == "1.5-pro" else 3,
          "maxAudios": 10 if version == "1.5-pro" else 3,
          "maxFiles": 50 if version == "1.5-pro" else 12, "audioOnly": False}
         if version != "1.0-lite" else {}),
      "cancelSupported": False, "seed": version != "1.0-lite",
      "returnLastFrame": True, "billingMetric": "video_second", "billingUnit": 1,
      **({"outputFormats": ["mp4"]}
         if version != "1.0-lite" else {})})
    for version in VERSIONS
)

# Per-second catalogue: (without reference video, with reference video).
# The latter applies to BOTH input and output; Pro input has a 2/3 output floor.
# 480P Pro prices appear in the price sheet but are deliberately not advertised:
# its integration contract lists only 720P/1080P/2K/4K as supported output.
_PRICES = {
    "1.0-lite": ((".297", ".375", ".500", ".625", ".750"),
                 (".0457", ".0577", ".0769", ".0962", ".1154")),
    "1.0-pro": (((".416", ".795", "1.730", "4.300", "4.900"),
                  (".261", ".500", "1.080", "2.670", "3.000")),
                 ((".0640", ".1223", ".2662", ".6615", ".7538"),
                  (".0402", ".0769", ".1662", ".4108", ".4615"))),
    "1.5-pro": (((".606", "1.188", "2.587", "6.370", "7.007"),
                  (".364", ".740", "1.580", "3.860", "4.246")),
                 ((".0932", ".1828", ".3979", ".9800", "1.0780"),
                  (".0559", ".1138", ".2431", ".5938", ".6532"))),
    "1.0-pro-fast": (((".335", ".645", "1.400", "1.540", "1.694"),
                       (".207", ".408", ".867", ".953", "1.049")),
                      ((".0515", ".0992", ".2154", ".2369", ".2606"),
                       (".0318", ".0628", ".1333", ".1467", ".1613"))),
    "1.0-pro-mini": (((".209", ".412", ".900", ".990", "1.089"),
                       (".126", ".300", ".583", ".642", ".706")),
                      ((".0321", ".0633", ".1385", ".1523", ".1675"),
                       (".0194", ".0462", ".0897", ".0987", ".1086"))),
}
VEGA_RATES: dict[str, tuple] = {}
for _row in VEGA_MODEL_CATALOG:
    _version = _row[0].removeprefix("vega-")
    _rules = []
    for _index, _site in enumerate(HISTORICAL_SITES):
        _multiplier = Decimal(1) if _site == "domestic" else VEGA_FX
        _raw = _PRICES[_version][_index]
        _plain, _reference = (_raw, _raw) if _version == "1.0-lite" else _raw
        # These are historical VOD price dimensions, independent of the
        # TokenHub model's current advertised resolution values.
        _vod_resolutions = ("480p", "768p", "1080p", "2k", "4k") if _version == "1.0-lite" else ("720p", "1080p", "2k", "4k")
        for _resolution in _vod_resolutions:
            _price_index = ("480p", "768p", "1080p", "2k", "4k").index(_resolution.replace("720p", "768p"))
            for _variant, _amount in (("no_video", _plain[_price_index]), ("video", _reference[_price_index])):
                _rules.append(("video_second", f"{_site}:{_resolution}:{_variant}", 1,
                               (Decimal(_amount) * _multiplier).quantize(Decimal(".000001"), rounding=ROUND_HALF_UP)))
        if _version == "1.0-lite":
            _rules.append(("image", f"{_site}:input:after_five", 1,
                           (Decimal(".15" if _index == 0 else ".03") * _multiplier).quantize(Decimal(".000001"), rounding=ROUND_HALF_UP)))
    VEGA_RATES[_row[0]] = tuple(_rules)


def credentials(secret: str) -> dict[str, str]:
    try:
        value = json.loads(secret)
    except (ValueError, TypeError):
        value = None
    if not isinstance(value, dict) or set(value) != {"apiKey"}:
        raise ApiError("TokenHub凭证须包含API Key", 422, "vega_credentials_invalid")
    api_key = value["apiKey"]
    if not isinstance(api_key, str) or not 8 <= len(api_key) <= 4096 or any(not 33 <= ord(c) <= 126 for c in api_key):
        raise ApiError("TokenHub API Key格式无效", 422, "vega_credentials_invalid")
    return value


def is_tokenhub_secret(secret: str) -> bool:
    try:
        credentials(secret)
    except ApiError:
        return False
    return True


def tokenhub_api_key(secret: str) -> str:
    key = credentials(secret).get("apiKey")
    if not key:
        raise ApiError("Vega渠道尚未配置TokenHub API Key，请轮换渠道凭证", 503, "tokenhub_api_key_missing")
    return key










def _invalid(message: str, code: str = "vega_parameter_invalid"):
    raise ApiError(message, 422, code)






def tokenhub_video_payload(route: Any, payload: dict[str, Any]) -> dict[str, Any]:
    allowed = {"model", "prompt", "duration", "metadata"}
    if set(payload) - allowed:
        _invalid("TokenHub Vega视频请求包含未确认的字段", "video_parameter_unsupported")
    metadata = payload.get("metadata", {})
    if not isinstance(metadata, dict) or set(metadata) - {"content", "resolution", "ratio", "return_last_frame"}:
        _invalid("TokenHub Vega视频仅支持content、resolution、ratio和return_last_frame", "video_parameter_unsupported")
    content = metadata.get("content", [])
    if not isinstance(content, list):
        _invalid("content必须是数组", "video_content_invalid")
    prompt = payload.get("prompt")
    if prompt is not None and not isinstance(prompt, str):
        _invalid("prompt必须是字符串", "video_prompt_invalid")
    normalized = []
    for item in content:
        if not isinstance(item, dict):
            _invalid("content条目必须为对象", "video_content_invalid")
        kind = item.get("type")
        if kind == "text":
            if set(item) != {"type", "text"} or not isinstance(item.get("text"), str):
                _invalid("文本content条目无效", "video_content_invalid")
            normalized.append({"type": "text", "text": item["text"]})
            continue
        field = {"image_url": "image_url", "video_url": "video_url", "audio_url": "audio_url"}.get(kind)
        if field is None or set(item) != {"type", field, "role"}:
            _invalid("TokenHub参考素材格式无效", "video_content_invalid")
        source = item.get(field)
        url = source.get("url") if isinstance(source, dict) and set(source) == {"url"} else None
        role = item.get("role")
        valid_roles = {
            "image_url": {"first_frame", "last_frame", "reference_image"},
            "video_url": {"reference_video"}, "audio_url": {"reference_audio"},
        }
        if not isinstance(url, str) or not isinstance(role, str) or role not in valid_roles[field]:
            _invalid("TokenHub参考素材URL或role无效", "video_content_invalid")
        try:
            parsed = urlsplit(url)
            if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError
        except ValueError:
            _invalid("TokenHub参考素材必须使用HTTP(S) URL，VOD asset://不支持", "video_content_invalid")
        normalized.append({"type": kind, field: {"url": url}, "role": role})
    roles = [item.get("role") for item in normalized]
    if roles.count("first_frame") > 1 or roles.count("last_frame") > 1:
        _invalid("TokenHub首帧和尾帧各最多一张", "video_content_invalid")
    if not any(item["type"] == "text" for item in normalized):
        if not isinstance(prompt, str) or not prompt.strip():
            _invalid("TokenHub Vega视频必须包含文本提示词", "video_prompt_invalid")
        normalized.insert(0, {"type": "text", "text": prompt})
    duration = payload.get("duration", 5)
    if type(duration) is not int or not 4 <= duration <= 15:
        _invalid("TokenHub Vega Video Lite时长须为4至15秒整数", "video_duration_invalid")
    body: dict[str, Any] = {"model": route.upstream_model, "content": normalized, "duration": duration}
    resolution = metadata.get("resolution")
    if resolution is not None:
        if not isinstance(resolution, str) or resolution.upper() not in {"768P", "1080P", "2K", "4K"}:
            _invalid("TokenHub Vega Video Lite分辨率仅支持768P、1080P、2K或4K", "video_resolution_invalid")
        body["resolution"] = resolution.upper()
    ratio = metadata.get("ratio")
    if ratio is not None:
        if ratio not in {"21:9", "16:9", "4:3", "1:1", "3:4", "9:16", "adaptive"}:
            _invalid("TokenHub Vega视频比例无效", "video_ratio_invalid")
        body["ratio"] = ratio
    if "return_last_frame" in metadata:
        if not isinstance(metadata["return_last_frame"], bool):
            _invalid("return_last_frame必须是布尔值", "video_parameter_invalid")
        body["options"] = {"return_last_frame": metadata["return_last_frame"]}
    return body


def number(value: Any) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        result = Decimal(str(value))
        return result if result.is_finite() and result >= 0 else None
    except InvalidOperation:
        return None




def measurements(row: dict[str, Any]):
    billing = json.loads(row.get("billing_metadata_json") or "{}")
    if billing.get("providerTransport") == "tokenhub":
        return None, "usage_unknown"
    metadata = json.loads(row.get("metadata_json") or "{}")
    usage = metadata.get("usage", {}).get("vega", {})
    resolution = str(metadata.get("resolution") or billing.get("resolution") or "").lower()
    site = billing.get("vegaSite")
    if site not in HISTORICAL_SITES or resolution not in {"480p", "720p", "768p", "1080p", "2k", "4k"}:
        return None, "resolution_unknown"
    output, inputs = number(usage.get("OutputSeconds")), number(usage.get("InputSeconds"))
    if output is None or output <= 0:
        return None, "usage_unknown"
    lite = row.get("model_alias") == "vega-1.0-lite"
    has_video = billing.get("containsVideoInput") is True
    if (has_video or lite) and inputs is None:
        return None, "usage_unknown"
    if not has_video and inputs is not None and inputs > 0:
        return None, "usage_invalid"
    # Apply the published floor to REAL supplier input/output usage only. If VOD
    # already reports floored settlement seconds, max() does not charge it twice.
    charged_input = (inputs if lite else max(inputs, output * Decimal(2) / Decimal(3))) if has_video else Decimal(0)
    quantity = output + charged_input
    result = [("video_second", f"{site}:{resolution}:{'video' if has_video else 'no_video'}", quantity)]
    if lite:
        images = number(usage.get("InputImageCount"))
        if images is None or images != images.to_integral_value():
            return None, "usage_unknown"
        result.append(("image", f"{site}:input:after_five", max(Decimal(0), images - 5)))
    return result, None


def tokenhub_video_result(data: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ApiError("TokenHub未返回视频任务详情", 502, "provider_response_invalid")
    status_map = {"queued": "queued", "running": "running", "succeeded": "succeeded", "failed": "failed"}
    raw_status = str(data.get("status") or "").lower()
    if raw_status not in status_map:
        raise ApiError("TokenHub返回未知视频任务状态", 502, "provider_response_invalid")
    status = status_map[raw_status]
    content = data.get("content") if isinstance(data.get("content"), dict) else {}
    url = content.get("video_url")
    if status == "succeeded":
        try:
            parsed = urlsplit(url) if isinstance(url, str) else None
            if parsed is None or parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError
        except ValueError as error:
            raise ApiError("TokenHub视频任务成功但返回了无效URL", 502, "provider_response_invalid") from error
    error_data = data.get("error") if isinstance(data.get("error"), dict) else {}
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    metadata = {"tokenhubTaskId": data.get("id")}
    if usage:
        metadata["usage"] = usage
    if content.get("last_frame_url"):
        metadata["last_frame_url"] = content["last_frame_url"]
    return {"status": status, "url": url if status == "succeeded" else None, "usage": usage,
            "seconds": None, "error": str(error_data.get("message") or "TokenHub视频任务失败")[:500] if status == "failed" else None,
            "error_code": str(error_data.get("code") or "provider_task_failed") if status == "failed" else None,
            "metadata": metadata}
