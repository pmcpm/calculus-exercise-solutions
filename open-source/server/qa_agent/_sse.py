"""Decode Chat Completions SSE without collecting a whole reply or leaking reasoning fields."""
from __future__ import annotations

import json
from time import monotonic
from typing import Iterator

MAX_FRAME = 512 * 1024
MAX_WIRE = 8 * 1024 * 1024
MAX_TOOL_ARGUMENTS = 64 * 1024


class StreamFault(Exception):
    """Only a fixed code, never provider bytes or message text."""
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def frames(response) -> Iterator[bytes]:
    """SSE events, including multiple data lines, keep-alive comments and final EOF."""
    data, size, total = [], 0, 0
    while True:
        line = response.readline(MAX_FRAME + 2)
        total += len(line)
        if len(line) > MAX_FRAME or total > MAX_WIRE:
            raise StreamFault("stream_over_budget")
        if not line:
            if data:
                yield b"\n".join(data)
            break
        line = line.rstrip(b"\r\n")
        if not line:
            if data:
                yield b"\n".join(data)
                data, size = [], 0
        elif line.startswith(b"data:") or line == b"data":
            part = line[5:]
            if part.startswith(b" "):
                part = part[1:]
            size += len(part) + 1
            if size > MAX_FRAME:
                raise StreamFault("stream_over_budget")
            data.append(part)


class _Visible:
    """Some gateways put private thought tags in content instead of reasoning_content."""
    def __init__(self):
        self.suffix = ""
        self.end_tag = None

    def feed(self, value: str, final=False) -> str:
        text, self.suffix = self.suffix + value, ""
        shown = []
        while text:
            tags = [self.end_tag] if self.end_tag else ["<think>", "<analysis>"]
            lower = text.lower()
            hits = [(i, t) for t in tags if (i := lower.find(t)) >= 0]
            if hits:
                i, tag = min(hits)
                if not self.end_tag:
                    shown.append(text[:i])
                    self.end_tag = "</" + tag[1:]
                else:
                    self.end_tag = None
                text = text[i+len(tag):]
                continue
            # Hold only a possible split delimiter prefix. Normal math/text flows immediately.
            n = 0 if final else max((k for t in tags for k in range(1, len(t))
                                     if lower.endswith(t[:k])), default=0)
            if n:
                self.suffix = text[-n:]
            if not self.end_tag:
                shown.append(text[:-n] if n else text)
            break
        return "".join(shown)


def _token_usage(value):
    from usage_ledger import usage_of
    return usage_of(value)


def _upstream_error(info):
    if not isinstance(info, dict):
        return "provider_stream_error"
    if str(info.get("code") or info.get("type")) in {"429", "rate_limit_exceeded", "rate_limit_error"}:
        return "provider_rate_limited"
    return "provider_stream_error"


def decode(response, model: str, start: float, clock=monotonic):
    ms = lambda: max(0, round(1000 * (clock() - start)))
    usage, calls, visible = {}, {}, _Visible()
    served = finish = ttft = first_tool = None
    count = pieces = tool_pieces = 0
    marker = False
    for raw in frames(response):
        if not raw.strip():
            continue
        if raw.strip() == b"[DONE]":
            marker = True
            break
        try:
            packet = json.loads(raw)
        except (ValueError, UnicodeError):
            raise StreamFault("invalid_stream") from None
        if not isinstance(packet, dict):
            raise StreamFault("invalid_stream")
        if packet.get("error"):
            raise StreamFault(_upstream_error(packet["error"]))
        if packet.get("model"):
            if packet["model"] != model:
                raise StreamFault("unexpected_model")
            served = model
        count += 1
        usage.update(_token_usage(packet.get("usage")))
        choices = packet.get("choices") or []
        if not isinstance(choices, list):
            raise StreamFault("invalid_stream")
        for choice in choices:
            if not isinstance(choice, dict) or choice.get("index", 0) != 0:
                continue
            delta = choice.get("delta") or {}
            if not isinstance(delta, dict):
                raise StreamFault("invalid_stream")
            text = delta.get("content")
            if isinstance(text, list):
                text = "".join(x["text"] for x in text if isinstance(x, dict)
                               and x.get("type") in ("text", "output_text") and isinstance(x.get("text"), str))
            # Never inspect/log or display reasoning_content, refusal metadata or hidden reasoning.
            if isinstance(text, str) and text:
                if not served:
                    raise StreamFault("unidentified_model")
                if out := visible.feed(text):
                    pieces += 1
                    if ttft is None and out.strip():
                        ttft = ms()
                    yield {"type": "text_delta", "text": out, "offset_ms": ms()}
            parts = delta.get("tool_calls") or []
            if not isinstance(parts, list):
                raise StreamFault("invalid_tool_call")
            for part in parts:
                if not isinstance(part, dict) or not served:
                    raise StreamFault("invalid_tool_call")
                idx = part.get("index", 0)
                if type(idx) is not int or not 0 <= idx < 32 or part.get("type") not in (None, "function"):
                    raise StreamFault("invalid_tool_call")
                if first_tool is None:
                    first_tool = ms()
                tool_pieces += 1
                a = calls.setdefault(idx, {"type":"tool_call", "index":idx, "id":"", "name":"", "arguments":""})
                pieces_map = part.get("function") or {}
                if not isinstance(pieces_map, dict):
                    raise StreamFault("invalid_tool_call")
                for key, chunk, limit in (("id", part.get("id"), 384), ("name", pieces_map.get("name"), 128),
                                          ("arguments", pieces_map.get("arguments"), MAX_TOOL_ARGUMENTS)):
                    if chunk is None:
                        continue
                    if not isinstance(chunk, str) or len(chunk) + len(a[key]) > limit:
                        raise StreamFault("invalid_tool_call")
                    a[key] += chunk
            if choice.get("finish_reason"):
                reason = choice["finish_reason"]
                if not isinstance(reason, str) or finish not in (None, reason):
                    raise StreamFault("invalid_stream")
                finish = reason
    if not served:
        raise StreamFault("unidentified_model")
    if finish not in {"tool_calls", "stop", "end_turn", "length", "content_filter"}:
        raise StreamFault("stream_incomplete")
    if tail := visible.feed("", final=True):
        pieces += 1
        if tail.strip() and ttft is None:
            ttft = ms()
        yield {"type": "text_delta", "text": tail, "offset_ms": ms()}
    if finish == "tool_calls":
        if not calls or any(not a["name"] or not a["id"] for a in calls.values()):
            raise StreamFault("invalid_tool_call")
        for key in sorted(calls):
            yield calls[key]
    elif finish in {"stop", "end_turn"} and (calls or not pieces):
        raise StreamFault("stream_incomplete")
    yield {"type":"done", "finish_reason":finish, "partial":finish in {"length", "content_filter"},
           "served_model":served, "usage":usage, "ttft_ms":ttft, "first_tool_ms":first_tool,
           "elapsed_ms":ms(), "sse_events":count, "content_fragments":pieces,
           "tool_fragments":tool_pieces, "done_marker":marker}
