"""Offline contract: python -B -m unittest server.qa_agent.test_stream_provider -v."""
import io
import json
import threading
import time
import unittest
from unittest.mock import patch

from ._sse import frames
from .provider import ApinebulaProvider, ProviderError, _retry_seconds

MODEL = "gpt-6.2-sol"
MSG = [{"role":"user","content":"public arithmetic example"}]


def sse(delta=None, finish=None, **extra):
    data = {"model":MODEL, "choices":[{"index":0, "delta":delta or {}, "finish_reason":finish}], **extra}
    return b"data: " + json.dumps(data, ensure_ascii=False).encode() + b"\r\n\r\n"


END = b"data: [DONE]\r\n\r\n"


class Response(io.BytesIO):
    def __init__(self, payload=b"", status=200, **headers):
        super().__init__(payload)
        self.status, self.headers = status, {"Content-Type":"text/event-stream", **headers}


class Fake:
    def __init__(self, response, wait=False):
        self.response, self.wait = response, wait
        self.opened, self.stopped, self.closed = threading.Event(), threading.Event(), threading.Event()
        self.payload = None
        self.count = 0

    def factory(self, key, payload, timeout):
        self.payload, self.count = json.loads(payload), self.count + 1
        return self

    def open(self):
        self.opened.set()
        if self.wait:
            self.stopped.wait(2)
        return self.response

    def abort(self):
        self.stopped.set()

    def close(self):
        self.closed.set()


def fixture(payload=b"", *, status=200, wait=False, **headers):
    fake = Fake(Response(payload, status, **headers), wait)
    return ApinebulaProvider(key="test-only", transport_factory=fake.factory), fake


class TestTransport(unittest.TestCase):
    def test_first_content_yielded_before_upstream_finishes(self):
        gate = threading.Event()
        class Gated(Response):
            def readline(self, limit):
                if self.tell() >= boundary:
                    gate.wait(2)
                return super().readline(limit)
        first = sse({"content":"甲"})
        boundary = len(first)
        fake = Fake(Gated(first + sse({"content":"乙"}, "stop") + END))
        api = ApinebulaProvider(key="test-only", transport_factory=fake.factory)
        it = api.stream(MSG)
        try:
            t = time.monotonic()
            self.assertEqual(next(it)["text"], "甲")
            self.assertLess(time.monotonic()-t, 0.8)
            self.assertFalse(fake.closed.is_set())
            gate.set()
            other, done = list(it)
            self.assertEqual(other["text"], "乙")
            self.assertEqual(done["content_fragments"], 2)
            self.assertNotEqual(done["ttft_ms"], None)
        finally:
            gate.set()
            it.close()

    def test_interleaved_fragmented_calls_and_standard_history(self):
        def part(idx, fid=None, name=None, a=None):
            return {"index":idx, "id":fid, "type":"function", "function":{"name":name,"arguments":a}}
        one = part(1, "r", "search", '{"query":')
        two = part(0, "l", "look", '{"id":"a')
        stream = (b": ping\r\n\r\n" + sse({"tool_calls":[one,two]})
                  + sse({"tool_calls":[part(0, "0", "up", '"}'),part(1, "1", "_more", '"b"}')]}, "tool_calls")
                  + sse(choices=[], usage={"prompt_tokens":2,"completion_tokens":3,"total_tokens":5,"bad":"x"})
                  + END)
        api,fake = fixture(stream)
        old = [{"role":"assistant","content":None,"tool_calls":[{"id":"old","type":"function","function":{
            "name":"lookup","arguments":"{}"}}]},{"role":"tool","tool_call_id":"old","content":"18"}]
        long_note = "完整长选区中的公式" * 3000 + "尾端不可静默裁掉"
        messages = MSG*6 + old + [{"role":"user","content":long_note}]
        tools = [{"type":"function","function":{"name":"lookup","parameters":{"type":"object"}}}]
        events = list(api.stream(messages, tools=tools, tool_choice="auto"))
        self.assertEqual([(x["id"],x["name"],json.loads(x["arguments"])) for x in events[:-1]],
                         [("l0","lookup",{"id":"a"}),("r1","search_more",{"query":"b"})])
        done = events[-1]
        self.assertEqual((done["served_model"], done["finish_reason"], done["tool_fragments"],done["ttft_ms"]),
                         (MODEL,"tool_calls",4,None))
        self.assertTrue(done["done_marker"])
        self.assertEqual(done["usage"], {"prompt_tokens":2,"completion_tokens":3,"total_tokens":5})
        self.assertEqual(fake.payload["messages"], messages)
        self.assertTrue(fake.payload["stream"])
        self.assertEqual(fake.payload["stream_options"], {"include_usage":True})

    def test_private_fields_and_split_tags_never_sent(self):
        api,_ = fixture(sse({"reasoning_content":"secret","content":"答[ E ]<th"})
                        + sse({"content":"ink>secret</th"}) + sse({"content":"ink>案[E1]；x<y"}, "stop")+END)
        events = list(api.stream(MSG))
        self.assertEqual("".join(x.get("text","") for x in events), "答[ E ]案[E1]；x<y")
        self.assertNotIn("secret", str(events))
        self.assertEqual(events[-1]["finish_reason"], "stop")

    def test_length_keeps_text_does_not_execute_incomplete_tool(self):
        api,_ = fixture(sse({"content":"已有推导"}) + sse({"tool_calls":[
            {"index":0,"id":"p","function":{"name":"lookup","arguments":"{"}}]}, "length")+END)
        events = list(api.stream(MSG))
        self.assertEqual([x["type"] for x in events], ["text_delta","done"])
        self.assertTrue(events[-1]["partial"])

    def test_abrupt_eof_retains_streamed_text_then_errors(self):
        api,_ = fixture(sse({"content":"开头"}))
        it = api.stream(MSG)
        self.assertEqual(next(it)["text"], "开头")
        with self.assertRaises(ProviderError) as ctx:
            next(it)
        self.assertEqual(ctx.exception.code, "stream_incomplete")

    def test_stop_with_eof_but_no_done_marker_is_a_reported_dialect(self):
        api,_ = fixture(sse({"content":"正文"},"stop"))
        self.assertFalse(list(api.stream(MSG))[-1]["done_marker"])

    def test_cancellation_in_slow_headers_interrupts_and_releases_worker(self):
        api,fake = fixture(sse({"content":"not used"},"stop")+END, wait=True)
        cancel = threading.Event()
        def trigger():
            self.assertTrue(fake.opened.wait(1))
            cancel.set()
        th = threading.Thread(target=trigger); th.start()
        with self.assertRaises(ProviderError) as exc:
            list(api.stream(MSG,cancel=cancel))
        th.join()
        self.assertEqual(exc.exception.code, "cancelled")
        self.assertTrue(fake.stopped.is_set())
        self.assertTrue(fake.closed.wait(1))

    def test_pre_cancelled_does_not_contact_service(self):
        api,fake = fixture()
        with self.assertRaises(ProviderError) as exc:
            list(api.stream(MSG,cancel=lambda: True))
        self.assertEqual(exc.exception.code, "cancelled")
        self.assertFalse(fake.opened.is_set())

    def test_deadline_includes_wait_for_response_headers(self):
        api,fake = fixture(sse({"content":"non-temporal mock"},"stop")+END, wait=True)
        start = time.monotonic()
        with self.assertRaises(ProviderError) as exc:
            list(api.stream(MSG,timeout_s=0.07))
        self.assertEqual(exc.exception.code, "network_timeout")
        self.assertLess(time.monotonic()-start,0.7)
        self.assertTrue(fake.closed.wait(1))

    def test_429_retry_after_no_replay_or_echo(self):
        api,fake=fixture(b"confidential upstream raw body",status=429,**{"Retry-After":"4"})
        for _ in range(2):
            with self.assertRaises(ProviderError) as ctx:
                list(api.stream(MSG))
            err = ctx.exception
            self.assertEqual((err.code,err.status,err.retry_after),("provider_rate_limited",429,4))
            self.assertNotIn("confidential",str(err.public()))
        self.assertEqual(fake.count,1)
        self.assertIsNone(_retry_seconds("NaN"))

    def test_ordinary_server_errors_are_not_native_tool_incompatibility(self):
        for status, expected in [(302,"redirect_blocked"),(403,"unauthorized"),(500,"provider_unavailable")]:
            with self.subTest(status=status):
                api,_ = fixture(status=status)
                with self.assertRaises(ProviderError) as ctx:
                    list(api.stream(MSG,tools=[{}]))
                self.assertEqual(ctx.exception.code,expected)
        api,_=fixture(json.dumps({"error":{"param":"tools","code":"unsupported_parameter"}}).encode(),status=400)
        with self.assertRaises(ProviderError) as ctx:
            list(api.stream(MSG, tools=[{}]))
        self.assertEqual(ctx.exception.code,"native_tools_unsupported")

    def test_nonstream_json_never_synthesises_text_deltas(self):
        api,_=fixture(b'{"full":"body"}', **{"Content-Type":"application/json"})
        with self.assertRaises(ProviderError) as ctx:
            list(api.stream(MSG))
        self.assertEqual(ctx.exception.code,"stream_unavailable")

    def test_malformed_or_wrong_model_never_shown(self):
        for payload, expected in [(b"data: private-raw-body\n\n","invalid_stream"),
                                  (sse({"content":"private-raw-body"},model="other"),"unexpected_model")]:
            with self.subTest(expected=expected):
                api,_ = fixture(payload)
                with self.assertRaises(ProviderError) as ctx:
                    list(api.stream(MSG))
                self.assertEqual(ctx.exception.code, expected)
                self.assertNotIn("private-raw-body",str(ctx.exception.public()))

    def test_multiline_sse_frame_ignores_comments_and_event_metadata(self):
        self.assertEqual(list(frames(io.BytesIO(b":heartbeat\nid: 3\nevent: message\ndata: [1,\ndata: 2]\n\n"))),
                         [b"[1,\n2]"])

    def test_project_disabled_does_not_load_key(self):
        with patch.dict("os.environ",{"STAGE3_APINEBULA_ENABLED":"0"}):
            with self.assertRaises(ProviderError) as ctx:
                ApinebulaProvider.from_project()
        self.assertEqual(ctx.exception.code,"disabled")


if __name__ == "__main__":
    unittest.main()
