"""Offline regressions for the protected Gemini metadata check.

All credentials and responses are synthetic. No external sockets or inference.
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import ssl
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "phase1_metadata_runner", ROOT / "scripts/phase1-wif-runner.py"
)
assert spec and spec.loader
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)

# Deliberately fake, not usable credentials.
FAKE_KEY = "AQ.synthetic-test-credential-not-a-key"
FAKE_WIF = "synthetic-wif-token"
PARENT = "projects/287835767854/locations/global"
RESOURCE = PARENT + "/keys/test-rotated-key"
ENV = {
    "LEXAGENT_CONFIRMED_FREE_PROJECT_NUMBER": "287835767854",
    "LEXAGENT_SMOKE_MODEL": runner.PINNED_MODEL,
    "LEXAGENT_FREE_TIER_ONLY": "true",
    "GEMINI_API_KEY": FAKE_KEY,
    "LEXAGENT_SMOKE_READONLY_ACCESS_TOKEN": FAKE_WIF,
    "EXPECTED_SHA": "a" * 40,
    "GITHUB_SHA": "a" * 40,
}
REAL_OPENER_FACTORY = runner._make_no_redirect_opener
GOOD = {
    "name": f"models/{runner.PINNED_MODEL}",
    "version": "3.5-flash-lite-07-2026",
    "supportedGenerationMethods": ["generateContent", "countTokens"],
}


class FakeResponse(io.BytesIO):
    status = 200
    headers = {}


class MetadataAuthTests(unittest.TestCase):
    def setUp(self):
        self.urls = []
        self.network = patch.object(runner, "_make_no_redirect_opener",
                                    side_effect=AssertionError("unexpected real network"))
        self.network.start()
        self.addCleanup(self.network.stop)

    def gate(self, url, params):
        self.urls.append(url)
        if url == "https://apikeys.googleapis.com/v2/keys:lookupKey":
            self.assertEqual(params, {"keyString": self.env["GEMINI_API_KEY"]})
            return {"parent": PARENT, "name": RESOURCE}
        self.assertEqual(url, "https://cloudbilling.googleapis.com/v1/projects/287835767854/billingInfo")
        self.assertIsNone(params)
        return {"billingEnabled": False, "billingAccountName": ""}

    def preflight(self, model_get, env=None, google_get=None):
        self.env = ENV.copy() if env is None else env
        result = runner.run_preflight(self.env, google_get=google_get or self.gate,
                                      model_get=model_get)
        self.assertEqual(result["generation_requests_attempted"], 0)
        self.assertEqual(result["tokens_used"], 0)
        serialized = json.dumps(result)
        self.assertNotIn(FAKE_KEY, serialized)
        self.assertNotIn(FAKE_WIF, serialized)
        self.assertNotIn(RESOURCE, serialized)
        return result

    def test_auth_and_legacy_key_use_same_pinned_get_header(self):
        for key in (FAKE_KEY, "synthetic-standard-key"):
            with self.subTest(key_type="synthetic"):
                calls = []
                class Opener:
                    def open(self, req, timeout):
                        calls.append(req)
                        self_case.assertEqual(timeout, 20)
                        return FakeResponse(json.dumps(GOOD).encode())
                self_case = self
                with patch.object(runner, "_make_no_redirect_opener", return_value=Opener()):
                    result = self.preflight(runner._default_model_get, ENV | {"GEMINI_API_KEY": key})
                self.assertTrue(result["ok"])
                self.assertEqual(len(calls), 1)
                req = calls[0]
                self.assertEqual(req.full_url, runner.MODEL_METADATA_URL)
                self.assertEqual(req.get_method(), "GET")
                headers = {k.lower(): v for k, v in req.header_items()}
                self.assertEqual(headers["x-goog-api-key"], key)
                self.assertNotIn("authorization", headers)
                self.assertIsNone(req.data)
                self.assertNotIn(key, req.full_url)

    def test_no_redirect_no_proxy_configuration(self):
        # Verify actual urllib construction without opening anything.
        with patch.object(runner, "_make_no_redirect_opener", wraps=REAL_OPENER_FACTORY):
            opener = runner._make_no_redirect_opener()
        self.assertFalse(any(isinstance(h, ProxyHandler) and h.proxies for h in opener.handlers))
        redirects = [h for h in opener.handlers if isinstance(h, HTTPRedirectHandler)]
        self.assertEqual(len(redirects), 1)
        self.assertIsNone(redirects[0].redirect_request(None, None, 302, "", {}, "https://example.invalid"))

    def test_rotation_identity_digest_and_success(self):
        out = self.preflight(lambda key: GOOD)
        self.assertTrue(out["ok"])
        self.assertTrue(out["key_parent_verified"])
        self.assertFalse(out["billing_enabled"])
        self.assertEqual(out["key_resource_name_sha256"], hashlib.sha256(RESOURCE.encode()).hexdigest())
        self.assertEqual(out["model_version"], GOOD["version"])
        self.assertEqual(len(self.urls), 2)

    def test_http_categories_and_safe_errorinfo(self):
        for status, category in ((400, "bad_request"), (401, "unauthenticated"),
                                 (403, "permission_denied"), (404, "model_not_found"),
                                 (429, "quota_or_rate_limit"), (503, "provider_unavailable"),
                                 (302, "redirect_blocked")):
            with self.subTest(status=status):
                calls = []
                def denied(key):
                    calls.append(key)
                    error = {"error": {"status": "UNAUTHENTICATED", "message": FAKE_KEY,
                               "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo",
                                            "reason": "API_KEY_INVALID",
                                            "metadata": {"secret": FAKE_WIF}}]}}
                    raise HTTPError("https://example.invalid/?secret=" + FAKE_KEY, status,
                                    FAKE_WIF, {}, io.BytesIO(json.dumps(error).encode()))
                out = self.preflight(denied)
                self.assertFalse(out["ok"])
                self.assertEqual(out["status"], "blocked_model_metadata_check")
                self.assertEqual(out["metadata_error"], {"category": category, "http_status": status,
                                 "google_status": "UNAUTHENTICATED", "google_reason": "API_KEY_INVALID"})
                self.assertTrue(out["key_parent_verified"])
                self.assertEqual(calls, [FAKE_KEY])

    def test_unknown_provider_strings_and_oversized_body_not_copied(self):
        for payload in (json.dumps({"error": {"status": FAKE_KEY, "details": [
                {"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": FAKE_WIF}
            ]}}).encode(), b"x" * (runner._METADATA_MAX_BYTES + 1), b"not-json"):
            def denied(key):
                raise HTTPError(runner.MODEL_METADATA_URL, 403, FAKE_KEY, {}, io.BytesIO(payload))
            self.assertEqual(self.preflight(denied)["metadata_error"],
                             {"category": "permission_denied", "http_status": 403})

    def test_transport_and_parse_errors(self):
        for exc, category in ((URLError(ssl.SSLError(FAKE_KEY)), "tls_error"),
                              (URLError(FAKE_KEY), "transport_error"),
                              (TimeoutError(FAKE_KEY), "timeout"),
                              (ValueError(FAKE_KEY), "unknown_metadata_error")):
            def denied(_):
                raise exc
            self.assertEqual(self.preflight(denied)["metadata_error"], {"category": category})

    def test_bad_metadata_shapes_fail_closed(self):
        for info in (None, [], {"supportedGenerationMethods": "generateContent"},
                     {"supportedGenerationMethods": [{"method": "generateContent"}]}):
            self.assertEqual(self.preflight(lambda _: info)["metadata_error"],
                             {"category": "invalid_metadata_response"})

    def test_wrong_model_or_missing_generate_content_fails_closed(self):
        for info in (GOOD | {"name": "models/unapproved"}, GOOD | {"supportedGenerationMethods": ["countTokens"]}):
            self.assertEqual(self.preflight(lambda _: info)["status"], "blocked_model_unavailable")

    def test_success_metadata_cannot_echo_credentials(self):
        out = self.preflight(lambda _: GOOD | {"version": FAKE_WIF,
                                                "supportedGenerationMethods": ["generateContent", FAKE_KEY, FAKE_WIF]})
        self.assertTrue(out["ok"])
        self.assertIsNone(out["model_version"])
        self.assertEqual(out["supported_generation_methods"], ["generateContent"])

    def test_input_whitespace_or_wrong_security_config_blocks_before_lookup(self):
        for change in ({"GEMINI_API_KEY": " " + FAKE_KEY}, {"GEMINI_API_KEY": FAKE_KEY + "\n"},
                       {"GEMINI_API_KEY": FAKE_KEY + "\u200b"},
                       {"LEXAGENT_FREE_TIER_ONLY": "false"},
                       {"LEXAGENT_SMOKE_MODEL": "unapproved"},
                       {"GITHUB_SHA": "b" * 40}):
            out = self.preflight(lambda _: self.fail("model requested"), ENV | change,
                                 google_get=lambda *_: self.fail("WIF lookup requested"))
            self.assertEqual(out["status"], "blocked_preflight_inputs")

    def test_wrong_binding_purged_and_billing_enabled_never_request_metadata(self):
        for lookup in ({"parent": "projects/123/locations/global", "name": RESOURCE},
                       {"parent": PARENT, "name": ""},
                       {"parent": PARENT, "name": PARENT + "/keys/"},
                       {"parent": PARENT, "name": PARENT + "/keys/a/keys/b"}):
            out = self.preflight(lambda _: self.fail("model requested"),
                                 google_get=lambda *_: lookup)
            self.assertEqual(out["status"], "blocked_key_or_billing_verification")
        for bill in ({"billingEnabled": True, "billingAccountName": ""},
                     {"billingEnabled": False, "billingAccountName": "billingAccounts/example"},
                     {"billingEnabled": None}):
            def gate(url, params):
                return bill if "billingInfo" in url else self.gate(url, params)
            out = self.preflight(lambda _: self.fail("model requested"), google_get=gate)
            self.assertEqual(out["status"], "blocked_key_or_billing_verification")

    def test_no_alternate_credential_or_paid_endpoint(self):
        for change in ({"GOOGLE_API_KEY": "synthetic-alt"}, {"GOOGLE_GENAI_USE_VERTEXAI": "true"},
                       {"GOOGLE_GEMINI_BASE_URL": "https://example.invalid"},
                       {"GOOGLE_VERTEX_BASE_URL": "https://example.invalid"}):
            out = self.preflight(lambda _: self.fail("model requested"), ENV | change,
                                 google_get=lambda *_: self.fail("WIF lookup requested"))
            self.assertEqual(out["status"], "blocked_key_or_billing_verification")

    def test_oversized_success_response_blocked(self):
        class Opener:
            def open(self, req, timeout):
                return FakeResponse(b"x" * (runner._METADATA_MAX_BYTES + 1))
        with patch.object(runner, "_make_no_redirect_opener", return_value=Opener()):
            out = self.preflight(runner._default_model_get)
        self.assertEqual(out["metadata_error"], {"category": "invalid_metadata_response"})

    def test_existing_free_gate_boolean_contract(self):
        self.env = ENV
        self.assertIs(runner._load_free_gate().verify(ENV, self.gate), True)


if __name__ == "__main__":
    unittest.main()
