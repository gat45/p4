"""Tests des adaptateurs d'outils (serveur HTTP local, aucun reseau externe)."""
from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from adapters import (AdapterError, openai_compatible, parse_native_tool_calls,
                      parse_tool_payload, _template_messages)


class _Handler(BaseHTTPRequestHandler):
    requests = []
    reply = {}
    status = 200

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n).decode("utf-8"))
        _Handler.requests.append((dict(self.headers), body))
        data = json.dumps(_Handler.reply).encode("utf-8")
        self.send_response(_Handler.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class AdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), _Handler)
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}/v1"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        _Handler.requests.clear()
        _Handler.status = 200

    def test_request_and_tool_call_normalization(self):
        _Handler.reply = {"choices": [{"message": {
            "role": "assistant", "content": None,
            "tool_calls": [{"id": "a", "type": "function",
                            "function": {"name": "memory_fit", "arguments": {"bytes": 42}}}]}}]}
        call = openai_compatible(base_url=self.url, api_key="secret", model="m", timeout=5)
        out = call(messages=[{"role": "user", "content": "x"}], tools=[{"type": "function"}],
                   parallel_tool_calls=True)
        headers, body = _Handler.requests[0]
        self.assertEqual(headers.get("Authorization"), "Bearer secret")
        self.assertEqual(body["model"], "m")
        self.assertEqual(body["temperature"], 0)
        self.assertTrue(body["parallel_tool_calls"])
        self.assertEqual(out["tool_calls"][0]["function"]["arguments"], '{"bytes": 42}')

    def test_plain_text_and_no_tools_field(self):
        _Handler.reply = {"choices": [{"message": {"role": "assistant", "content": "Bonjour"}}]}
        call = openai_compatible(base_url=self.url, api_key="", model="m", timeout=5)
        self.assertEqual(call(messages=[{"role": "user", "content": "x"}])["content"], "Bonjour")
        _, body = _Handler.requests[0]
        self.assertNotIn("tools", body)
        self.assertNotIn("Authorization", _Handler.requests[0][0])

    def test_http_and_schema_errors(self):
        _Handler.status = 500
        _Handler.reply = {"error": "boom"}
        call = openai_compatible(base_url=self.url, model="m", timeout=5)
        with self.assertRaises(AdapterError):
            call(messages=[{"role": "user", "content": "x"}])
        _Handler.status = 200
        _Handler.reply = {"choices": []}
        with self.assertRaises(AdapterError):
            call(messages=[{"role": "user", "content": "x"}])
        _Handler.reply = {"choices": [{"message": {"role": "assistant", "tool_calls": [{"function": {"arguments": 3}}]}}]}
        with self.assertRaises(AdapterError):
            call(messages=[{"role": "user", "content": "x"}], tools=[{}])

    def test_config_validation(self):
        with self.assertRaises(AdapterError):
            openai_compatible(base_url="ftp://x", model="m")
        with self.assertRaises(AdapterError):
            openai_compatible(base_url=self.url, timeout=0)
        with self.assertRaises(AdapterError):
            openai_compatible(base_url=self.url, api_key="k", model=None)

    def test_parse_tool_payload(self):
        s = 'bla {"tool_calls":[{"id":"a","type":"function","function":{"name":"x","arguments":"{}"}}]} fin'
        self.assertEqual(parse_tool_payload(s)[0]["id"], "a")
        self.assertIsNone(parse_tool_payload("pas de json"))
        self.assertIsNone(parse_tool_payload('{"autre":1}'))
        self.assertIsNone(parse_tool_payload('{"tool_calls": [}'))
        nested = '{"tool_calls":[{"id":"a","function":{"name":"x","arguments":"{\\"bytes\\":1}"}}]}'
        self.assertEqual(len(parse_tool_payload(nested)), 1)

    def test_parse_native_tool_calls(self):
        text = ('<tool_call>\n{"name": "memory_fit", "arguments": {"bytes": 1536}}\n</tool_call>\n'
                '<tool_call>{"name": "neuron_status", "arguments": {}}</tool_call>')
        calls = parse_native_tool_calls(text)
        self.assertEqual([c["id"] for c in calls], ["call1", "call2"])
        self.assertEqual(calls[0]["function"]["name"], "memory_fit")
        self.assertEqual(calls[0]["function"]["arguments"], '{"bytes": 1536}')
        self.assertEqual(calls[1]["type"], "function")
        self.assertIsNone(parse_native_tool_calls("Bonjour"))
        self.assertIsNone(parse_native_tool_calls('<tool_call>{"name":"x"}</tool_call>'))
        self.assertIsNone(parse_native_tool_calls('<tool_call>{"name":"x","arguments":3}</tool_call>'))

    def test_template_messages_arguments_to_object(self):
        msgs = [{"role": "assistant", "content": None, "tool_calls": [
            {"id": "a", "type": "function", "function": {"name": "memory_fit", "arguments": '{"bytes": 1}'}}]}]
        out = _template_messages(msgs)
        self.assertEqual(out[0]["tool_calls"][0]["function"]["arguments"], {"bytes": 1})
        self.assertEqual(out[0]["content"], "")


if __name__ == "__main__":
    unittest.main()
