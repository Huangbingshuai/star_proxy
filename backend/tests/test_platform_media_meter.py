import io
import base64
import json
import shutil
import subprocess
import wave
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.platform_media_meter import (MediaMeasurementError, count_input_images, count_output_images,
                                      input_media_sources, measure_base64_duration, measure_local_duration,
                                      measure_remote_duration)


def _wav_bytes():
    output = io.BytesIO()
    with wave.open(output, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(8000)
        writer.writeframes(bytes(16000))
    return output.getvalue()


def test_wav_duration_is_measured_and_truncation_is_rejected(tmp_path):
    path = tmp_path / "audio.wav"
    data = _wav_bytes()
    path.write_bytes(data)
    assert measure_local_duration(path, "audio") == Decimal("1.000")
    path.write_bytes(data[:-20])
    with pytest.raises(MediaMeasurementError):
        measure_local_duration(path, "audio")


def test_remote_duration_uses_bounded_fetch_then_local_probe(monkeypatch):
    from app import platform_media_meter

    def fake_fetch(url, destination, **kwargs):
        assert url == "https://cdn.example.test/audio.wav"
        assert kwargs["allowed_hosts"] == frozenset({"cdn.example.test"})
        destination.write(_wav_bytes())

    monkeypatch.setattr(platform_media_meter, "fetch_media", fake_fetch)
    assert measure_remote_duration("https://cdn.example.test/audio.wav", "audio",
                                   allowed_hosts=frozenset({"cdn.example.test"})) == Decimal("1.000")


def test_base64_duration_decodes_bounded_audio_locally():
    encoded = base64.b64encode(_wav_bytes()).decode()
    assert measure_base64_duration(encoded, "audio") == Decimal("1.000")
    with pytest.raises(MediaMeasurementError, match="大小|限制"):
        measure_base64_duration(encoded, "audio", max_bytes=8)


def test_video_duration_uses_video_stream_and_only_pipe_protocol(tmp_path, monkeypatch):
    path = tmp_path / "video.mp4"
    path.write_bytes(b"placeholder")

    def fake_probe(args, **kwargs):
        assert args[args.index("-protocol_whitelist") + 1] == "pipe"
        assert args[-1] == "pipe:0"
        assert kwargs["stdin"].read() == b"placeholder"
        return SimpleNamespace(returncode=0, stdout=json.dumps({"format": {"duration": "15"}, "streams": [
            {"codec_type": "video", "duration": "5.1254"},
            {"codec_type": "audio", "duration": "15"},
        ]}).encode())

    monkeypatch.setattr(subprocess, "run", fake_probe)
    assert measure_local_duration(path, "video") == Decimal("5.125")


def test_video_does_not_use_longer_audio_container_duration(tmp_path, monkeypatch):
    path = tmp_path / "video.mp4"
    path.write_bytes(b"placeholder")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: SimpleNamespace(
        returncode=0, stdout=b'{"format":{"duration":"15"},"streams":[{"codec_type":"video"},{"codec_type":"audio"}]}'
    ))
    with pytest.raises(MediaMeasurementError, match="无法确定"):
        measure_local_duration(path, "video")


def test_probe_failure_and_size_limit_never_return_zero(tmp_path, monkeypatch):
    path = tmp_path / "media"
    path.write_bytes(b"not media")
    with pytest.raises(MediaMeasurementError, match="大小"):
        measure_local_duration(path, "video", max_bytes=1)
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=1, stdout=b""))
    with pytest.raises(MediaMeasurementError, match="解析"):
        measure_local_duration(path, "video")


def test_image_measurement_uses_actual_successes_and_validated_inputs():
    request = {"image": ["https://one.test/image", "https://two.test/image"], "content": [
        {"type": "image_url", "image_url": {"url": "asset://image"}},
        {"type": "text", "text": "image_url is just text"},
    ], "tools": [{"parameters": {"type": ["string", "null"]}}]}
    assert count_input_images(request) == 3
    assert count_output_images({"data": [{"url": "https://one.test/result"}, {"error": "failed"},
                                         {"b64_json": "encoded"}]}) == 2
    assert count_output_images({"data": [{"url": "https://one.test/result", "error": "failed"},
                                         {"b64_json": "encoded"}]}) == 1
    with pytest.raises(MediaMeasurementError, match="成功结果"):
        count_output_images({"data": [{"error": "failed"}]})


def test_input_media_sources_counts_each_typed_media_item_even_when_urls_repeat():
    payload = {"metadata": {"content": [
        {"type": "text", "text": "https://input.test/ignore.wav"},
        {"type": "audio_url", "audio_url": {"url": "https://input.test/audio.wav"}},
        {"type": "video_url", "video_url": {"url": "https://input.test/video.mp4"}},
        {"type": "audio_url", "audio_url": {"url": "https://input.test/audio.wav"}},
    ]}}
    assert input_media_sources(payload, "audio") == [
        "https://input.test/audio.wav", "https://input.test/audio.wav",
    ]
    assert input_media_sources(payload, "video") == ["https://input.test/video.mp4"]


def test_real_generated_video_can_be_probed_through_pipe(tmp_path):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("需要本地 ffmpeg 和 ffprobe")
    video = tmp_path / "sample.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                    "color=c=blue:s=320x320:r=24:d=2", "-c:v", "libx264", "-y", str(video)],
                   check=True, capture_output=True, timeout=30)
    assert measure_local_duration(video, "video") == Decimal("2.000")
