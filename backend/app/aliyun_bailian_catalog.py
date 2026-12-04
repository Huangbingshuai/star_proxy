"""Reviewed same-name Aliyun Model Studio mappings for the MaxModel catalog."""

from __future__ import annotations

from typing import Any


# This is the intersection of MaxModel's current Alibaba group and Model
# Studio's current callable IDs. Qwen-Turbo and the three Qwen image IDs from
# the MaxModel snapshot were already retired by Aliyun as of 2026-12-04.
_TEXT_REGIONS = ("cn-beijing", "ap-southeast-1")
_MULTIREGION_TEXT = ("cn-beijing", "ap-southeast-1", "eu-central-1", "us-east-1", "ap-northeast-1")

ALIYUN_BAILIAN_MODELS: dict[str, dict[str, Any]] = {
    "qwen3.7-max": {
        "capabilities": {"chat": True, "responses": True, "stream": True},
        "regions": _MULTIREGION_TEXT,
    },
    "qwen3.7-plus": {
        "capabilities": {"chat": True, "responses": True, "stream": True, "imageInput": True, "maxInputImages": 1},
        "regions": _TEXT_REGIONS,
    },
    "qwen3.8-flash": {
        "capabilities": {"chat": True, "responses": True, "stream": True, "imageInput": True, "maxInputImages": 1},
        "regions": _MULTIREGION_TEXT,
    },
    "qwen3.8-max": {
        "capabilities": {"chat": True, "responses": True, "stream": True, "imageInput": True, "maxInputImages": 1},
        "regions": _MULTIREGION_TEXT,
    },
    "qwen3-coder-flash": {
        "capabilities": {"chat": True, "stream": True},
        "regions": ("cn-beijing", "ap-southeast-1", "eu-central-1"),
    },
    "qwen3-vl-plus": {
        "capabilities": {"chat": True, "stream": True, "imageInput": True, "maxInputImages": 1},
        "regions": ("cn-beijing", "ap-southeast-1", "eu-central-1"),
    },
    "qwen-flash": {
        "capabilities": {"chat": True, "stream": True},
        "regions": ("cn-beijing", "ap-southeast-1", "eu-central-1"),
    },
    "qwen-max": {
        "capabilities": {"chat": True, "stream": True},
        "regions": ("cn-beijing",),
    },
    "qwen-plus": {
        "capabilities": {"chat": True, "stream": True},
        "regions": ("cn-beijing", "ap-southeast-1", "eu-central-1", "us-east-1"),
    },
    "text-embedding-v3": {
        "capabilities": {"embeddings": True},
        "regions": _TEXT_REGIONS,
    },
    "text-embedding-v4": {
        "capabilities": {"embeddings": True},
        "regions": _TEXT_REGIONS,
    },
}

ALIYUN_BAILIAN_MODEL_IDS = tuple(ALIYUN_BAILIAN_MODELS)


def aliyun_bailian_model(alias: str) -> dict[str, Any] | None:
    model = ALIYUN_BAILIAN_MODELS.get(alias)
    if model is None:
        return None
    return {
        "upstreamModel": alias,
        "capabilities": dict(model["capabilities"]),
        "regions": tuple(model["regions"]),
    }


def aliyun_bailian_model_supports_region(alias: str, region: str) -> bool:
    model = ALIYUN_BAILIAN_MODELS.get(alias)
    return bool(model and region in model["regions"])
