"""One authorised, real-streaming generation provider for the v2 textbook agent.

stream() yields text_delta / assembled tool_call / done dictionaries. No replay,
chunk simulation, automatic retries, model substitution, hidden reasoning or raw
error-body logging. The engine owns tool execution, turn memory and citations.
"""
from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPSConnection, HTTPException
import json
import math
import os
from queue import Empty, Full, Queue
import socket
from threading import BoundedSemaphore, Event, Lock, Thread
from time import monotonic
from urllib.parse import urlsplit

CHAT_MODEL="gpt-6.2-sol"
URL="https://apinebula.cc/v1/chat/completions"
from ..stage3_provider import ProviderError as LegacyProviderError
from ._sse import StreamFault, decode


# Verified on the fixed URL/model by the two-turn synthetic test in scripts/probe_qa_v2_stream.py.
_NATIVE_TOOLS = True
_MAX_REQUEST = 2 * 1024 * 1024
_ERRORS = {
    "disabled":"本机在线答疑未启用。", "credentials_unavailable":"本机答疑凭据不可用。",
    "request_schema":"本次请求格式有误。", "request_over_budget":"本轮材料超过接口容量。",
    "cancelled":"已停止本次回答。", "local_busy":"本机答疑暂时繁忙，请稍后重试。",
    "network_timeout":"本次回答超时，可重试。", "network_error":"暂时无法连接答疑服务。",
    "provider_rate_limited":"答疑服务暂时限流，请稍后重试。", "provider_unavailable":"答疑服务暂时不可用。",
    "unauthorized":"答疑服务的授权未通过。", "redirect_blocked":"已拒绝跳转到其他服务。",
    "native_tools_unsupported":"当前接口不接受原生工具调用。", "request_rejected":"答疑接口未接受本次请求。",
    "stream_unavailable":"接口未返回实时文本流。", "invalid_stream":"实时回复的传输格式有误。",
    "stream_incomplete":"回复中断，可重试。", "stream_over_budget":"实时回复超过传输上限。",
    "invalid_tool_call":"工具调用不完整。", "unidentified_model":"接口未标明返回型号。",
    "unexpected_model":"接口返回的型号与当前配置不一致。", "provider_stream_error":"上游回复中断，可重试。",
}


class ProviderError(LegacyProviderError):
    """Message is safe for the UI; credentials, prompts and HTTP body never escape."""
    def __init__(self, operation, code, descr=None, status=None, *, retry_after=None):
        super().__init__(operation, code, descr or _ERRORS.get(code, "答疑服务暂时不可用。"), status)
        self.retry_after = self.retry_after_s = retry_after

    def public(self):
        item = {**super().public(), "provider":"apinebula"}
        if self.retry_after is not None:
            item["retry_after_s"] = self.retry_after
        return item


def _cancelled(cancel):
    return bool(cancel() if callable(cancel) else cancel is not None and cancel.is_set())


def _retry_seconds(value):
    if not isinstance(value, str):
        return None
    try:
        seconds = float(value)
    except (ValueError, OverflowError):
        try:
            when = parsedate_to_datetime(value)
            seconds = (when - datetime.now(timezone.utc)).total_seconds()
        except (ValueError, TypeError, OverflowError):
            return None
    return min(86400, max(0, math.ceil(seconds))) if math.isfinite(seconds) else None


class _DirectHTTPS:
    """Fixed direct TLS endpoint; no redirects/proxy forwarding. abort() interrupts a blocked read."""
    def __init__(self, key, payload, timeout_s):
        endpoint = urlsplit(URL)
        self.conn = HTTPSConnection(endpoint.hostname, 443, timeout=min(timeout_s, 10.0))
        self.path, self.timeout = endpoint.path, timeout_s
        self.key, self.payload = key, payload
        self.lock, self.closed, self.sock, self.response = Lock(), False, None, None

    def open(self):
        self.conn.connect()
        with self.lock:
            if self.closed:
                raise ProviderError("chat", "cancelled")
            self.sock = self.conn.sock
            self.sock.settimeout(self.timeout)
        self.conn.request("POST", self.path, self.payload, headers={
            "Authorization":"Bearer " + self.key, "Content-Type":"application/json",
            "Accept":"text/event-stream", "Accept-Encoding":"identity", "User-Agent":"LocalCalculusReader-QA2/1",
        })
        self.response = self.conn.getresponse()
        return self.response

    def abort(self):
        with self.lock:
            self.closed = True
            sock = self.sock if self.sock is not None else self.conn.sock
        if sock:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except (ValueError, OSError):
                pass

    def close(self):
        try:
            if self.response is not None:
                self.response.close()
        finally:
            self.conn.close()
            self.key = self.payload = self.sock = None


def _status_error(response, has_tools):
    status = response.status
    if status == 429:
        return ProviderError("chat", "provider_rate_limited", status=status,
                             retry_after=_retry_seconds(response.headers.get("Retry-After")))
    if 300 <= status < 400:
        code = "redirect_blocked"
    elif status in (401, 403):
        code = "unauthorized"
    elif status in (408, 504):
        code = "network_timeout"
    elif status == 413:
        code = "request_over_budget"
    elif status in (400, 422):
        code = "request_rejected"
        # Only classify an explicit feature rejection. Never label ordinary provider errors unsupported.
        if has_tools:
            try:
                err = json.loads(response.read(8192)).get("error") or {}
                bad_param = err.get("param") in ("tools", "tool_choice", "tool_calls")
                msg = str(err.get("message", "")).lower()
                known = str(err.get("code", "")) in {"unsupported_parameter", "unknown_parameter", "unsupported_feature"}
                mentions_tools = any(t in msg for t in ("tool calls", "tool calling", "tool_choice", "tools"))
                if (bad_param and known) or (mentions_tools and ("not supported" in msg or "does not support" in msg)):
                    code = "native_tools_unsupported"
            except (AttributeError, ValueError, UnicodeError):
                pass
    else:
        code = "provider_unavailable"
    return ProviderError("chat", code, status=status)


def _make_payload(model, messages, tools, tool_choice, max_tokens):
    if not isinstance(messages, (list, tuple)) or not messages:
        raise ProviderError("chat", "request_schema")
    for m in messages:
        if not isinstance(m, dict) or m.get("role") not in {"user","assistant","system","developer","tool"}:
            raise ProviderError("chat","request_schema")
        # Function-call history is part of the actual standard messages, not converted to a synthetic prompt.
        if not isinstance(m.get("content"), str) and not (
                m["role"] == "assistant" and m.get("content") is None and isinstance(m.get("tool_calls"), list)):
            raise ProviderError("chat","request_schema")
        if m["role"] == "tool" and not isinstance(m.get("tool_call_id"), str):
            raise ProviderError("chat","request_schema")
    payload = {"model":model, "messages":messages, "stream":True, "stream_options":{"include_usage":True}}
    if tools is not None:
        if not isinstance(tools, (list, tuple)):
            raise ProviderError("chat", "request_schema")
        if tools:
            payload["tools"] = tools
            if tool_choice is not None:
                payload["tool_choice"] = tool_choice
    if max_tokens is not None:
        if type(max_tokens) is not int or not 1 <= max_tokens <= 16384:
            raise ProviderError("chat", "request_schema")
        payload["max_tokens"] = max_tokens
    try:
        body = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",",":")).encode("utf-8")
    except (TypeError, ValueError, UnicodeError):
        raise ProviderError("chat", "request_schema") from None
    if len(body) > _MAX_REQUEST:
        raise ProviderError("chat", "request_over_budget")
    return body


class ApinebulaProvider:
    model = CHAT_MODEL

    def __init__(self, *, key, transport_factory=None, concurrency=2, timeout_s=75,
                 native_tools_supported=_NATIVE_TOOLS):
        if not isinstance(key, str) or not key:
            raise ProviderError("setup", "credentials_unavailable")
        self._key = key
        self._transport_factory = transport_factory or _DirectHTTPS
        self._slots = BoundedSemaphore(concurrency)
        self._rate_lock, self._resume_after = Lock(), 0.0
        self.timeout_s = timeout_s
        # True = tested; False = disabled/unsupported; None = unknown (not probed per student question).
        self.native_tools_supported = native_tools_supported

    def stream(self, messages, *, tools=None, tool_choice=None, timeout_s=None, cancel=None, max_tokens=None):
        """Yield as each upstream SSE event arrives. cancel is an Event or callable.

        One monotonic deadline includes queue, connect, model and read. A short-poll
        consumer can cancel even while the worker is waiting for response headers.
        A cancelled worker retains its semaphore slot until its actual socket exits.
        """
        start = monotonic()
        try:
            timeout = float(self.timeout_s if timeout_s is None else timeout_s)
            if not math.isfinite(timeout) or not 0 < timeout <= 600:
                raise ValueError
        except (TypeError, ValueError):
            raise ProviderError("chat", "request_schema") from None
        deadline = start + timeout
        if _cancelled(cancel):
            raise ProviderError("chat", "cancelled")
        with self._rate_lock:
            wait = self._resume_after - start
            if wait > 0:
                raise ProviderError("chat","provider_rate_limited",status=429,retry_after=math.ceil(wait))
        body = _make_payload(self.model, messages, tools, tool_choice, max_tokens)
        transport = self._transport_factory(self._key, body, timeout)
        while not self._slots.acquire(timeout=min(0.05, max(0,deadline-monotonic()))):
            if _cancelled(cancel):
                raise ProviderError("chat","cancelled")
            if monotonic() >= deadline:
                raise ProviderError("chat","local_busy")
        output, halt = Queue(maxsize=32), Event()

        def put(value):
            if isinstance(value,ProviderError) and hasattr(transport,'mark_error'):
                transport.mark_error(value)
            while not halt.is_set():
                try:
                    output.put(value, timeout=0.05)
                    return
                except Full:
                    pass

        def pump():
            try:
                response = transport.open()
                if not 200 <= response.status < 300:
                    raise _status_error(response, bool(tools))
                if (response.headers.get("Content-Type") or "").split(";",1)[0].strip().lower() != "text/event-stream":
                    raise ProviderError("chat","stream_unavailable",status=response.status)
                for event in decode(response, self.model, start):
                    if event.get('type')=='done' and hasattr(transport,'done'):
                        transport.done(event)
                    if halt.is_set():
                        break
                    put(event)
            except ProviderError as exc:
                if exc.code == "provider_rate_limited" and exc.retry_after is not None:
                    with self._rate_lock:
                        self._resume_after = max(self._resume_after, monotonic() + exc.retry_after)
                put(exc)
            except StreamFault as exc:
                put(ProviderError("chat",exc.code))
            except (TimeoutError, socket.timeout):
                put(ProviderError("chat","network_timeout"))
            except (OSError, HTTPException):
                put(ProviderError("chat","network_error"))
            except Exception:
                # No decoder/HTTP exception may leak a request, header, raw packet or credential.
                put(ProviderError("chat","invalid_stream"))
            finally:
                try:
                    transport.close()
                finally:
                    self._slots.release()

        try:
            worker = Thread(target=pump, name="qa-agent-sse", daemon=True)
            worker.start()
        except Exception:
            self._slots.release()
            raise ProviderError("chat","local_busy") from None
        try:
            while True:
                if _cancelled(cancel):
                    raise ProviderError("chat","cancelled")
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise ProviderError("chat","network_timeout")
                try:
                    event = output.get(timeout=min(remaining,0.05))
                except Empty:
                    continue
                if isinstance(event, ProviderError):
                    raise event
                yield event
                if event["type"] == "done":
                    return
        finally:
            halt.set()
            transport.abort()
