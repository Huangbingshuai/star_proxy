import pytest

from app.platform_responses import (
    _response_content,
    _response_item,
    _usage,
    serialize_chat_chunk,
    serialize_chat_completion,
    serialize_image_generation,
    serialize_response,
    serialize_response_event,
)


def test_usage_keeps_only_nonnegative_public_metrics_and_details():
    assert _usage(None) is None
    normalized = _usage({
        "prompt_tokens": 3,
        "completion_tokens": True,
        "input_tokens": -1,
        "output_tokens": 0,
        "total_tokens": 5.5,
        "output_images": 2,
        "unknown_supplier_metric": 999,
        "input_tokens_details": {"text_tokens": 3, "image_tokens": 2, "secret": 50, "cached_tokens": -1},
        "output_tokens_details": {"reasoning_tokens": 1, "image_tokens": False},
        "prompt_tokens_details": [],
    })
    assert normalized == {
        "prompt_tokens": 3,
        "output_tokens": 0,
        "output_images": 2,
        "input_tokens_details": {"text_tokens": 3, "image_tokens": 2},
        "output_tokens_details": {"reasoning_tokens": 1},
    }
    assert _usage({"prompt_tokens": True, "extra": "secret"}) is None


def test_chat_completion_sanitizes_choice_message_and_tool_fields():
    result = serialize_chat_completion({
        "id": "supplier-id",
        "model": "supplier-model",
        "created": True,
        "choices": [
            "invalid-choice",
            {
                "index": True,
                "message": {
                    "role": "assistant",
                    "refusal": "blocked",
                    "content": [
                        {"type": "text", "text": "hello", "vendor": "hidden"},
                        {"type": "image_url", "image_url": {"url": "https://img.test/a", "detail": "high", "secret": "hidden"}},
                        {"type": "other", "input_audio": {"data": "abc", "format": "wav"}},
                        None,
                    ],
                    "tool_calls": [
                        "invalid-call",
                        {"id": "supplier-call-id", "function": {"name": "lookup", "arguments": "{}", "extra": 1}},
                    ],
                    "function_call": {"name": "old_tool", "arguments": "{}", "extra": 1},
                    "supplier_field": "hidden",
                },
                "text": "fallback text",
                "finish_reason": "stop",
                "supplier_choice": "hidden",
            },
        ],
    }, alias="public-model", response_id="platform-id", usage={"prompt_tokens": 2, "secret": 1}, usage_pending=True)

    assert result["id"] == "platform-id" and result["model"] == "public-model"
    assert result["object"] == "chat.completion" and "created" not in result
    assert len(result["choices"]) == 1 and result["choices"][0]["index"] == 1
    message = result["choices"][0]["message"]
    assert message["role"] == "assistant" and message["refusal"] == "blocked"
    assert message["content"] == [
        {"type": "text", "text": "hello"},
        {"type": "image_url", "image_url": {"url": "https://img.test/a", "detail": "high"}},
        {"type": "other", "input_audio": {"data": "abc", "format": "wav"}},
    ]
    tool_call = message["tool_calls"][0]
    assert tool_call["type"] == "function" and tool_call["function"] == {"name": "lookup", "arguments": "{}"}
    assert tool_call["id"].startswith("call_") and tool_call["id"] != "supplier-call-id"
    assert message["function_call"] == {"name": "old_tool", "arguments": "{}"}
    assert result["usage"] == {"prompt_tokens": 2}
    assert result["platform_usage_status"] == "pending"
    assert "supplier" not in str(result)


def test_chat_completion_rejects_invalid_choices():
    with pytest.raises(ValueError, match="choices"):
        serialize_chat_completion({}, alias="x", response_id="id", usage=None)


def test_response_content_annotations_and_response_items_are_allowlisted():
    assert _response_content("text") == []
    assert _response_content([
        None,
        {"type": "output_text", "text": "ok", "annotations": [
            {"type": "url_citation", "start_index": 0, "end_index": 2, "url": "https://example.test", "title": "ref", "quote": "ok", "secret": "x"},
            {"type": "bad", "start_index": True},
        ], "vendor": "hidden"},
        {"vendor": "only-hidden"},
    ]) == [{"type": "output_text", "text": "ok", "annotations": [
        {"type": "url_citation", "start_index": 0, "end_index": 2, "url": "https://example.test", "title": "ref", "quote": "ok"},
        {"type": "bad"},
    ]}]

    item_ids: dict[str, str] = {}
    call_ids: dict[str, str] = {}
    message = _response_item({"type": "message", "id": "up-msg", "role": "assistant", "status": "completed",
                              "content": [{"type": "output_text", "text": "answer"}], "vendor": "hidden"}, item_ids=item_ids)
    call = _response_item({"type": "function_call", "id": "up-call", "call_id": "up-call-id", "name": "f",
                           "arguments": "{}", "status": "failed", "vendor": "hidden"}, item_ids=item_ids, call_ids=call_ids)
    again = _response_item({"type": "custom_tool_call", "id": "up-call", "call_id": "up-call-id", "input": "x"},
                           item_ids=item_ids, call_ids=call_ids)
    reasoning = _response_item({"type": "reasoning", "id": "up-reason", "summary": [{"type": "summary_text", "text": "why", "vendor": "x"}, "bad"]})
    other = _response_item({"type": "web_search_call", "id": "up-search", "status": "unknown", "query": "hidden"})
    assert message and message["status"] == "completed" and message["content"] == [{"type": "output_text", "text": "answer"}]
    assert message["id"] == item_ids["up-msg"] and "vendor" not in str(message)
    assert call and call["id"] == again["id"] and call["call_id"] == again["call_id"]
    assert call["status"] == "failed"
    assert call["name"] == "f" and call["arguments"] == "{}"
    assert reasoning and reasoning["summary"] == [{"type": "summary_text", "text": "why"}]
    assert other and other["type"] == "web_search_call" and "query" not in other and "status" not in other
    assert _response_item({"type": "unsupported", "id": "x"}) is None
    assert _response_item("not-an-item") is None


def test_response_serializer_filters_metadata_and_reuses_platform_ids():
    item_ids: dict[str, str] = {}
    call_ids: dict[str, str] = {}
    result = serialize_response({
        "id": "upstream-response",
        "created_at": False,
        "status": "completed",
        "incomplete_details": {"reason": "max_tool_calls", "vendor": "hidden"},
        "output": [
            {"type": "message", "id": "upstream-item", "role": "assistant", "content": []},
            {"type": "function_call", "id": "upstream-item", "call_id": "upstream-call", "name": "lookup", "arguments": "{}"},
            {"type": "not-supported", "id": "hidden"},
        ],
        "provider": "hidden",
    }, alias="public", response_id="platform-response", usage={"input_tokens": 2}, usage_pending=True,
       item_ids=item_ids, call_ids=call_ids)
    assert result == {
        "id": "platform-response", "object": "response", "model": "public", "status": "completed",
        "incomplete_details": {"reason": "max_tool_calls"}, "usage": {"input_tokens": 2},
        "platform_usage_status": "pending",
        "output": [
            {"type": "message", "id": item_ids["upstream-item"], "role": "assistant", "content": []},
            {"type": "function_call", "id": item_ids["upstream-item"], "call_id": call_ids["upstream-call"],
             "name": "lookup", "arguments": "{}"},
        ],
    }
    with pytest.raises(ValueError, match="output"):
        serialize_response({}, alias="public", response_id="id", usage=None)


def test_image_serializer_filters_invalid_rows_and_uses_fallback_timestamp():
    result = serialize_image_generation({"created": True, "data": [
        None,
        {"url": "", "revised_prompt": "ignored"},
        {"url": "https://example.test/image", "revised_prompt": "revised", "id": "upstream"},
        {"b64_json": "encoded"},
    ]}, alias="public-image", response_id="platform-image", usage={}, usage_pending=True, created_fallback=12)
    assert result == {
        "id": "platform-image", "object": "list", "model": "public-image",
        "data": [{"url": "https://example.test/image", "revised_prompt": "revised"}, {"b64_json": "encoded"}],
        "created": 12, "usage": {}, "platform_usage_status": "pending",
    }
    with pytest.raises(ValueError, match="data"):
        serialize_image_generation({}, alias="x", response_id="id", usage=None)


def test_chat_chunk_normalizes_tool_ids_and_errors():
    tool_call_ids: dict[tuple[int, int], str] = {}
    result = serialize_chat_chunk({
        "id": "vendor-id", "model": "vendor-model", "created": 1,
        "choices": [{"index": -1, "delta": {
            "role": "assistant", "content": None, "reasoning_content": "thinking", "vendor": "hidden",
            "tool_calls": [{"index": True, "id": "vendor-call", "function": {"name": "f", "arguments": "{"}}, "bad"],
            "function_call": {"name": "legacy", "arguments": "{}", "vendor": "hidden"},
        }, "finish_reason": "tool_calls"}],
        "error": {"message": "vendor secret"},
    }, alias="public", response_id="platform-id", usage={"output_tokens": 4}, tool_call_ids=tool_call_ids, usage_pending=True)
    choice = result["choices"][0]
    call = choice["delta"]["tool_calls"][0]
    assert result["object"] == "chat.completion.chunk" and result["id"] == "platform-id"
    assert choice["index"] == 0 and choice["finish_reason"] == "tool_calls"
    assert call["index"] == 0 and call["id"].startswith("call_") and call["function"] == {"name": "f", "arguments": "{"}
    assert tool_call_ids[(0, 0)] == call["id"]
    assert choice["delta"]["function_call"] == {"name": "legacy", "arguments": "{}"}
    assert result["error"] == {"code": "model_service_unavailable", "message": "模型服务暂时不可用"}
    assert result["platform_usage_status"] == "pending" and "vendor secret" not in str(result)


def test_response_event_sanitizes_nested_response_and_ids():
    item_ids: dict[str, str] = {}
    call_ids: dict[str, str] = {}
    result = serialize_response_event({
        "type": "vendor.event", "sequence_number": True, "output_index": 2, "content_index": 0,
        "delta": "visible", "item_id": "upstream-item-id",
        "item": {"type": "function_call", "id": "upstream-function-id", "call_id": "upstream-call-id",
                 "name": "lookup", "arguments": "{}"},
        "part": {"type": "output_text", "text": "hello", "vendor": "hidden"},
        "error": {"message": "secret"},
        "response": {"id": "upstream-response", "output": [], "created_at": False, "vendor": "hidden"},
    }, alias="public", response_id="platform-response", usage=None, item_ids=item_ids, call_ids=call_ids)
    assert result["type"] == "response.in_progress" and "sequence_number" not in result
    assert result["output_index"] == 2 and result["content_index"] == 0 and result["delta"] == "visible"
    assert result["item_id"] == item_ids["upstream-item-id"]
    assert result["item"]["id"] == item_ids["upstream-function-id"]
    assert result["item"]["call_id"] == call_ids["upstream-call-id"]
    assert result["part"] == {"type": "output_text", "text": "hello"}
    assert result["error"] == {"code": "model_service_unavailable", "message": "模型服务暂时不可用"}
    assert result["response"] == {"id": "platform-response", "object": "response", "model": "public", "output": []}
    assert "upstream" not in str(result) and "secret" not in str(result)
