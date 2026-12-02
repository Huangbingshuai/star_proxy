"""TokenHub Vega runtime contract and preserved legacy billing records."""
import json
import sqlite3
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.database import Database, SCHEMA
from app.errors import ApiError
from app.vega import (
    VEGA_FX, VEGA_MODEL_CATALOG, VEGA_RATES, credentials, is_tokenhub_secret,
    measurements, number, tokenhub_api_key, tokenhub_video_payload,
    tokenhub_video_result,
)


@pytest.mark.parametrize("secret", [
    '{"secretId":"legacy-id-12345678","secretKey":"legacy-key-12345678"}',
    '{"apiToken":"legacy-vl-token-123456"}',
    '{"apiKey":"tokenhub-key-123456","secretId":"legacy-id-12345678"}',
    'not-json',
])
def test_channel_credentials_accept_only_a_tokenhub_api_key(secret):
    with pytest.raises(ApiError) as error:
        credentials(secret)
    assert error.value.code == "vega_credentials_invalid"
    assert not is_tokenhub_secret(secret)


def test_tokenhub_credential_is_recognized_and_returned():
    secret = json.dumps({"apiKey": "tokenhub-key-123456"})
    assert is_tokenhub_secret(secret)
    assert credentials(secret) == {"apiKey": "tokenhub-key-123456"}


@pytest.mark.parametrize("key", [None, 1, "short", "contains space", "has\nnewline", "x" * 4097])
def test_tokenhub_api_key_validation_rejects_invalid_values(key):
    with pytest.raises(ApiError) as error:
        credentials(json.dumps({"apiKey": key}))
    assert error.value.code == "vega_credentials_invalid"


def test_tokenhub_api_key_helper_returns_only_the_configured_key():
    secret = json.dumps({"apiKey": "tokenhub-key-123456"})
    assert tokenhub_api_key(secret) == "tokenhub-key-123456"


def _video_route():
    return SimpleNamespace(upstream_model="wand-vega-video-1.0-lite")


def test_tokenhub_video_payload_maps_all_supported_content_and_options():
    body = tokenhub_video_payload(_video_route(), {
        "model": "vega-1.0-lite", "prompt": "  a cinematic lake  ", "duration": 8,
        "metadata": {
            "content": [
                {"type": "image_url", "image_url": {"url": "https://media.example/first.png"}, "role": "first_frame"},
                {"type": "image_url", "image_url": {"url": "http://media.example/ref.png"}, "role": "reference_image"},
                {"type": "video_url", "video_url": {"url": "https://media.example/ref.mp4"}, "role": "reference_video"},
                {"type": "audio_url", "audio_url": {"url": "https://media.example/ref.mp3"}, "role": "reference_audio"},
            ],
            "resolution": "2k", "ratio": "16:9", "return_last_frame": True,
        },
    })
    assert body == {
        "model": "wand-vega-video-1.0-lite",
        "content": [
            {"type": "text", "text": "  a cinematic lake  "},
            {"type": "image_url", "image_url": {"url": "https://media.example/first.png"}, "role": "first_frame"},
            {"type": "image_url", "image_url": {"url": "http://media.example/ref.png"}, "role": "reference_image"},
            {"type": "video_url", "video_url": {"url": "https://media.example/ref.mp4"}, "role": "reference_video"},
            {"type": "audio_url", "audio_url": {"url": "https://media.example/ref.mp3"}, "role": "reference_audio"},
        ],
        "duration": 8, "resolution": "2K", "ratio": "16:9",
        "options": {"return_last_frame": True},
    }


def test_tokenhub_video_payload_uses_content_text_and_defaults():
    assert tokenhub_video_payload(_video_route(), {
        "metadata": {"content": [{"type": "text", "text": "prompt"}], "return_last_frame": False},
    }) == {
        "model": "wand-vega-video-1.0-lite", "content": [{"type": "text", "text": "prompt"}],
        "duration": 5, "options": {"return_last_frame": False},
    }


@pytest.mark.parametrize(("payload", "code"), [
    ({"unknown": True}, "video_parameter_unsupported"),
    ({"metadata": []}, "video_parameter_unsupported"),
    ({"metadata": {"unknown": True}}, "video_parameter_unsupported"),
    ({"metadata": {"content": "not-an-array"}}, "video_content_invalid"),
    ({"prompt": 1}, "video_prompt_invalid"),
    ({"metadata": {"content": [1]}}, "video_content_invalid"),
    ({"metadata": {"content": [{"type": "text"}]}}, "video_content_invalid"),
    ({"metadata": {"content": [{"type": "unknown", "url": "https://media.example/a"}]}}, "video_content_invalid"),
    ({"metadata": {"content": [{"type": "image_url", "image_url": {"url": "https://media.example/a"}, "role": "bad"}]}}, "video_content_invalid"),
    ({"metadata": {"content": [{"type": "image_url", "image_url": {"url": "asset://abc"}, "role": "first_frame"}]}}, "video_content_invalid"),
    ({"metadata": {"content": [{"type": "image_url", "image_url": {"url": "https://user:pass@media.example/a"}, "role": "first_frame"}]}}, "video_content_invalid"),
    ({"metadata": {"content": [{"type": "image_url", "image_url": {"url": "ftp://media.example/a"}, "role": "first_frame"}]}}, "video_content_invalid"),
    ({"metadata": {"content": [{"type": "image_url", "image_url": {"url": "https://media.example/a"}, "role": "first_frame"}, {"type": "image_url", "image_url": {"url": "https://media.example/b"}, "role": "first_frame"}]}}, "video_content_invalid"),
    ({"metadata": {"content": [{"type": "image_url", "image_url": {"url": "https://media.example/a"}, "role": "last_frame"}, {"type": "image_url", "image_url": {"url": "https://media.example/b"}, "role": "last_frame"}]}}, "video_content_invalid"),
    ({"prompt": "  "}, "video_prompt_invalid"),
    ({"prompt": "lake", "duration": True}, "video_duration_invalid"),
    ({"prompt": "lake", "duration": 16}, "video_duration_invalid"),
    ({"prompt": "lake", "metadata": {"resolution": "480p"}}, "video_resolution_invalid"),
    ({"prompt": "lake", "metadata": {"ratio": "2:1"}}, "video_ratio_invalid"),
    ({"prompt": "lake", "metadata": {"return_last_frame": 1}}, "video_parameter_invalid"),
])
def test_tokenhub_video_payload_rejects_unconfirmed_or_invalid_contract(payload, code):
    with pytest.raises(ApiError) as error:
        tokenhub_video_payload(_video_route(), payload)
    assert error.value.code == code


@pytest.mark.parametrize("value,expected", [
    (0, Decimal(0)), (3, Decimal(3)), (1.25, Decimal("1.25")), ("2.5", Decimal("2.5")),
    (True, None), (None, None), (-1, None), ("NaN", None), ("Infinity", None), ([], None),
])
def test_usage_number_accepts_only_finite_nonnegative_numbers(value, expected):
    assert number(value) == expected


@pytest.mark.parametrize("data", [None, {}, {"status": "unknown"}, {"status": "succeeded"}])
def test_tokenhub_video_result_rejects_missing_or_invalid_status_and_success_url(data):
    with pytest.raises(ApiError) as error:
        tokenhub_video_result(data)
    assert error.value.code == "provider_response_invalid"


def test_tokenhub_video_result_maps_states_usage_errors_and_last_frame():
    queued = tokenhub_video_result({"status": "queued", "id": "task-1"})
    assert queued["status"] == "queued" and queued["url"] is None and queued["seconds"] is None
    succeeded = tokenhub_video_result({
        "status": "succeeded", "id": "task-1", "usage": {"total_tokens": 7},
        "content": {"video_url": "https://media.example/result.mp4", "last_frame_url": "https://media.example/last.png"},
    })
    assert succeeded["status"] == "succeeded"
    assert succeeded["metadata"] == {
        "tokenhubTaskId": "task-1", "usage": {"total_tokens": 7},
        "last_frame_url": "https://media.example/last.png",
    }
    failed = tokenhub_video_result({"status": "failed", "error": {"message": "x" * 600, "code": "bad"}})
    assert failed["status"] == "failed" and len(failed["error"]) == 500 and failed["error_code"] == "bad"


@pytest.mark.parametrize("version,has_video,usage,expected", [
    ("1.0-lite", True, {"OutputSeconds": 4, "InputSeconds": 2, "InputImageCount": 7}, Decimal(6)),
    ("1.0-pro", True, {"OutputSeconds": 6, "InputSeconds": 2}, Decimal(10)),
    ("1.5-pro", True, {"OutputSeconds": 6, "InputSeconds": 4}, Decimal(10)),
    ("1.0-pro-fast", False, {"OutputSeconds": 4}, Decimal(4)),
])
def test_historical_vod_usage_dimensions_remain_reconcilable(version, has_video, usage, expected):
    row = {"model_alias": "vega-" + version,
           "billing_metadata_json": json.dumps({"resolution": "1080p", "vegaSite": "domestic", "containsVideoInput": has_video}),
           "metadata_json": json.dumps({"usage": {"vega": usage}})}
    items, reason = measurements(row)
    assert reason is None and items[0][2] == expected
    if version == "1.0-lite":
        assert items[1] == ("image", "domestic:input:after_five", Decimal(2))
    for bad in ({}, {"OutputSeconds": 0}, {"OutputSeconds": -1}, {"OutputSeconds": "NaN"}):
        assert measurements({**row, "metadata_json": json.dumps({"usage": {"vega": bad}})})[0] is None


def test_legacy_model_catalogue_and_price_dimensions_survive_idempotent_database_init(tmp_path):
    path = tmp_path / "legacy.db"
    with sqlite3.connect(path) as connection:
        connection.executescript(SCHEMA.replace(",'vega'", ""))
        connection.execute("INSERT INTO projects(name,display_name) VALUES ('old','Old')")
        connection.execute("INSERT INTO provider_channels(id,project_name,name,provider) VALUES ('old','old','Old','modeltop')")
    database = Database(path)
    database.initialize()
    database.initialize()
    with database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM model_catalog WHERE provider='vega'").fetchone()[0] == 11
        assert connection.execute("SELECT COUNT(*) FROM provider_channels").fetchone()[0] == 1
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    assert len(VEGA_MODEL_CATALOG) == 5
    assert len(VEGA_RATES) == 5
    pro = {(metric, dimension): price for metric, dimension, _, price in VEGA_RATES["vega-1.0-pro"]}
    assert pro[("video_second", "domestic:720p:no_video")] == Decimal(".795")
    assert pro[("video_second", "international:720p:video")] == (Decimal(".0769") * VEGA_FX).quantize(Decimal(".000001"))
