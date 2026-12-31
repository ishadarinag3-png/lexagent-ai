"""Security, encryption, SSRF, ₹0 budget, and API tests for lexagent.llm_vault."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from unittest.mock import MagicMock

import httpx
import pytest
from fastapi.testclient import TestClient

from lexagent.api import create_app
from lexagent.config import Settings
from lexagent.llm_vault import LlmVault


def _settings(tmp_path: Path, owner_token: str = "owner-tok-super-secret-123456", **extra) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        owner_token=owner_token,
        allow_preview=False,
        free_tier_only=True,
        trust_proxy=False,
        **extra,
    )


def test_local_vault_encrypts_at_rest_and_never_leaks_raw_key(tmp_path: Path):
    raw_key = "AIzaSyTESTKEY-DO-NOT-LEAK-9876"
    s = _settings(tmp_path)
    vault = LlmVault(s)
    saved = vault.save_provider(provider="gemini", api_key=raw_key, preferred_gemini_model="gemini-3.8-flash")
    assert saved["key_hint"] == "••••9876"
    assert saved["preferred_gemini_model"] == "gemini-3.8-flash"

    # Ciphertext file must be mode 0600 and must NOT contain raw key
    assert vault.local_path.is_file()
    mode = stat.S_IMODE(os.stat(vault.local_path).st_mode)
    assert mode == 0o600
    raw_bytes = vault.local_path.read_text(encoding="utf-8")
    assert raw_key not in raw_bytes

    # Masked view never returns raw key
    masked = vault.masked_view()
    assert raw_key not in json.dumps(masked)
    gem = next(p for p in masked["providers"] if p["id"] == "gemini")
    assert gem["configured"] is True
    assert gem["source"] == "vault"
    assert gem["status"] == "ready"
    assert gem["key_hint"] == "••••9876"

    # Reload into a fresh instance simulates restart
    vault2 = LlmVault(s)
    vault2.load()
    eff = vault2.resolve_settings()
    assert eff.gemini_api_key == raw_key
    assert vault2.preferred_gemini_model == "gemini-3.8-flash"

    # Rotating owner token fails closed (cannot decrypt old vault)
    s_rotated = _settings(tmp_path, owner_token="different-owner-tok-abcdef-9999")
    vault3 = LlmVault(s_rotated)
    vault3.load()
    assert vault3.resolve_settings().gemini_api_key == ""


def test_env_var_takes_precedence_and_delete_preserves_env(tmp_path: Path):
    s = _settings(tmp_path, gemini_api_key="AIzaENVKEY-PRIMARY-1111")
    vault = LlmVault(s)
    vault.save_provider(provider="gemini", api_key="AIzaVAULTKEY-SECONDARY-2222")
    assert vault.resolve_settings().gemini_api_key == "AIzaENVKEY-PRIMARY-1111"
    gem = next(p for p in vault.masked_view()["providers"] if p["id"] == "gemini")
    assert gem["source"] == "env"
    vault.delete_provider("gemini")
    assert vault.resolve_settings().gemini_api_key == "AIzaENVKEY-PRIMARY-1111"


def test_ssrf_and_paid_tier_guards(tmp_path: Path):
    s = _settings(tmp_path)
    vault = LlmVault(s)

    # Reject non-HTTPS, metadata IP, unknown host, localhost on openai-compat
    for bad_url in (
        "http://api.groq.com/openai/v1",
        "https://169.254.169.254/latest/meta-data",
        "https://evil.example.com/v1",
        "https://localhost:8000/v1",
    ):
        with pytest.raises(ValueError):
            vault.save_provider(
                provider="openai-compat",
                base_url=bad_url,
                model="llama-3.3-70b-versatile",
                api_key="gsk_test_1234567890",
                free_verified=True,
            )

    # Valid allowlisted HTTPS host accepted, unverified stays unverified
    vault.save_provider(
        provider="openai-compat",
        base_url="https://api.groq.com/openai/v1",
        model="llama-3.3-70b-versatile",
        api_key="gsk_test_1234567890",
        free_verified=False,
    )
    oc = next(p for p in vault.masked_view()["providers"] if p["id"] == "openai-compat")
    assert oc["status"] == "unverified_free_tier"

    # Explicit free_verified=True unlocks ready status
    vault.save_provider(provider="openai-compat", free_verified=True)
    oc2 = next(p for p in vault.masked_view()["providers"] if p["id"] == "openai-compat")
    assert oc2["status"] == "ready"

    # DeepSeek saved encrypted but stays blocked under ₹0 guard
    vault.save_provider(provider="deepseek", api_key="sk-ds-test-5555")
    ds = next(p for p in vault.masked_view()["providers"] if p["id"] == "deepseek")
    assert ds["status"] == "blocked_by_zero_budget"

    # Paid Gemini model rejected as preferred model
    with pytest.raises(ValueError):
        vault.save_provider(provider="gemini", api_key="AIzaKey-123456", preferred_gemini_model="gemini-4-neon")


def test_probe_gemini_excludes_paid_models(tmp_path: Path):
    s = _settings(tmp_path)
    vault = LlmVault(s)
    vault.save_provider(provider="gemini", api_key="AIzaProbeKey-7777")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("x-goog-api-key") == "AIzaProbeKey-7777"
        return httpx.Response(
            200,
            json={
                "models": [
                    {"name": "models/gemini-4-hydrogen", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-4-neon", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = vault.probe_provider("gemini", http_client=client)
    assert res["ok"] is True
    assert res["free_eligible"] == ["gemini-4-hydrogen", "gemini-3.5-flash-lite"]
    assert "gemini-4-neon" not in res["free_eligible"]


def test_api_models_setup_auth_csrf_and_router_refresh(tmp_path: Path):
    tok = "owner-api-tok-xyz-1234567890"
    s = _settings(tmp_path, owner_token=tok)
    app = create_app(s)
    client = TestClient(app)

    # Unauthenticated blocked
    assert client.get("/api/models/setup").status_code == 401
    assert client.post("/api/models/setup", json={"provider": "gemini", "api_key": "AIzaBad"}).status_code == 401
    assert client.delete("/api/models/setup/gemini").status_code == 401
    assert client.post("/api/models/test/gemini").status_code == 401

    hdr = {"Authorization": f"Bearer {tok}"}
    raw_key = "AIzaApiSaveKey-SECRET-4321"
    resp = client.post(
        "/api/models/setup",
        headers=hdr,
        json={"provider": "gemini", "api_key": raw_key, "preferred_gemini_model": "gemini-3.5-flash-lite"},
    )
    assert resp.status_code == 200
    assert resp.headers.get("cache-control") == "no-store"
    body = resp.json()
    assert body["ok"] is True
    assert raw_key not in json.dumps(body)
    assert body["preferred_gemini_model"] == "gemini-3.5-flash-lite"

    # GET /api/models immediately reflects the hydrated key and preferred model order
    models_resp = client.get("/api/models", headers=hdr)
    assert models_resp.status_code == 200
    mdata = models_resp.json()
    assert mdata["preferred_gemini_model"] == "gemini-3.5-flash-lite"
    gem_entries = [p for p in mdata["providers"] if p["id"].startswith("gemini-") and p["id"] != "gemini-neon-paid"]
    assert all(p["status"] == "ready" for p in gem_entries)
    cands = app.state.rt["router"]._select_candidates("complex")
    assert cands[0].model == "gemini-3.5-flash-lite"

    # DELETE clears key from vault and router reverts to not_configured
    del_resp = client.delete("/api/models/setup/gemini", headers=hdr)
    assert del_resp.status_code == 200
    assert del_resp.headers.get("cache-control") == "no-store"
    assert app.state.rt["router"].is_configured("gemini-hydrogen") is False


def test_firestore_vault_cas_roundtrip(tmp_path: Path):
    store = {}

    class FakeSync:
        base_url = "https://firestore.googleapis.com/v1/projects/p/databases/d/documents"
        def collection_name(self, t):
            return f"lex_{t}"
        def _doc_path(self, t, k):
            return f"projects/p/databases/d/documents/lex_{t}/{k}"
        def _headers(self):
            return {"Authorization": "Bearer fake"}
        @property
        def _client(self):
            return self
        def get(self, url, headers=None):
            r = MagicMock()
            if url not in store:
                r.status_code = 404
                r.headers = {}
                return r
            r.status_code = 200
            r.headers = {}
            r.raise_for_status = lambda: None
            r.json.return_value = store[url]
            return r
        def post(self, url, headers=None, json=None):
            w = json["writes"][0]
            name = w["update"]["name"]
            full = f"https://firestore.googleapis.com/v1/{name}"
            store[full] = {"fields": w["update"]["fields"], "updateTime": "2026-12-31T03:00:00Z"}
            r = MagicMock()
            r.status_code = 200
            r.headers = {}
            r.raise_for_status = lambda: None
            r.json.return_value = {"commitTime": "2026-12-31T03:00:00Z", "writeResults": [{}]}
            return r

    s = _settings(tmp_path)
    fs = FakeSync()
    v1 = LlmVault(s, fs)
    v1.save_provider(provider="gemini", api_key="AIzaFsVault-9999")
    # Ensure Firestore document holds ciphertext only, never raw key
    assert "AIzaFsVault-9999" not in json.dumps(store)

    v2 = LlmVault(s, fs)
    v2.load()
    assert v2.resolve_settings().gemini_api_key == "AIzaFsVault-9999"
    assert v2.masked_view()["storage"] == "firestore_encrypted"
