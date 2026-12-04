"""Versioned, reviewed MaxModel catalog metadata."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


MAXMODEL_SNAPSHOT_PATH = Path(__file__).with_name("model_catalog") / "maxmodel-2026-12-04.json"
MAXMODEL_SNAPSHOT: dict[str, Any] = json.loads(MAXMODEL_SNAPSHOT_PATH.read_text(encoding="utf-8"))
MAXMODEL_MODELS: dict[str, dict[str, Any]] = {
    model["id"]: model for model in MAXMODEL_SNAPSHOT["models"]
}
MAXMODEL_ALIBABA_MODEL_IDS = tuple(
    model["id"] for model in MAXMODEL_SNAPSHOT["models"] if model["group"] == "阿里巴巴"
)

MANUFACTURER_KEYS = {
    "Anthropic": "anthropic",
    "DeepSeek": "deepseek",
    "Google": "google",
    "OpenAI": "openai",
    "xAI": "xai",
    "字节跳动": "bytedance",
    "智谱": "zhipu",
    "百度": "baidu",
    "阿里巴巴": "alibaba",
}

_ENDPOINTS: dict[str, tuple[str, str]] = {
    "chat": ("text", "openai_text"),
    "responses": ("text", "openai_text"),
    "image": ("image", "openai_image"),
    "video": ("video", "async_video"),
    "embedding": ("embedding", "openai_embedding"),
    "tts": ("audio", "speech_tts"),
    "transcription": ("audio", "speech_asr"),
}


def _catalog_capabilities(model: dict[str, Any]) -> dict[str, Any]:
    endpoint = model["endpoint"]
    directory_capabilities = set(model["capabilities"])
    params = model.get("params") or {}
    capabilities: dict[str, Any] = {
        "maxmodelEndpoint": endpoint,
        "maxmodelDirectoryCapabilities": list(model["capabilities"]),
    }
    if endpoint in {"chat", "responses"}:
        capabilities.update({
            "chat": endpoint == "chat",
            "responses": endpoint == "responses",
            "stream": True,
        })
        if "vision" in directory_capabilities:
            # The upstream directory confirms visual input but does not
            # document a per-model image count. Allow one URL image only.
            capabilities.update({"vision": True, "imageInput": True, "maxInputImages": 1})
        if "reasoning" in directory_capabilities:
            capabilities["reasoning"] = True
        if "image-generation" in directory_capabilities:
            capabilities["imageGeneration"] = True
    elif endpoint == "image":
        capabilities["generations"] = True
        if "image" in params:
            capabilities["imageInput"] = True
    elif endpoint == "video":
        capabilities.update({"videoGeneration": True, "asyncTasks": True, "cancelSupported": False})
    elif endpoint == "embedding":
        capabilities["embeddings"] = True
    elif endpoint == "tts":
        capabilities["speech"] = True
    elif endpoint == "transcription":
        capabilities["transcriptions"] = True
    return capabilities


MAXMODEL_MODEL_CATALOG = tuple(
    (
        model["id"],
        model["name"],
        "maxmodel",
        *_ENDPOINTS[model["endpoint"]],
        model["id"],
        _catalog_capabilities(model),
    )
    for model in MAXMODEL_SNAPSHOT["models"]
)

MAXMODEL_MANUFACTURERS = {
    model["id"]: MANUFACTURER_KEYS[model["group"]]
    for model in MAXMODEL_SNAPSHOT["models"]
}


def maxmodel_model_capabilities(alias: str) -> dict[str, Any] | None:
    model = MAXMODEL_MODELS.get(alias)
    return _catalog_capabilities(model) if model else None
