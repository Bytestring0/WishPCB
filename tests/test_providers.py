"""Local protocol fixtures. These tests do not count as live vendor evaluations."""
import json
import os
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from wishpcb import model, providers


class ProviderTests(unittest.TestCase):
    def route(self, name, **other):
        env = dict(WISH_PROVIDER=name, WISH_MODEL="fixture", WISH_API_KEY="test-secret")
        with patch.dict(os.environ, {**env, **other}, clear=True):
            req, meta = providers.request_for("愿望", "规范", {"type": "object"})
        self.assertNotIn("test-secret", str(meta) + str(req.data) + req.full_url)
        return req, json.loads(req.data), meta["protocol"]

    def test_bearer(self):
        for name, host in (("openai","api.openai.com"), ("deepseek","api.deepseek.com"),
                           ("qwen","dashscope.aliyuncs.com"), ("openrouter","openrouter.ai")):
            with self.subTest(name=name):
                req, body, protocol = self.route(name, WISH_BASE_URL="https://dashscope.aliyuncs.com/v1")
                self.assertEqual(req.host, host)
                self.assertTrue(req.full_url.endswith("/chat/completions"))
                self.assertEqual(req.get_header("Authorization"), "Bearer test-secret")
                self.assertEqual(body["messages"][1]["content"], "愿望")
                self.assertEqual(providers.parse({"choices":[{"message":{"content":"{}"}}]}, protocol), "{}")

    def test_messages(self):
        req, body, protocol = self.route("anthropic")
        self.assertEqual(req.get_header("X-api-key"), "test-secret")
        self.assertEqual(body["system"], "规范")
        self.assertEqual(body["messages"], [{"role":"user","content":"愿望"}])
        blocks = [{"type":"thinking"}, {"type":"text","text":"{}"}]
        self.assertEqual(providers.parse({"content":blocks}, protocol), "{}")

    def test_gemini(self):
        req, body, protocol = self.route("gemini")
        self.assertEqual(req.get_header("X-goog-api-key"), "test-secret")
        self.assertTrue(req.full_url.endswith("/models/fixture:generateContent"))
        self.assertEqual(body["contents"][0]["parts"][0]["text"], "愿望")
        parts = [{"thought": True,"text":"internal"}, {"text":"{}"}]
        result = {"candidates":[{"content":{"parts":parts}}]}
        self.assertEqual(providers.parse(result, protocol), "{}")

    def test_local(self):
        for name in ("ollama", "lmstudio"):
            req, body, protocol = self.route(name)
            self.assertNotIn("test-secret", str(req.headers))
            self.assertTrue(req.host.startswith("127.0.0.1:"))
            if name == "ollama":
                self.assertFalse(body["stream"])
                self.assertEqual(providers.parse({"done":True,"message":{"content":"{}"}},protocol), "{}")
            else:
                self.assertEqual(body["response_format"]["type"],"json_schema")

    def test_invalid_configuration(self):
        for base in ("http://remote.test","https://user@remote.test","https://local.test/?key=a"):
            with self.assertRaises(ValueError):
                self.route("compatible", WISH_BASE_URL=base)
        with self.assertRaises(ValueError):
            self.route("qwen", WISH_BASE_URL="https://example.org")
        with self.assertRaises(ValueError):
            self.route("unknown")

    @patch("wishpcb.providers.build_opener")
    def test_transport_errors_redacted(self, opener):
        opener.return_value.open.side_effect = HTTPError("url", 401, "secret", {}, None)
        with patch.dict(os.environ,WISH_MODEL="test",WISH_PROVIDER="lmstudio"):
            with self.assertRaisesRegex(ValueError,"HTTP 401") as err:
                model.extract_width("hello")
        self.assertNotIn("secret", str(err.exception))
        self.assertIsNone(providers.NoRedirect().redirect_request())

    @patch("wishpcb.model._chat", return_value=('{"net":"MID","width":"16mil"}', {}))
    def test_no_substring_or_scope_inference(self, _):
        for text in ("把 MID_A 整网加宽到 16mil","调整 MID 的一段到 16mil"):
            with self.assertRaises(ValueError):
                model.extract_width(text)
