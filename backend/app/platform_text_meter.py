"""Canonical text accounting for the platform's versioned sales meter.

This module does not persist payloads or use supplier usage. Media bytes and
URLs are represented by their content type and measured by the media meter.
"""

import json
from typing import Any

from .platform_tokenizer import TOKENIZER_VERSION, SegmentedTokenCounter, count_segmented_tokens


TEXT_METER_VERSION = "text-v2"
_INPUT_FIELDS = {
    "chat": ("messages", "tools", "tool_choice", "functions", "function_call"),
    "responses": ("input", "instructions", "tools", "tool_choice", "text", "prompt"),
    "embeddings": ("input", "instructions"),
}
_MEDIA_TYPES = {
    "image_url", "input_image", "image", "video_url", "input_video", "video",
    "audio_url", "input_audio", "audio", "output_audio", "file", "input_file",
}
_MESSAGE_FIELDS = {
    "role", "content", "refusal", "tool_calls", "function_call", "reasoning_content",
}
_OUTPUT_ITEM_FIELDS = {
    "type", "role", "content", "text", "refusal", "name", "arguments", "output",
    "function", "tool_calls", "function_call", "reasoning_content", "summary", "message",
}


def _without_media(value: Any) -> Any:
    if isinstance(value, list):
        return [_without_media(item) for item in value]
    if isinstance(value, dict):
        kind = value.get("type")
        if isinstance(kind, str) and kind in _MEDIA_TYPES:
            return {"type": kind}
        return {key: _without_media(item) for key, item in value.items()}
    return value


def _serialize(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _public_output(value: Any) -> Any:
    """Keep content and tool arguments, excluding provider-generated identifiers."""
    if isinstance(value, list):
        return [_public_output(item) for item in value]
    if isinstance(value, dict):
        kind = value.get("type")
        if isinstance(kind, str) and kind in _MEDIA_TYPES:
            return {"type": kind}
        return {
            key: (_without_media(item) if key in {"arguments", "output"} else _public_output(item))
            for key, item in value.items() if key in _OUTPUT_ITEM_FIELDS
        }
    return value


def normalized_input(operation: str, request: dict[str, Any]) -> str:
    """Serialize only customer-supplied content and tool definitions."""
    if operation not in _INPUT_FIELDS:
        raise ValueError("不支持该文本计量操作")
    if not isinstance(request, dict):
        raise TypeError("文本计量请求必须是对象")
    selected = {key: request[key] for key in _INPUT_FIELDS[operation] if key in request}
    return _serialize(_without_media(selected))


def normalized_output(operation: str, response: dict[str, Any]) -> str:
    """Serialize publicly returned text and tool calls, never supplier usage."""
    if not isinstance(response, dict):
        raise TypeError("文本计量响应必须是对象")
    if operation == "embeddings":
        return ""
    if operation == "chat":
        choices = response.get("choices", [])
        if not isinstance(choices, list):
            raise ValueError("文本响应的 choices 格式无效")
        result = []
        for choice in choices:
            if not isinstance(choice, dict):
                raise ValueError("文本响应的 choice 格式无效")
            item: dict[str, Any] = {}
            if isinstance(choice.get("message"), dict):
                item["message"] = {k: v for k, v in choice["message"].items() if k in _MESSAGE_FIELDS}
            if "text" in choice:
                item["text"] = choice["text"]
            result.append(item)
        return _serialize(_public_output(result))
    if operation == "responses":
        output = response.get("output", [])
        if not isinstance(output, list):
            raise ValueError("文本响应的 output 格式无效")
        result = []
        for item in output:
            if not isinstance(item, dict):
                raise ValueError("文本响应的 output 条目无效")
            result.append({k: v for k, v in item.items() if k in _OUTPUT_ITEM_FIELDS})
        return _serialize(_public_output(result))
    raise ValueError("不支持该文本计量操作")


def measure_text(operation: str, request: dict[str, Any], response: dict[str, Any]) -> dict[str, Any]:
    """Return deterministic platform metrics without recording private text."""
    input_tokens = count_segmented_tokens(normalized_input(operation, request))
    output_tokens = 0 if operation == "embeddings" else count_output_fields(json.loads(normalized_output(operation, response)))
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
        "meter_version": TEXT_METER_VERSION,
        "tokenizer_version": TOKENIZER_VERSION,
    }


def count_output_fields(value: Any) -> int:
    """Sum independent field-key and scalar counts, ignoring null values."""
    if value is None:
        return 0
    if isinstance(value, dict):
        return sum(count_segmented_tokens(key) + count_output_fields(item)
                   for key, item in value.items() if item is not None)
    if isinstance(value, list):
        return sum(count_output_fields(item) for item in value)
    if isinstance(value, str):
        return count_segmented_tokens(value)
    return count_segmented_tokens(_serialize(value))


class ChatStreamMeter:
    """Accumulate public Chat output by logical field, not by SSE chunk."""

    def __init__(self) -> None:
        self._keys: set[tuple[tuple[Any, ...], str]] = set()
        self._fields: dict[tuple[Any, ...], SegmentedTokenCounter] = {}
        self._constants: dict[tuple[Any, ...], str] = {}

    def _key(self, parent: tuple[Any, ...], name: str) -> tuple[Any, ...]:
        self._keys.add((parent, name))
        return (*parent, name)

    def _field(self, parent: tuple[Any, ...], name: str, text: Any, *, constant: bool = False) -> None:
        if text is None:
            return
        if not isinstance(text, str):
            raise ValueError("流式文本字段格式无效")
        path = self._key(parent, name)
        if constant:
            previous = self._constants.setdefault(path, text)
            if previous != text:
                raise ValueError("流式文本固定字段发生变化")
            if path in self._fields:
                return
        self._fields.setdefault(path, SegmentedTokenCounter()).append(text)

    def feed(self, event: dict[str, Any]) -> None:
        choices = event.get("choices", [])
        if not isinstance(choices, list):
            raise ValueError("流式 choices 格式无效")
        for choice in choices:
            if not isinstance(choice, dict):
                raise ValueError("流式 choice 索引无效")
            choice_index = choice.get("index", 0 if len(choices) == 1 else None)
            if isinstance(choice_index, bool) or not isinstance(choice_index, int) or choice_index < 0:
                raise ValueError("流式 choice 索引无效")
            root = (choice_index,)
            if "text" in choice:
                self._field(root, "text", choice["text"])
            delta = choice.get("delta")
            if "message" in choice:
                raise ValueError("流式输出包含非增量消息")
            if not isinstance(delta, dict):
                continue
            message = self._key(root, "message")
            for name in ("role", "content", "refusal", "reasoning_content"):
                if name in delta:
                    self._field(message, name, delta[name], constant=name == "role")
            for name in ("tool_calls", "function_call"):
                value = delta.get(name)
                if value is None:
                    continue
                parent = self._key(message, name)
                if name == "tool_calls":
                    if not isinstance(value, list):
                        raise ValueError("流式工具调用格式无效")
                    for call in value:
                        if (not isinstance(call, dict) or isinstance(call.get("index"), bool)
                                or not isinstance(call.get("index"), int) or call["index"] < 0):
                            raise ValueError("流式工具调用索引无效")
                        self._tool((*parent, call["index"]), call, nested=True)
                elif isinstance(value, dict):
                    self._tool(parent, value, nested=False)
                else:
                    raise ValueError("流式函数调用格式无效")

    def _tool(self, parent: tuple[Any, ...], value: dict[str, Any], *, nested: bool) -> None:
        if nested:
            if "type" in value:
                self._field(parent, "type", value["type"], constant=True)
            function = value.get("function")
            if function is None:
                return
            if not isinstance(function, dict):
                raise ValueError("流式函数格式无效")
            parent = self._key(parent, "function")
            value = function
        for name in ("name", "arguments"):
            if name in value:
                self._field(parent, name, value[name])

    def finish(self) -> int:
        return sum(count_segmented_tokens(name) for _, name in self._keys) + sum(
            counter.finish() for counter in self._fields.values()
        )


class ResponsesStreamMeter(ChatStreamMeter):
    """Accumulate documented Responses text and function-call delta events."""

    def __init__(self) -> None:
        super().__init__()
        self._items: set[int] = set()
        self._done_items: set[int] = set()

    @staticmethod
    def _index(value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("流式输出索引无效")
        return value

    def feed(self, event: dict[str, Any]) -> None:
        event_type = event.get("type")
        if event_type in {"response.content_part.added", "response.output_text.delta", "response.refusal.delta",
                          "response.function_call_arguments.delta"} and event.get("output_index") in self._done_items:
            raise ValueError("已完成的流式条目继续输出")
        if event_type == "response.output_item.added":
            index = self._index(event.get("output_index"))
            item = event.get("item")
            if not isinstance(item, dict) or index in self._items:
                raise ValueError("流式输出条目无效")
            if "content" in item:
                if not isinstance(item["content"], list) or item["content"]:
                    raise ValueError("流式初始内容无效")
            if any(item.get(name) is not None and not isinstance(item[name], str)
                   for name in ("type", "role", "name", "arguments")):
                raise ValueError("流式文本字段格式无效")
            self._items.add(index)
            root = (index,)
            for name in ("type", "role", "name"):
                if name in item:
                    self._field(root, name, item[name], constant=True)
            if "arguments" in item:
                self._field(root, "arguments", item["arguments"])
            if "content" in item:
                self._key(root, "content")
        elif event_type == "response.content_part.added":
            index = self._index(event.get("output_index"))
            part_index = self._index(event.get("content_index"))
            part = event.get("part")
            if index not in self._items or not isinstance(part, dict):
                raise ValueError("流式内容条目无效")
            parent = (*self._key((index,), "content"), part_index)
            if "type" in part:
                self._field(parent, "type", part["type"], constant=True)
            for name in ("text", "refusal"):
                if name in part:
                    self._field(parent, name, part[name])
        elif event_type in {"response.output_text.delta", "response.refusal.delta"}:
            index = self._index(event.get("output_index"))
            part_index = self._index(event.get("content_index"))
            if index not in self._items:
                raise ValueError("流式输出条目缺失")
            parent = (*self._key((index,), "content"), part_index)
            self._field(parent, "text" if event_type == "response.output_text.delta" else "refusal", event.get("delta"))
        elif event_type == "response.function_call_arguments.delta":
            index = self._index(event.get("output_index"))
            if index not in self._items:
                raise ValueError("流式工具条目缺失")
            self._field((index,), "arguments", event.get("delta"))
        elif event_type == "response.output_item.done":
            index = self._index(event.get("output_index"))
            item = event.get("item")
            if index not in self._items or index in self._done_items or not isinstance(item, dict):
                raise ValueError("流式完成条目无效")
            actual = sum(count_segmented_tokens(name) for parent, name in self._keys if parent[0] == index)
            actual += sum(counter.finish() for path, counter in self._fields.items() if path[0] == index)
            if actual != count_output_fields(_public_output(item)):
                raise ValueError("流式增量与完成条目不一致")
            self._done_items.add(index)
        elif isinstance(event_type, str) and event_type.endswith(".delta"):
            raise ValueError("流式增量类型暂不支持计量")

    @property
    def has_items(self) -> bool:
        return bool(self._items) and self._items == self._done_items
