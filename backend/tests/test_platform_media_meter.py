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


def test_image_measurement_validates_shapes_and_recurses_only_public_content():
    with pytest.raises(MediaMeasurementError, match="请求格式"):
        count_input_images([])
    assert count_input_images({
        "image": "asset://top",
        "image_url": "https://one.test/a.png",
        "image_data": "encoded",
        "messages": [{"content": [
            {"type": "input_image", "image": "asset://nested"},
            {"type": "text", "text": "image"},
        ]}],
        "input": {"parts": [{"type": "image", "image_url": "asset://input"}]},
        "metadata": {"content": {"type": "image_url", "image_url": "asset://meta"}},
    }) == 6
    with pytest.raises(MediaMeasurementError, match="响应格式"):
        count_output_images({"data": None})


@pytest.mark.parametrize("payload", [
    [],
    {"input": [{"type": "audio_url"}]},
    {"content": [{"type": "audio_url", "audio_url": "https://a.test/x", "input_audio": "https://a.test/y"}]},
    {"audio_url": "   "},
])
def test_input_media_rejects_invalid_shapes_and_empty_sources(payload):
    with pytest.raises(MediaMeasurementError):
        input_media_sources(payload, "audio")


def test_input_media_visits_untyped_nested_fields_and_ignores_malformed_type_values():
    payload = {"input": [{"type": [], "audio_url": "https://media.test/one.wav"}],
               "content": {"type": "audio", "audio": {"url": "https://media.test/two.wav"}}}
    assert input_media_sources(payload, "audio") == [
        "https://media.test/one.wav", "https://media.test/two.wav",
    ]


def test_probe_uses_only_valid_stream_or_container_duration(tmp_path, monkeypatch):
    path = tmp_path / "sound.bin"
    path.write_bytes(b"placeholder")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: SimpleNamespace(
        returncode=0, stdout=b'{"format":{"duration":"2.5"},"streams":[{"codec_type":"audio","duration":"-1"}]}'
    ))
    assert measure_local_duration(path, "audio") == Decimal("2.500")

    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: SimpleNamespace(
        returncode=0, stdout=b'{"format":{"duration":"2.5"},"streams":[{"codec_type":"audio","duration":"NaN"},{"codec_type":"video","duration":"3"}]}'
    ))
    with pytest.raises(MediaMeasurementError, match="无法确定"):
        measure_local_duration(path, "audio")


@pytest.mark.parametrize("stdout", [b"not-json", b"[]", b'{"streams":{}}', b'{"streams":[]}'])
def test_probe_rejects_malformed_json_and_missing_media_stream(tmp_path, monkeypatch, stdout):
    path = tmp_path / "sound.bin"
    path.write_bytes(b"placeholder")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=0, stdout=stdout))
    with pytest.raises(MediaMeasurementError):
        measure_local_duration(path, "audio")


def test_probe_read_timeout_invalid_parameters_and_bad_base64(tmp_path, monkeypatch):
    path = tmp_path / "sound.bin"
    path.write_bytes(b"placeholder")
    with pytest.raises(MediaMeasurementError, match="参数"):
        measure_local_duration(path, "other")
    with pytest.raises(MediaMeasurementError, match="读取"):
        measure_local_duration(tmp_path / "missing", "video")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: (_ for _ in ()).throw(subprocess.TimeoutExpired("ffprobe", 1)))
    with pytest.raises(MediaMeasurementError, match="读取或探测"):
        measure_local_duration(path, "video")
    with pytest.raises(MediaMeasurementError, match="编码格式"):
        measure_base64_duration("data:audio/wav,not-base64", "audio")
    with pytest.raises(MediaMeasurementError, match="编码格式"):
        measure_base64_duration("%%", "audio")
    with pytest.raises(MediaMeasurementError, match="大小"):
        measure_base64_duration("", "audio")


def test_wav_requires_nonzero_measurable_frames_and_valid_header(tmp_path):
    empty = tmp_path / "empty.wav"
    output = io.BytesIO()
    with wave.open(output, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(8000)
        writer.writeframes(b"")
    empty.write_bytes(output.getvalue())
    with pytest.raises(MediaMeasurementError, match="音频时长无效"):
        measure_local_duration(empty, "audio")

    submillisecond = tmp_path / "submillisecond.wav"
    output = io.BytesIO()
    with wave.open(output, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(192000)
        writer.writeframes(b"\0\0")
    submillisecond.write_bytes(output.getvalue())
    with pytest.raises(MediaMeasurementError, match="音频时长无效"):
        measure_local_duration(submillisecond, "audio")

    malformed = tmp_path / "malformed.wav"
    malformed.write_bytes(b"RIFF0000WAVEbroken")
    with pytest.raises(MediaMeasurementError, match="无法解析音频"):
        measure_local_duration(malformed, "audio")


def test_remote_measurement_wraps_fetch_errors_and_preserves_measurement_errors(monkeypatch):
    from app import platform_media_meter

    def fetch_failure(*args, **kwargs):
        raise OSError("private fetch detail")

    monkeypatch.setattr(platform_media_meter, "fetch_media", fetch_failure)
    with pytest.raises(MediaMeasurementError, match="无法安全读取") as error:
        measure_remote_duration("https://media.test/a.wav", "audio")
    assert "private fetch detail" not in str(error.value)

    def measure_failure(*args, **kwargs):
        raise MediaMeasurementError("already normalized")

    monkeypatch.setattr(platform_media_meter, "fetch_media", lambda *a, **kw: None)
    monkeypatch.setattr(platform_media_meter, "measure_local_duration", measure_failure)
    with pytest.raises(MediaMeasurementError, match="already normalized"):
        measure_remote_duration("https://media.test/a.wav", "audio")


def test_data_uri_requires_base64_marker_and_separator():
    with pytest.raises(MediaMeasurementError, match="编码格式"):
        measure_base64_duration("data:audio/wav;base64", "audio")


def test_real_generated_video_can_be_probed_through_pipe(tmp_path):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("需要本地 ffmpeg 和 ffprobe")
    video = tmp_path / "sample.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                    "color=c=blue:s=320x320:r=24:d=2", "-c:v", "libx264", "-y", str(video)],
                   check=True, capture_output=True, timeout=30)
    assert measure_local_duration(video, "video") == Decimal("2.000")
