"""Schema enforcement and request-local evidence, without customer data or a GPU."""
import contextlib
import io
import json
import threading
import unittest
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from serve import constrain as C, structured
from serve.format_trace import FormatTrace, TracedConstraint, requested_format
from serve.frontend import ChatTemplate
from serve.server import ByteTokenizer, MockEngine, Service
from serve.test_monitor import Monitor


SCHEMA = {"type": "object", "properties": {"n": {"type": "integer"}},
          "required": ["n"], "additionalProperties": False}
FMT = {"type": "json_schema", "json_schema": {"name": "synthetic", "schema": SCHEMA}}


class Trace(unittest.TestCase):
    def setUp(self):
        strict = mock.patch.dict("os.environ", {"STRATA_TOOL_MASK_STRICT": "1"})
        strict.start()
        self.addCleanup(strict.stop)
        self.tok = ByteTokenizer()
        self.svc = Service(MockEngine(self.tok, "{}", max_context=4096), self.tok,
                           ChatTemplate(Path(__file__).parent / "chat_template.jinja"))
        self.svc.engine.supports_mask = True

    def begin(self, request=None):
        self.svc.begin_request("/v1/chat/completions", request or {"response_format": FMT})
        return self.svc.request_trace.format

    def test_api_format_selection(self):
        for kind in ("json_schema", "json_object", "text"):
            req = {"text": {"format": {"type": kind}}, "response_format": {"type": "lark"}}
            self.assertEqual(requested_format("/v1/responses", req), None if kind == "text" else kind)
        self.assertIsNone(requested_format("/v1/messages", {"response_format": FMT}))
        self.assertIsNone(requested_format("/v1/responses", {"text": []}))

    def test_monitor_off_still_logs_correlated_summary_without_content(self):
        secret = "SYNTHETIC_SCHEMA_CONTENT"
        self.assertIsNone(self.svc.begin_request("/v1/responses", {
            "input": secret, "text": {"format": {"type": "json_schema", "name": secret}}}))
        trace = self.svc.request_trace.format
        with contextlib.redirect_stdout(io.StringIO()) as out:
            trace.finish()
            trace.finish()
        self.assertEqual(len(out.getvalue().splitlines()), 1)
        self.assertIn(trace.facts["id"], out.getvalue())
        self.assertNotIn(secret, out.getvalue())
        self.assertEqual(trace.facts["constraint_status"], "not_evaluated")

    def test_parallel_requests_keep_trace_and_monitor_ids_isolated(self):
        self.svc.api_monitor = True
        barrier = threading.Barrier(8)
        def run(_):
            record = self.svc.begin_request("/v1/chat/completions", {"response_format": FMT})
            trace = self.svc.request_trace.format
            barrier.wait()
            self.assertIs(trace, self.svc.request_trace.format)
            self.assertEqual(record["id"], trace.facts["id"])
            return record["id"]
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(len(set(pool.map(run, range(8)))), 8)

    def test_multiple_generations_keep_distinct_ids_and_one_http_trace(self):
        trace = self.begin()
        for _ in range(2):
            list(self.svc.run(self.tok.encode("synthetic"), False, None, 32, {}, threading.Event()))
        generations = trace.facts["generation_ids"]
        self.assertEqual(len(set(generations)), 2)
        self.assertNotIn(trace.facts["id"], generations)
        queued = [row for row in self.svc.terminal_events if row["event"] == "queued"]
        self.assertEqual({row["request_id"] for row in queued}, set(generations))
        self.assertEqual({row["http_request_id"] for row in queued}, {trace.facts["id"]})

    def test_protocol_use_and_runtime_fallback(self):
        trace = self.begin()
        c = self.svc._with_constraint({"response_format": FMT}, None, False)[C.KEY]
        self.assertFalse(trace.facts["constraint_used"])
        self.assertTrue(c.reply().startswith("MK "))
        self.assertFalse(trace.facts["constraint_used"])
        c.feed(ord("{"))
        self.assertTrue(trace.facts["constraint_used"])
        c.reply()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            c.feed(ord("X"))
            self.assertEqual(c.reply(), "MF")
        self.assertTrue(trace.facts["constraint_fallback"])
        self.assertEqual(trace.facts["constraint_reason"], "mask_runtime_failed")
        self.assertIn('"level": "warning"', out.getvalue())

    def test_thinking_is_not_schema_enforcement(self):
        trace = self.begin()
        c = self.svc._with_constraint({"response_format": FMT}, None, True)[C.KEY]
        self.assertTrue(c.reply().startswith("MF"))
        self.assertEqual(trace.facts["constraint_status"], "waiting")
        c.observe(self.tok.encode("</think>", parse_special=True))
        self.assertTrue(c.reply().startswith("MK "))
        self.assertFalse(trace.facts["constraint_used"])

    def test_tool_name_mask_is_distinct_from_json_mask(self):
        trace = self.begin()
        tools = [{"name": "synthetic", "parameters": {"type": "object"}}]
        c = self.svc._with_constraint({"response_format": FMT}, tools, True)[C.KEY]
        self.assertIsInstance(c, C.ToolNameConstraint)
        c.reply()
        c.feed(ord("a"))
        self.assertTrue(trace.facts["tool_mask_used"])
        self.assertFalse(trace.facts["constraint_used"])
        self.assertEqual(trace.facts["constraint_status"], "waiting")

    def test_missing_engine_or_library_is_visible(self):
        for reason in ("engine_without_mask", "llguidance_missing"):
            trace = self.begin()
            self.svc.engine.supports_mask = reason != "engine_without_mask"
            with mock.patch.object(C, "available", return_value=reason != "llguidance_missing"):
                result = self.svc._with_constraint({"response_format": FMT}, None, False)
            self.assertNotIn(C.KEY, result)
            self.assertEqual(trace.facts["constraint_reason"], reason)

    def test_unsupported_valid_schema_has_full_postvalidation(self):
        schema = {"type": "object", "properties": {"values": {
            "type": "array", "items": {"type": "integer"}, "uniqueItems": True}}, "required": ["values"]}
        fmt = {"type": "json_schema", "json_schema": {"name": "synthetic", "schema": schema}}
        trace = self.begin({"response_format": fmt})
        result = self.svc._with_constraint({"response_format": fmt}, None, False)
        self.assertNotIn(C.KEY, result)
        self.assertEqual(trace.facts["constraint_reason"], "grammar_unavailable")
        _, validator = structured.prepare_format(fmt, [])
        with self.assertRaises(structured.StructuredOutputError):
            structured.validated_json('{"values":[1,1]}', validator, "stop")
        self.assertEqual(structured.validated_json('{"values":[1,2]}', validator, "stop"), '{"values":[1,2]}')

    def test_raw_compiler_error_never_enters_new_logs(self):
        self.begin()
        with mock.patch.object(C, "grammar", side_effect=ValueError("SYNTHETIC_PRIVATE_SCHEMA")):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.svc._with_constraint({"response_format": FMT}, None, False)
                self.svc.request_trace.format.finish()
        self.assertNotIn("SYNTHETIC_PRIVATE_SCHEMA", out.getvalue())


class HTTPFormatMonitor(Monitor):
    def test_response_header_correlates_with_monitor_record(self):
        request = urllib.request.Request(self.base + "/v1/responses",
            json.dumps({"input": "synthetic", "max_output_tokens": 256}).encode(),
            {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=10) as response:
            request_id = response.headers.get("X-Strata-Request-ID")
            response.read()
        self.assertEqual(request_id, self.svc.api_requests[-1]["id"])
        self.assertEqual(len(request_id), 12)

    def test_responses_format_and_summary(self):
        self.engine.script = self.tok.encode('{"n":1}<|im_end|>', parse_special=True)
        for kind in ("json_object", "json_schema", "text", None):
            body = {"model": "synthetic", "input": "Return JSON", "max_output_tokens": 64, "reasoning": {"effort": "none"}}
            if kind:
                body["text"] = {"format": {"type": kind}}
                if kind == "json_schema":
                    body["text"]["format"].update(name="synthetic", schema=SCHEMA)
            code, result = self.request("/v1/responses", body)
            self.assertEqual(code, 200, result)
            record = self.svc.api_requests[-1]
            self.assertEqual(record["response_format"], kind if kind not in (None, "text") else None)
            if kind in ("json_object", "json_schema"):
                self.assertEqual(record["validation_mode"], kind)
                self.assertEqual(record["constraint_reason"], "engine_without_mask")


if __name__ == "__main__":
    unittest.main()
