"""Encrypted owner-only runtime vault for LLM API keys and model preferences.

Design invariants:
- Never stores plaintext API keys in SQLite mirrors, logs, audit events, API responses,
  or browser storage.
- Encrypts payloads at rest with HKDF-SHA256 + Fernet (AES-128-CBC + HMAC-SHA256)
  keyed from the server's Owner Bearer Token. Rotating the Owner Token fails closed
  (generation mismatch -> treated as empty, prompting clean re-entry).
- On Cloud Run (Firestore configured), persists in isolated table `llm_provider_vault`
  key `v1` via DurableExecution CAS (survives container restarts & scale-to-zero).
  Locally (no Firestore), persists in `<data_dir>/llm_vault.enc` (mode 0600).
- Non-empty environment variables always take precedence over vault overrides.
- Strict ₹0 budget lock remains enforced: paid/unverified providers stay blocked
  while `free_tier_only=True`.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import httpx
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from lexagent.config import Settings
from lexagent.db import utc_now_iso
from lexagent.durable_execution import DurableExecution, ExecutionDenied
from lexagent.model_router import VERIFIED_FREE_GEMINI_MODELS
from lexagent.security import SecurityError, redact_secrets, validate_outbound_url

VAULT_TABLE = "llm_provider_vault"
VAULT_KEY = "v1"
SUPPORTED_PROVIDERS: tuple[str, ...] = (
    "gemini",
    "openai-compat",
    "deepseek",
    "local-openai",
    "muse-ai",
)
APPROVED_LLM_HOSTS: tuple[str, ...] = (
    "generativelanguage.googleapis.com",
    "api.groq.com",
    "openrouter.ai",
    "api.mistral.ai",
    "api.together.xyz",
    "api.deepseek.com",
    "api.openai.com",
    "api.fireworks.ai",
    "inference.huggingface.co",
    "router.huggingface.co",
    "api.cerebras.ai",
    "api.cohere.com",
)
ALLOWED_PREFERRED_GEMINI: tuple[str, ...] = ("auto",) + VERIFIED_FREE_GEMINI_MODELS


def _clean_secret(raw: str) -> str:
    val = (raw or "").strip()
    if any(ch in val for ch in ("\r", "\n", "\x00", " ", "\t")):
        raise ValueError("API key must not contain spaces or control characters.")
    if len(val) > 400:
        raise ValueError("API key exceeds maximum allowed length.")
    return val


def _hint(secret: str) -> str:
    if not secret:
        return ""
    if len(secret) <= 6:
        return "••••"
    return "••••" + secret[-4:]


def _derive_fernet(owner_secret: str) -> tuple[Fernet, str]:
    raw_key = owner_secret.encode("utf-8")
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"lexagent-llm-vault-v1",
        info=b"fernet-key",
    )
    derived = base64.urlsafe_b64encode(hkdf.derive(raw_key))
    gen = hmac.new(raw_key, b"lexagent-llm-vault:generation:v1", hashlib.sha256).hexdigest()
    return Fernet(derived), gen


def validate_provider_base_url(provider: str, url: str) -> str:
    raw = (url or "").strip().rstrip("/")
    if not raw:
        return ""
    if provider == "local-openai":
        parsed = urlparse(raw)
        if parsed.scheme not in {"http", "https"}:
            raise ValueError("Local LLM URL must start with http:// or https://.")
        if parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("Local LLM URL is restricted to localhost / 127.0.0.1.")
        if parsed.username or parsed.password:
            raise ValueError("Embedded URL credentials are forbidden.")
        return raw
    try:
        # resolve_dns=False here keeps config validation offline-friendly in unit tests;
        # live probes run with resolve_dns=True right before making any HTTPS request.
        return validate_outbound_url(raw, allowed_hosts=APPROVED_LLM_HOSTS, resolve_dns=False)
    except SecurityError as exc:
        raise ValueError(str(exc)) from exc


class LlmVault:
    """Server-side encrypted LLM credential & model preference store."""

    def __init__(self, base_settings: Settings, firestore_sync: Any = None):
        self.base_settings = base_settings
        self.fs_sync = firestore_sync
        self.local_path = Path(base_settings.data_dir) / "llm_vault.enc"
        self._store = DurableExecution(firestore_sync, base_settings) if firestore_sync is not None else None
        self._cache: Dict[str, Any] = self._empty_payload()

    def _empty_payload(self) -> Dict[str, Any]:
        return {
            "version": 1,
            "preferred_gemini_model": "auto",
            "providers": {},
            "updated_at": "",
        }

    def _crypto(self) -> tuple[Optional[Fernet], str]:
        secret = self.base_settings.resolve_owner_token()
        if not secret:
            return None, ""
        return _derive_fernet(secret)

    def _encrypt(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        fernet, gen = self._crypto()
        if fernet is None:
            raise ValueError("Owner token is not configured; cannot encrypt API keys.")
        raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        token = fernet.encrypt(raw).decode("ascii")
        return {
            "version": 1,
            "generation": gen,
            "ciphertext": token,
            "updated_at": payload.get("updated_at") or utc_now_iso(),
        }

    def _decrypt(self, envelope: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        if not isinstance(envelope, dict):
            return self._empty_payload()
        fernet, gen = self._crypto()
        if fernet is None:
            return self._empty_payload()
        env_gen = str(envelope.get("generation", ""))
        if not env_gen or not hmac.compare_digest(env_gen, gen):
            return self._empty_payload()
        ct = envelope.get("ciphertext")
        if not isinstance(ct, str) or not ct:
            return self._empty_payload()
        try:
            data = json.loads(fernet.decrypt(ct.encode("ascii")).decode("utf-8"))
        except (InvalidToken, ValueError, TypeError):
            return self._empty_payload()
        if not isinstance(data, dict) or not isinstance(data.get("providers"), dict):
            return self._empty_payload()
        pref = str(data.get("preferred_gemini_model", "auto"))
        if pref not in ALLOWED_PREFERRED_GEMINI:
            pref = "auto"
        return {
            "version": 1,
            "preferred_gemini_model": pref,
            "providers": data["providers"],
            "updated_at": str(data.get("updated_at", "")),
        }

    def _read_envelope(self) -> tuple[Optional[Dict[str, Any]], Any]:
        if self._store is not None:
            try:
                return self._store._read(VAULT_TABLE, VAULT_KEY, optional=True)
            except ExecutionDenied:
                return None, None
        if not self.local_path.is_file():
            return None, None
        try:
            return json.loads(self.local_path.read_text(encoding="utf-8")), None
        except (OSError, ValueError):
            return None, None

    def _write_envelope(self, envelope: Dict[str, Any], stamp: Any) -> None:
        if self._store is not None:
            self._store._commit([self._store._write(VAULT_TABLE, VAULT_KEY, envelope, stamp)])
            return
        self.local_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.local_path.with_suffix(".enc.tmp")
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(envelope, fh, separators=(",", ":"))
        os.replace(tmp, self.local_path)
        os.chmod(self.local_path, 0o600)

    def load(self) -> Dict[str, Any]:
        env, _ = self._read_envelope()
        self._cache = self._decrypt(env)
        return self._cache

    def save_provider(
        self,
        *,
        provider: str,
        api_key: str = "",
        base_url: str = "",
        model: str = "",
        free_verified: Optional[bool] = None,
        preferred_gemini_model: str = "",
    ) -> Dict[str, Any]:
        if provider not in SUPPORTED_PROVIDERS:
            raise ValueError(f"Unsupported provider '{provider}'.")
        if not self.base_settings.resolve_owner_token():
            raise ValueError("Owner token is not configured; cannot store encrypted API keys.")

        env, stamp = self._read_envelope()
        data = self._decrypt(env)
        providers = dict(data.get("providers") or {})
        existing = dict(providers.get(provider) or {})

        clean_key = _clean_secret(api_key)
        clean_url = validate_provider_base_url(provider, base_url) if base_url.strip() else str(existing.get("base_url", ""))
        clean_model = (model or "").strip()
        if clean_model and not re.fullmatch(r"[A-Za-z0-9._:/-]{1,120}", clean_model):
            raise ValueError("Model ID contains invalid characters.")

        if provider == "gemini":
            if clean_key:
                existing["api_key"] = clean_key
            elif not existing.get("api_key") and not self.base_settings.gemini_api_key:
                raise ValueError("Please enter a Gemini API key.")
            if preferred_gemini_model:
                pref = preferred_gemini_model.strip()
                if pref not in ALLOWED_PREFERRED_GEMINI:
                    raise ValueError("Unsupported Gemini model selection. Paid models are blocked on ₹0 tier.")
                data["preferred_gemini_model"] = pref
        elif provider == "openai-compat":
            if clean_key:
                existing["api_key"] = clean_key
            if clean_url:
                existing["base_url"] = clean_url
            if clean_model:
                existing["model"] = clean_model
            if free_verified is not None:
                existing["free_verified"] = bool(free_verified)
            if not (existing.get("api_key") and existing.get("base_url") and existing.get("model")):
                raise ValueError("OpenAI-compatible setup requires HTTPS Base URL, Model ID, and API key.")
        elif provider == "deepseek":
            if clean_key:
                existing["api_key"] = clean_key
            if clean_url:
                existing["base_url"] = clean_url
            if not existing.get("api_key"):
                raise ValueError("Please enter a DeepSeek API key.")
        elif provider == "local-openai":
            if clean_url:
                existing["base_url"] = clean_url
            if clean_model:
                existing["model"] = clean_model
            if not (existing.get("base_url") and existing.get("model")):
                raise ValueError("Local server setup requires localhost URL and Model ID.")
        elif provider == "muse-ai":
            if clean_key:
                existing["api_key"] = clean_key
            if clean_url:
                existing["base_url"] = clean_url
            if free_verified is not None:
                existing["free_verified"] = bool(free_verified)
            if not (existing.get("api_key") and existing.get("base_url")):
                raise ValueError("Muse AI setup requires HTTPS Base URL and API key.")

        now = utc_now_iso()
        existing["updated_at"] = now
        providers[provider] = existing
        data["providers"] = providers
        data["updated_at"] = now

        encrypted = self._encrypt(data)
        self._write_envelope(encrypted, stamp)
        self._cache = data
        return {
            "provider": provider,
            "key_hint": _hint(str(existing.get("api_key", ""))),
            "preferred_gemini_model": data["preferred_gemini_model"],
            "updated_at": now,
        }

    def delete_provider(self, provider: str) -> Dict[str, Any]:
        if provider not in SUPPORTED_PROVIDERS:
            raise ValueError(f"Unsupported provider '{provider}'.")
        env, stamp = self._read_envelope()
        data = self._decrypt(env)
        providers = dict(data.get("providers") or {})
        removed = providers.pop(provider, None) is not None
        now = utc_now_iso()
        data["providers"] = providers
        data["updated_at"] = now
        encrypted = self._encrypt(data)
        self._write_envelope(encrypted, stamp)
        self._cache = data
        return {"provider": provider, "removed": removed, "updated_at": now}

    def resolve_settings(self) -> Settings:
        """Return effective immutable Settings copy without overwriting non-empty env vars."""
        data = self._cache
        providers = data.get("providers") or {}
        updates: Dict[str, Any] = {}

        gem = providers.get("gemini") or {}
        if not self.base_settings.gemini_api_key and gem.get("api_key"):
            updates["gemini_api_key"] = str(gem["api_key"])

        ds = providers.get("deepseek") or {}
        if not self.base_settings.deepseek_api_key and ds.get("api_key"):
            updates["deepseek_api_key"] = str(ds["api_key"])
        if ds.get("base_url") and self.base_settings.deepseek_base_url == "https://api.deepseek.com/v1":
            updates["deepseek_base_url"] = str(ds["base_url"])

        oc = providers.get("openai-compat") or {}
        if not self.base_settings.openai_compat_api_key and oc.get("api_key"):
            updates["openai_compat_api_key"] = str(oc["api_key"])
        if not self.base_settings.openai_compat_base_url and oc.get("base_url"):
            updates["openai_compat_base_url"] = str(oc["base_url"])
        if not self.base_settings.openai_compat_model and oc.get("model"):
            updates["openai_compat_model"] = str(oc["model"])
        if not self.base_settings.openai_compat_free_verified and oc.get("free_verified") is True:
            updates["openai_compat_free_verified"] = True

        loc = providers.get("local-openai") or {}
        if not self.base_settings.local_llm_base_url and loc.get("base_url"):
            updates["local_llm_base_url"] = str(loc["base_url"])
        if not self.base_settings.local_llm_model and loc.get("model"):
            updates["local_llm_model"] = str(loc["model"])

        mu = providers.get("muse-ai") or {}
        if not self.base_settings.muse_ai_api_key and mu.get("api_key"):
            updates["muse_ai_api_key"] = str(mu["api_key"])
        if not self.base_settings.muse_ai_base_url and mu.get("base_url"):
            updates["muse_ai_base_url"] = str(mu["base_url"])
        if not self.base_settings.muse_ai_free_verified and mu.get("free_verified") is True:
            updates["muse_ai_free_verified"] = True

        return replace(self.base_settings, **updates) if updates else self.base_settings

    @property
    def preferred_gemini_model(self) -> str:
        pref = str(self._cache.get("preferred_gemini_model", "auto"))
        return pref if pref in ALLOWED_PREFERRED_GEMINI else "auto"

    def masked_view(self) -> Dict[str, Any]:
        """Never includes raw API keys — returns hints and non-secret metadata only."""
        eff = self.resolve_settings()
        pv = self._cache.get("providers") or {}
        items: List[Dict[str, Any]] = []

        def add_item(pid: str, name: str, env_key: str, vault_entry: Dict[str, Any], tier_note: str,
                     base_url: str = "", model: str = "", free_verified: bool = False, paid_blocked: bool = False):
            vkey = str(vault_entry.get("api_key", ""))
            source = "env" if env_key else ("vault" if (vkey or (pid == "local-openai" and vault_entry.get("base_url"))) else "none")
            hint = _hint(env_key or vkey)
            configured = source != "none"
            if paid_blocked and eff.free_tier_only:
                status = "blocked_by_zero_budget"
            elif not configured:
                status = "not_configured"
            elif pid in {"openai-compat", "muse-ai"} and not free_verified:
                status = "unverified_free_tier"
            else:
                status = "ready"
            items.append({
                "id": pid,
                "name": name,
                "configured": configured,
                "source": source,
                "key_hint": hint,
                "base_url": base_url,
                "model": model,
                "free_verified": free_verified,
                "status": status,
                "updated_at": str(vault_entry.get("updated_at", "")),
                "note": tier_note,
            })

        add_item(
            "gemini",
            "Google Gemini (AI Studio Free Tier)",
            self.base_settings.gemini_api_key,
            pv.get("gemini") or {},
            "Unlocks gemini-4-hydrogen, gemini-3.8-flash, and gemini-3.5-flash-lite. Paid models stay blocked on ₹0 tier.",
            model=self.preferred_gemini_model,
            free_verified=True,
        )
        add_item(
            "openai-compat",
            "OpenAI-Compatible (Groq / OpenRouter Free / Mistral / Custom)",
            self.base_settings.openai_compat_api_key,
            pv.get("openai-compat") or {},
            "Requires HTTPS allowlisted host + explicit free-tier verification checkbox under ₹0 guard.",
            base_url=eff.openai_compat_base_url,
            model=eff.openai_compat_model,
            free_verified=bool(eff.openai_compat_free_verified),
        )
        add_item(
            "deepseek",
            "DeepSeek API",
            self.base_settings.deepseek_api_key,
            pv.get("deepseek") or {},
            "DeepSeek API requires paid credit — saved securely, kept blocked while FREE_TIER_ONLY=true.",
            base_url=eff.deepseek_base_url,
            model="deepseek-chat",
            paid_blocked=True,
        )
        add_item(
            "local-openai",
            "Local Ollama / LM Studio",
            self.base_settings.local_llm_base_url,
            pv.get("local-openai") or {},
            "Zero cloud cost on your own computer; localhost is unreachable from Cloud Run.",
            base_url=eff.local_llm_base_url,
            model=eff.local_llm_model,
            free_verified=True,
        )
        add_item(
            "muse-ai",
            "Muse AI (Custom HTTPS API)",
            self.base_settings.muse_ai_api_key,
            pv.get("muse-ai") or {},
            "Only usable if you have an authorized HTTPS endpoint on the allowlist.",
            base_url=eff.muse_ai_base_url,
            free_verified=bool(eff.muse_ai_free_verified),
        )

        return {
            "storage": "firestore_encrypted" if self._store is not None else "local_encrypted_file",
            "free_tier_only": eff.free_tier_only,
            "preferred_gemini_model": self.preferred_gemini_model,
            "allowed_gemini_models": list(ALLOWED_PREFERRED_GEMINI),
            "approved_llm_hosts": list(APPROVED_LLM_HOSTS),
            "providers": items,
        }

    def probe_provider(self, provider: str, *, http_client: Optional[httpx.Client] = None) -> Dict[str, Any]:
        """Read-only, zero-token-cost metadata check (TLS verified, SSRF guarded)."""
        if provider not in SUPPORTED_PROVIDERS:
            raise ValueError(f"Unsupported provider '{provider}'.")
        eff = self.resolve_settings()
        close_client = http_client is None
        client = http_client or httpx.Client(timeout=15.0, verify=True, follow_redirects=False)
        try:
            if provider == "gemini":
                key = eff.gemini_api_key
                if not key:
                    return {"ok": False, "provider": provider, "error": "Gemini API key is not configured yet."}
                resp = client.get(
                    "https://generativelanguage.googleapis.com/v1beta/models",
                    headers={"x-goog-api-key": key},
                )
                if resp.status_code != 200:
                    return {
                        "ok": False,
                        "provider": provider,
                        "status_code": resp.status_code,
                        "error": f"Gemini rejected key/request (HTTP {resp.status_code}). Check key validity in Google AI Studio.",
                    }
                data = resp.json()
                free_eligible: List[str] = []
                for m in data.get("models", []) or []:
                    mid = str(m.get("name", "")).removeprefix("models/")
                    methods = m.get("supportedGenerationMethods", []) or []
                    if mid in VERIFIED_FREE_GEMINI_MODELS and "generateContent" in methods:
                        free_eligible.append(mid)
                ordered = [mid for mid in VERIFIED_FREE_GEMINI_MODELS if mid in free_eligible]
                return {
                    "ok": len(ordered) > 0,
                    "provider": provider,
                    "status_code": 200,
                    "total_models": len(data.get("models", []) or []),
                    "free_eligible": ordered,
                    "message": (
                        f"Verified! {len(ordered)} free-tier Gemini model(s) ready: {', '.join(ordered)}"
                        if ordered
                        else "Key connected, but no verified ₹0 Gemini models were returned."
                    ),
                }

            if provider == "openai-compat":
                if not (eff.openai_compat_base_url and eff.openai_compat_api_key):
                    return {"ok": False, "provider": provider, "error": "Base URL and API key required."}
                safe_url = validate_outbound_url(eff.openai_compat_base_url, allowed_hosts=APPROVED_LLM_HOSTS, resolve_dns=True)
                resp = client.get(safe_url.rstrip("/") + "/models", headers={"Authorization": f"Bearer {eff.openai_compat_api_key}"})
                return {
                    "ok": resp.status_code == 200,
                    "provider": provider,
                    "status_code": resp.status_code,
                    "message": (
                        "Endpoint reachable & key accepted."
                        if resp.status_code == 200
                        else f"Endpoint returned HTTP {resp.status_code}."
                    ),
                }

            if provider == "deepseek":
                if not eff.deepseek_api_key:
                    return {"ok": False, "provider": provider, "error": "DeepSeek API key not configured."}
                return {
                    "ok": False,
                    "provider": provider,
                    "error": "DeepSeek API requires paid credit — kept blocked while FREE_TIER_ONLY=true.",
                }

            if provider == "local-openai":
                if not eff.local_llm_base_url:
                    return {"ok": False, "provider": provider, "error": "Local LLM URL not configured."}
                safe_url = validate_provider_base_url("local-openai", eff.local_llm_base_url)
                resp = client.get(safe_url.rstrip("/") + "/models")
                return {
                    "ok": resp.status_code == 200,
                    "provider": provider,
                    "status_code": resp.status_code,
                    "message": "Local server reachable." if resp.status_code == 200 else f"HTTP {resp.status_code}",
                }

            if provider == "muse-ai":
                if not (eff.muse_ai_base_url and eff.muse_ai_api_key):
                    return {"ok": False, "provider": provider, "error": "Muse AI HTTPS Base URL and key required."}
                safe_url = validate_outbound_url(eff.muse_ai_base_url, allowed_hosts=APPROVED_LLM_HOSTS, resolve_dns=True)
                resp = client.get(safe_url.rstrip("/") + "/models", headers={"Authorization": f"Bearer {eff.muse_ai_api_key}"})
                return {
                    "ok": resp.status_code == 200,
                    "provider": provider,
                    "status_code": resp.status_code,
                    "message": "Endpoint reachable." if resp.status_code == 200 else f"HTTP {resp.status_code}",
                }
        except (SecurityError, ValueError) as exc:
            return {"ok": False, "provider": provider, "error": redact_secrets(str(exc))}
        except Exception as exc:
            return {"ok": False, "provider": provider, "error": redact_secrets(str(exc))[:200]}
        finally:
            if close_client:
                client.close()
        return {"ok": False, "provider": provider, "error": "Unsupported provider."}
