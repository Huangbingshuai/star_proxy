import json

import httpx
import pytest

from app.platform_text_meter import (ChatStreamMeter, ResponsesStreamMeter, count_output_fields, measure_text,
                                     normalized_input, normalized_output)


def test_chat_measurement_ignores_channel_usage_and_provider_metadata():
    request = {
        "model": "public-model",
        "messages": [{"role": "user", "content": "你好"}],
        "tools": [{"type": "function", "function": {"name": "weather", "parameters": {"type": "object"}}}],
    }
    message = {"role": "assistant", "content": "你好", "tool_calls": [
        {"type": "function", "function": {"name": "weather", "arguments": '{"city":"上海"}'}}
    ]}
    first = {"id": "provider-one", "model": "upstream-a", "choices": [{"message": message}],
             "usage": {"prompt_tokens": 1, "completion_tokens": 2}}
    different_ids = {**message, "tool_calls": [{**message["tool_calls"][0], "id": "another-upstream-id"}]}
    second = {"id": "provider-two", "model": "upstream-b", "choices": [{"message": different_ids}],
              "usage": {"prompt_tokens": 10000, "completion_tokens": 20000}}
    measured = measure_text("chat", request, first)
    assert measured == measure_text("chat", request, second)
    assert measured["total_tokens"] == measured["input_tokens"] + measured["output_tokens"]
    assert measured["input_tokens"] > 0 and measured["output_tokens"] > 0
    assert "another-upstream-id" not in normalized_output("chat", second)
    assert "weather" in normalized_output("chat", second)


def test_media_payload_and_url_are_excluded_but_tools_are_counted():
    request = {"messages": [{"role": "user", "content": [
        {"type": "text", "text": "描述图片"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
    ]}], "tools": [{"type": "function", "function": {"name": "lookup", "parameters": {
        "type": "object", "properties": {"url": {"type": "string"}},
    }}}]}
    normalized = normalized_input("chat", request)
    assert "AAAA" not in normalized
    assert '"url":{"type":"string"}' in normalized
    changed = {**request, "messages": [{"role": "user", "content": [
        {"type": "text", "text": "描述图片"},
        {"type": "image_url", "image_url": {"url": "https://different.example/image"}},
    ]}]}
    assert normalized == normalized_input("chat", changed)


def test_responses_tool_output_is_metered_without_supplier_ids():
    response = {"output": [{"type": "function_call", "id": "upstream-id", "name": "search",
                            "arguments": '{"q":"中文"}'}], "usage": {"input_tokens": 3}}
    normalized = normalized_output("responses", response)
    assert "upstream-id" not in normalized
    assert "search" in normalized and "中文" in normalized
    changed = {"output": [{**response["output"][0], "arguments": '{"q":"不同的内容"}'}]}
    assert normalized != normalized_output("responses", changed)
    structured = {"output": [{"type": "function_call", "name": "search", "arguments": {"city": "上海"}}]}
    assert '"city":"上海"' in normalized_output("responses", structured)


def test_embeddings_have_only_input_tokens():
    measured = measure_text("embeddings", {"input": "hello"}, {"usage": {"total_tokens": 999}})
    assert measured["input_tokens"] > 0
    assert measured["output_tokens"] == 0
    assert measured["total_tokens"] == measured["input_tokens"]


def test_unknown_operation_and_invalid_shapes_are_rejected():
    with pytest.raises(ValueError):
        normalized_input("unknown", {})
    with pytest.raises(ValueError):
        normalized_output("chat", {"choices": {}})
    with pytest.raises(ValueError):
        normalized_output("responses", {"output": [None]})


def test_two_mock_channels_have_same_platform_measurement():
    request = {"model": "public-model", "messages": [{"role": "user", "content": "天气如何？"}],
               "tools": [{"type": "function", "function": {"name": "weather", "parameters": {"type": "object"}}}]}

    def upstream(req):
        channel = req.url.host
        return httpx.Response(200, json={
            "id": channel, "model": f"{channel}-model",
            "choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [{
                "id": f"{channel}-tool", "type": "function", "function": {"name": "weather", "arguments": "{}"},
            }]}}],
            "usage": {"prompt_tokens": 1 if channel == "one.test" else 9000},
        })

    with httpx.Client(transport=httpx.MockTransport(upstream)) as client:
        first = client.post("https://one.test/chat", json=request).json()
        second = client.post("https://two.test/chat", json=request).json()
    a = measure_text("chat", request, first)
    b = measure_text("chat", request, second)
    assert a == b
    assert a["total_tokens"] == a["input_tokens"] + a["output_tokens"]


@pytest.mark.parametrize("chunk_size", [1, 37, 1024, 5000])
def test_streamed_chat_fields_match_synchronous_meter(chunk_size):
    text = "天气😀cloud" * 300
    arguments = '{"city":"上海","extra":"' + "a" * 1200 + '"}'
    complete = {"choices": [{"message": {"role": "assistant", "content": text, "tool_calls": [{
        "id": "provider-id", "type": "function", "function": {"name": "weather", "arguments": arguments},
    }]}}]}
    meter = ChatStreamMeter()
    meter.feed({"choices": [{"index": 0, "delta": {"role": "assistant"}}]})
    meter.feed({"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "id": "provider-id",
        "type": "function", "function": {"name": "weather"}}]}}]})
    for position in range(0, max(len(text), len(arguments)), chunk_size):
        delta = {"content": text[position:position + chunk_size]} if position < len(text) else {}
        if position < len(arguments):
            delta["tool_calls"] = [{"index": 0, "function": {"arguments": arguments[position:position + chunk_size]}}]
        meter.feed({"choices": [{"index": 0, "delta": delta}]})
        assert all(len(counter._tail) < 1024 for counter in meter._fields.values())
    assert meter.finish() == count_output_fields(json.loads(normalized_output("chat", complete)))


def test_streamed_empty_message_matches_sync_and_rejects_invalid_indices():
    meter = ChatStreamMeter()
    meter.feed({"choices": [{"delta": {}}]})
    assert meter.finish() == count_output_fields(json.loads(normalized_output("chat", {"choices": [{"message": {}}]})))
    with pytest.raises(ValueError):
        ChatStreamMeter().feed({"choices": [{"index": True, "delta": {}}]})


def test_interleaved_stream_choices_match_sync():
    complete = {"choices": [
        {"message": {"role": "assistant", "content": "第一个"}},
        {"message": {"role": "assistant", "content": "第二个"}},
    ]}
    meter = ChatStreamMeter()
    meter.feed({"choices": [{"index": 1, "delta": {"role": "assistant", "content": "第二"}},
                             {"index": 0, "delta": {"role": "assistant", "content": "第一"}}]})
    meter.feed({"choices": [{"index": 0, "delta": {"content": "个"}},
                             {"index": 1, "delta": {"content": "个"}}]})
    assert meter.finish() == count_output_fields(json.loads(normalized_output("chat", complete)))


def test_responses_streamed_message_and_tool_match_sync():
    meter = ResponsesStreamMeter()
    events = [
        {"type": "response.output_item.added", "output_index": 0,
         "item": {"type": "message", "role": "assistant", "content": []}},
        {"type": "response.content_part.added", "output_index": 0, "content_index": 0,
         "part": {"type": "output_text", "text": ""}},
        {"type": "response.output_text.delta", "output_index": 0, "content_index": 0, "delta": "hel"},
        {"type": "response.output_item.added", "output_index": 1,
         "item": {"type": "function_call", "name": "weather", "arguments": "", "call_id": "provider-id"}},
        {"type": "response.function_call_arguments.delta", "output_index": 1, "delta": '{"city":'},
        {"type": "response.output_text.delta", "output_index": 0, "content_index": 0, "delta": "lo world"},
        {"type": "response.function_call_arguments.delta", "output_index": 1, "delta": '"上海"}'},
    ]
    for event in events:
        meter.feed(event)
    result = {"output": [
        {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "hello world"}]},
        {"type": "function_call", "name": "weather", "arguments": '{"city":"上海"}'},
    ]}
    for index, item in enumerate(result["output"]):
        meter.feed({"type": "response.output_item.done", "output_index": index, "item": item})
    assert meter.has_items
    assert meter.finish() == count_output_fields(json.loads(normalized_output("responses", result)))


def test_responses_stream_does_not_estimate_unknown_delta():
    meter = ResponsesStreamMeter()
    with pytest.raises(ValueError):
        meter.feed({"type": "response.unknown.delta", "delta": "unknown"})
    with pytest.raises(ValueError):
        meter.feed({"type": "response.output_text.delta", "output_index": 1, "content_index": 0, "delta": "x"})


def test_normalizers_reject_bad_inputs_and_keep_media_fields_without_payloads():
    with pytest.raises(TypeError):
        normalized_input("chat", [])
    with pytest.raises(ValueError):
        normalized_input("unsupported", {})
    with pytest.raises(TypeError):
        normalized_output("chat", [])
    with pytest.raises(ValueError, match="choices"):
        normalized_output("chat", {"choices": None})
    with pytest.raises(ValueError, match="choice"):
        normalized_output("chat", {"choices": [None]})
    with pytest.raises(ValueError, match="output"):
        normalized_output("responses", {"output": {}})
    with pytest.raises(ValueError, match="条目"):
        normalized_output("responses", {"output": [None]})
    with pytest.raises(ValueError):
        normalized_output("other", {})
    assert normalized_output("embeddings", {"usage": "private"}) == ""
    normalized = normalized_output("responses", {"output": [{"type": "function_call", "id": "secret",
        "arguments": {"image": {"type": "image", "data": "secret-bytes"}, "text": "public"}}]})
    assert "secret" not in normalized and "secret-bytes" not in normalized and '"type":"image"' in normalized


def test_output_field_counter_handles_nested_scalars_and_nulls():
    assert count_output_fields(None) == 0
    assert count_output_fields({"ignored": None, "items": ["hello", 2, True]}) > 0


def test_chat_stream_meter_validates_delta_shapes_constant_fields_and_legacy_calls():
    with pytest.raises(ValueError, match="choices"):
        ChatStreamMeter().feed({"choices": {}})
    with pytest.raises(ValueError, match="choice 索引"):
        ChatStreamMeter().feed({"choices": [None]})
    with pytest.raises(ValueError, match="非增量"):
        ChatStreamMeter().feed({"choices": [{"index": 0, "message": {}}]})
    with pytest.raises(ValueError, match="文本字段"):
        ChatStreamMeter().feed({"choices": [{"index": 0, "delta": {"content": 1}}]})
    meter = ChatStreamMeter()
    meter.feed({"choices": [{"index": 0, "delta": {"role": "assistant"}}]})
    meter.feed({"choices": [{"index": 0, "delta": {"role": "assistant", "function_call": {"name": "tool"}}}]})
    assert meter.finish() > 0
    with pytest.raises(ValueError, match="固定字段"):
        meter.feed({"choices": [{"index": 0, "delta": {"role": "user"}}]})
    with pytest.raises(ValueError, match="工具调用格式"):
        ChatStreamMeter().feed({"choices": [{"index": 0, "delta": {"tool_calls": {}}}]})
    with pytest.raises(ValueError, match="工具调用索引"):
        ChatStreamMeter().feed({"choices": [{"index": 0, "delta": {"tool_calls": [{"index": True}]}}]})
    with pytest.raises(ValueError, match="函数格式"):
        ChatStreamMeter().feed({"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "function": "bad"}]}}]})
    with pytest.raises(ValueError, match="函数调用格式"):
        ChatStreamMeter().feed({"choices": [{"index": 0, "delta": {"function_call": []}}]})


def test_responses_stream_meter_rejects_invalid_duplicate_and_mismatched_events():
    meter = ResponsesStreamMeter()
    assert not meter.has_items
    with pytest.raises(ValueError, match="输出索引无效"):
        meter.feed({"type": "response.output_item.added", "output_index": True, "item": {"type": "message"}})
    with pytest.raises(ValueError, match="内容条目无效"):
        meter.feed({"type": "response.content_part.added", "output_index": 0, "content_index": 0, "part": {}})
    with pytest.raises(ValueError, match="初始内容无效"):
        meter.feed({"type": "response.output_item.added", "output_index": 0, "item": {"type": "message", "content": ["bad"]}})
    meter.feed({"type": "response.output_item.added", "output_index": 0, "item": {"type": "message", "content": []}})
    with pytest.raises(ValueError, match="输出条目无效"):
        meter.feed({"type": "response.output_item.added", "output_index": 0, "item": {"type": "message", "content": []}})
    with pytest.raises(ValueError, match="内容条目无效"):
        meter.feed({"type": "response.content_part.added", "output_index": 0, "content_index": 0, "part": None})
    meter.feed({"type": "response.content_part.added", "output_index": 0, "content_index": 0,
                "part": {"type": "output_text", "text": "hello"}})
    with pytest.raises(ValueError, match="固定字段"):
        meter.feed({"type": "response.content_part.added", "output_index": 0, "content_index": 0,
                    "part": {"type": "refusal"}})
    with pytest.raises(ValueError, match="不一致"):
        meter.feed({"type": "response.output_item.done", "output_index": 0,
                    "item": {"type": "message", "role": "assistant", "content": []}})


def test_responses_stream_meter_marks_done_and_rejects_late_events_and_duplicates():
    meter = ResponsesStreamMeter()
    item = {"type": "message", "role": "assistant", "content": []}
    meter.feed({"type": "response.output_item.added", "output_index": 0, "item": item})
    meter.feed({"type": "response.output_item.done", "output_index": 0, "item": item})
    assert meter.has_items
    with pytest.raises(ValueError, match="已完成"):
        meter.feed({"type": "response.output_text.delta", "output_index": 0, "content_index": 0, "delta": "late"})
    with pytest.raises(ValueError, match="完成条目无效"):
        meter.feed({"type": "response.output_item.done", "output_index": 0, "item": item})
