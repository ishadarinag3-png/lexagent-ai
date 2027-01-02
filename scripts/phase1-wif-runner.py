"""Protected Phase 1 GitHub Actions WIF runner (Sprint A05).

Two explicit modes:
  --mode preflight : ZERO generation requests (0 tokens, ₹0). Verifies WIF
                     read-only access token, billingEnabled=false & empty
                     billingAccountName, API key binding via keys:lookupKey,
                     and GET /v1beta/models/gemini-3.5-flash-lite metadata.
  --mode live      : Invokes lexagent.phase1_activation.run_phase1_controlled
                     with an atomic SharedBudgetGuard (<=3 calls, <=10,000
                     tokens), zero retries, zero fallback, pinned model, and
                     mandatory reset marker written inside `finally`.

Never prints, logs, or writes credentials to disk or artifacts.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import hashlib
import json
import os
import re
import sys
import ssl
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

AUTHORIZED_PROJECT_ID = "gen-lang-client-0205198126"
AUTHORIZED_PROJECT_NUMBER = "287835767854"
PINNED_MODEL = "gemini-3.5-flash-lite"
MAX_CALLS = 3
MAX_TOKENS = 10_000
MODEL_METADATA_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{PINNED_MODEL}"


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class SharedBudgetGuard:
    """Thread-safe atomic reservation guard for a single isolated Phase 1 run."""

    def __init__(self, max_calls: int = MAX_CALLS, max_tokens: int = MAX_TOKENS):
        self._lock = threading.Lock()
        self.max_calls = int(max_calls)
        self.max_tokens = int(max_tokens)
        self.calls_reserved = 0
        self.tokens_reserved = 0
        self.tokens_actual = 0

    def reserve(self, estimated_tokens: int) -> bool:
        est = max(0, int(estimated_tokens))
        with self._lock:
            if self.calls_reserved + 1 > self.max_calls:
                return False
            if self.tokens_reserved + est > self.max_tokens:
                return False
            self.calls_reserved += 1
            self.tokens_reserved += est
            return True

    def reconcile(self, estimated_tokens: int, actual_tokens: int) -> None:
        """Record actual usage (incl. thinking tokens) without refunding below estimate."""
        est = max(0, int(estimated_tokens))
        act = max(0, int(actual_tokens))
        with self._lock:
            self.tokens_actual += act
            if act > est:
                self.tokens_reserved += act - est


def _load_free_gate():
    spec = importlib.util.spec_from_file_location("free_gate", Path(__file__).with_name("confirm-free-gemini.py"))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_no_redirect_opener():
    return build_opener(ProxyHandler({}), _NoRedirect())


def _default_google_get(token: str) -> Callable[[str, Optional[Dict[str, str]]], Dict[str, Any]]:
    opener = _make_no_redirect_opener()

    def request(url: str, params: Optional[Dict[str, str]]) -> Dict[str, Any]:
        if params:
            url = f"{url}?{urlencode(params)}"
        req = Request(url, headers={"Authorization": f"Bearer {token}"}, method="GET")
        with opener.open(req, timeout=20) as resp:
            if resp.status != 200:
                raise RuntimeError(f"Google API denied (HTTP {resp.status})")
            return json.loads(resp.read(65537).decode("utf-8"))

    return request


# Only fixed diagnostic values are allowed into the public workflow receipt.
# Provider bodies/messages, URLs from exceptions, and credentials are never logged.
_METADATA_MAX_BYTES = 65_536
_HTTP_CATEGORIES = {
    400: "bad_request",
    401: "unauthenticated",
    403: "permission_denied",
    404: "model_not_found",
    408: "timeout",
    429: "quota_or_rate_limit",
}
_GOOGLE_STATUSES = frozenset({
    "INVALID_ARGUMENT", "UNAUTHENTICATED", "PERMISSION_DENIED", "NOT_FOUND",
    "RESOURCE_EXHAUSTED", "FAILED_PRECONDITION", "UNAVAILABLE", "INTERNAL",
    "DEADLINE_EXCEEDED",
})
_GOOGLE_REASONS = frozenset({
    "API_KEY_INVALID", "API_KEY_EXPIRED", "API_KEY_SERVICE_BLOCKED",
    "API_KEY_HTTP_REFERRER_BLOCKED", "API_KEY_IP_ADDRESS_BLOCKED",
    "API_KEY_ANDROID_APP_BLOCKED", "API_KEY_IOS_APP_BLOCKED",
    "SERVICE_DISABLED", "BILLING_DISABLED", "CONSUMER_INVALID",
    "IAM_PERMISSION_DENIED", "ACCESS_TOKEN_SCOPE_INSUFFICIENT",
    "RATE_LIMIT_EXCEEDED", "QUOTA_EXCEEDED", "CREDENTIALS_MISSING",
})
_SAFE_METHODS = frozenset({
    "generateContent", "countTokens", "embedContent", "batchEmbedContents",
    "createCachedContent", "generateMessage", "generateText", "predict",
    "predictLongRunning", "bidiGenerateContent", "batchGenerateContent",
})


class _MetadataResponseError(Exception):
    """Fixed local diagnostic, without provider text or credential data."""


def _metadata_failure(exc: Exception) -> Dict[str, Any]:
    if isinstance(exc, HTTPError):
        code = exc.code
        if type(code) is not int or not 100 <= code <= 599:
            return {"category": "unexpected_http_status"}
        category = _HTTP_CATEGORIES.get(code, "http_error")
        if 300 <= code < 400:
            category = "redirect_blocked"
        elif 500 <= code < 600:
            category = "provider_unavailable"
        diagnostic: Dict[str, Any] = {"category": category, "http_status": code}
        try:
            raw = exc.read(_METADATA_MAX_BYTES + 1)
            if len(raw) <= _METADATA_MAX_BYTES:
                body = json.loads(raw)
                error = body.get("error") if isinstance(body, dict) else None
                if isinstance(error, dict):
                    status = error.get("status")
                    if isinstance(status, str) and status in _GOOGLE_STATUSES:
                        diagnostic["google_status"] = status
                    details = error.get("details")
                    if isinstance(details, list):
                        for detail in details:
                            if not isinstance(detail, dict):
                                continue
                            reason = detail.get("reason")
                            if (detail.get("@type") == "type.googleapis.com/google.rpc.ErrorInfo"
                                and isinstance(reason, str) and reason in _GOOGLE_REASONS):
                                diagnostic["google_reason"] = reason
                                break
        except Exception:
            # An unreadable/malformed provider body cannot suppress the HTTP code.
            pass
        finally:
            try:
                exc.close()
            except Exception:
                pass
        return diagnostic
    if isinstance(exc, _MetadataResponseError):
        return {"category": "invalid_metadata_response"}
    if isinstance(exc, (json.JSONDecodeError, UnicodeError)):
        return {"category": "invalid_metadata_response"}
    if isinstance(exc, (TimeoutError,)):
        return {"category": "timeout"}
    if isinstance(exc, ssl.SSLError):
        return {"category": "tls_error"}
    if isinstance(exc, URLError):
        if isinstance(exc.reason, ssl.SSLError):
            return {"category": "tls_error"}
        if isinstance(exc.reason, TimeoutError):
            return {"category": "timeout"}
        return {"category": "transport_error"}
    return {"category": "unknown_metadata_error"}


def _default_model_get(api_key: str) -> Dict[str, Any]:
    # Both standard and authorization keys use this header. No bearer/OAuth
    # substitute, alternate model, custom endpoint, redirect, retry or inference.
    opener = _make_no_redirect_opener()
    req = Request(MODEL_METADATA_URL, headers={"x-goog-api-key": api_key}, method="GET")
    with opener.open(req, timeout=20) as resp:
        if resp.status != 200:
            raise HTTPError(MODEL_METADATA_URL, resp.status, "", resp.headers, None)
        raw = resp.read(_METADATA_MAX_BYTES + 1)
        if len(raw) > _METADATA_MAX_BYTES:
            raise _MetadataResponseError()
        info = json.loads(raw.decode("utf-8"))
        if not isinstance(info, dict):
            raise _MetadataResponseError()
        return info


def run_preflight(
    env: Dict[str, str],
    *,
    google_get: Optional[Callable[[str, Optional[Dict[str, str]]], Dict[str, Any]]] = None,
    model_get: Optional[Callable[[str], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Zero-generation-request WIF, billing, key-binding, and model metadata check."""
    blockers = []
    if env.get("LEXAGENT_CONFIRMED_FREE_PROJECT_NUMBER") != AUTHORIZED_PROJECT_NUMBER:
        blockers.append("project_number_mismatch")
    if env.get("LEXAGENT_SMOKE_MODEL") != PINNED_MODEL:
        blockers.append("model_mismatch")
    if env.get("LEXAGENT_FREE_TIER_ONLY") != "true":
        blockers.append("free_tier_only_not_true")
    api_key = env.get("GEMINI_API_KEY", "")
    if not api_key:
        blockers.append("missing_smoke_api_key")
    elif any(ord(c) < 33 or ord(c) > 126 for c in api_key):
        # Reject pasted whitespace, control characters and non-ASCII input;
        # never silently alter the secret or include it in a diagnostic.
        blockers.append("invalid_smoke_api_key_format")
    if not env.get("LEXAGENT_SMOKE_READONLY_ACCESS_TOKEN"):
        blockers.append("missing_wif_readonly_token")
    expected_sha = env.get("EXPECTED_SHA", "").strip()
    github_sha = env.get("GITHUB_SHA", "").strip()
    if expected_sha and (not re.fullmatch(r"[0-9a-f]{40}", expected_sha) or (github_sha and github_sha != expected_sha)):
        blockers.append("immutable_sha_mismatch")
    if blockers:
        return {
            "ok": False,
            "mode": "preflight",
            "status": "blocked_preflight_inputs",
            "blockers": blockers,
            "generation_requests_attempted": 0,
            "tokens_used": 0,
        }

    req_fn = google_get or _default_google_get(env["LEXAGENT_SMOKE_READONLY_ACCESS_TOKEN"])
    try:
        key_resource = _load_free_gate().verify_binding(env, req_fn)
    except Exception:
        return {
            "ok": False,
            "mode": "preflight",
            "status": "blocked_key_or_billing_verification",
            "generation_requests_attempted": 0,
            "tokens_used": 0,
        }

    # SHA-256 of the non-secret lookup resource name (NOT the API key).
    # This identifies rotation/readback discrepancies without broadening WIF IAM.
    binding = {
        "project_id": AUTHORIZED_PROJECT_ID,
        "project_number": AUTHORIZED_PROJECT_NUMBER,
        "billing_enabled": False,
        "billing_account_name": "",
        "key_parent_verified": True,
        "key_resource_name_sha256": hashlib.sha256(key_resource.encode("utf-8")).hexdigest(),
        "wif_readonly_token_verified": True,
    }
    mget = model_get or _default_model_get
    try:
        info = mget(api_key)
        if not isinstance(info, dict):
            raise _MetadataResponseError()
        methods = info.get("supportedGenerationMethods")
        if not isinstance(methods, list) or any(not isinstance(m, str) for m in methods):
            raise _MetadataResponseError()
    except Exception as exc:
        return {
            "ok": False,
            "mode": "preflight",
            "status": "blocked_model_metadata_check",
            **binding,
            "model": PINNED_MODEL,
            "metadata_error": _metadata_failure(exc),
            "generation_requests_attempted": 0,
            "tokens_used": 0,
        }

    if info.get("name") != f"models/{PINNED_MODEL}" or "generateContent" not in methods:
        return {
            "ok": False,
            "mode": "preflight",
            "status": "blocked_model_unavailable",
            **binding,
            "model": PINNED_MODEL,
            "generation_requests_attempted": 0,
            "tokens_used": 0,
        }

    version = info.get("version")
    # Do not copy arbitrary provider strings into public logs.
    if not isinstance(version, str) or not re.fullmatch(r"[0-9][A-Za-z0-9._-]{0,95}", version):
        version = None
    elif any(secret and secret in version for secret in (
        api_key, env.get("LEXAGENT_SMOKE_READONLY_ACCESS_TOKEN", "")
    )):
        version = None

    return {
        "ok": True,
        "mode": "preflight",
        "status": "preflight_passed_zero_generation",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        **binding,
        "model": PINNED_MODEL,
        "model_version": version,
        "supported_generation_methods": [method for method in methods if method in _SAFE_METHODS],
        "github_sha": github_sha,
        "expected_sha": expected_sha,
        "generation_requests_attempted": 0,
        "tokens_used": 0,
        "quota_note": "Remaining free-tier RPM/RPD/TPM cannot be read via API on unlinked project; verify in AI Studio rate-limit console.",
    }


def _write_reset_marker(path: Path, env: Dict[str, str], reason: str) -> None:
    payload = {
        "readiness_reset_required": True,
        "readiness_reset_verified": False,
        "readiness_reset_proof_note": (
            "Local marker is a reminder only; NOT proof that GitHub Actions "
            "variable LEXAGENT_PHASE1_READY was reset or LEXAGENT_PHASE1_AUTHORIZED_SHA was cleared."
        ),
        "variables_to_reset": ["LEXAGENT_PHASE1_READY=false", "LEXAGENT_PHASE1_AUTHORIZED_SHA="],
        "reason": reason,
        "consumed_sha": env.get("GITHUB_SHA", ""),
        "run_id": env.get("GITHUB_RUN_ID", ""),
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


async def run_live(
    env: Dict[str, str],
    *,
    receipt_path: Path,
    reset_marker_path: Path,
    google_get: Optional[Callable[[str, Optional[Dict[str, str]]], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Execute controlled Phase 1 live 3-agent run via lexagent.phase1_activation."""
    reset_reason = "completed_or_aborted"
    try:
        expected_sha = env.get("EXPECTED_SHA", "").strip()
        github_sha = env.get("GITHUB_SHA", "").strip()
        authorized_sha = env.get("LEXAGENT_PHASE1_AUTHORIZED_SHA", "").strip()
        if not re.fullmatch(r"[0-9a-f]{40}", expected_sha) or github_sha != expected_sha:
            reset_reason = "immutable_sha_mismatch"
            return {
                "ok": False,
                "status": "blocked_immutable_sha_mismatch",
                "live_agents_verified_count": 0,
                "requests_used": 0,
                "total_tokens": 0,
                "readiness_reset_verified": False,
                "publication_allowed": False,
                "real_dispatch_enabled": False,
            }
        if env.get("LEXAGENT_PHASE1_READY") != "true" or authorized_sha != expected_sha:
            reset_reason = "stale_or_missing_commit_bound_readiness"
            return {
                "ok": False,
                "status": "blocked_readiness_not_authorized_for_sha",
                "live_agents_verified_count": 0,
                "requests_used": 0,
                "total_tokens": 0,
                "readiness_reset_verified": False,
                "publication_allowed": False,
                "real_dispatch_enabled": False,
            }

        from lexagent.config import Settings
        from lexagent.phase1_activation import run_phase1_controlled

        req_fn = google_get or _default_google_get(env.get("LEXAGENT_SMOKE_READONLY_ACCESS_TOKEN", ""))

        def billing_verifier() -> Dict[str, Any]:
            # Verify BOTH key parent binding and billingInfo right before live calls.
            _load_free_gate().verify(env, req_fn)
            return req_fn(
                f"https://cloudbilling.googleapis.com/v1/projects/{AUTHORIZED_PROJECT_NUMBER}/billingInfo",
                None,
            ) | {"projectId": AUTHORIZED_PROJECT_ID}

        guard = SharedBudgetGuard(max_calls=MAX_CALLS, max_tokens=MAX_TOKENS)
        with tempfile.TemporaryDirectory(prefix="lexagent_p1_") as td:
            data_dir = Path(td)
            settings = Settings(
                data_dir=data_dir,
                execution_mode="live",
                real_dispatch_enabled=False,
                free_tier_only=True,
                monthly_budget_inr=0.0,
                daily_request_cap=MAX_CALLS,
                daily_token_cap=MAX_TOKENS,
                gemini_api_key=env.get("GEMINI_API_KEY", ""),
                allow_preview=False,
            )
            result = await run_phase1_controlled(
                data_dir=data_dir,
                settings=settings,
                env=env,
                billing_verifier=billing_verifier,
                shared_budget_reserve=guard.reserve,
                shared_budget_reconcile=guard.reconcile,
                on_reset_readiness=lambda: _write_reset_marker(reset_marker_path, env, "phase1_attempt_finished"),
            )
            result["shared_budget_guard"] = {
                "max_calls": guard.max_calls,
                "calls_reserved": guard.calls_reserved,
                "max_tokens": guard.max_tokens,
                "tokens_reserved": guard.tokens_reserved,
                "tokens_actual": guard.tokens_actual,
            }
            result["immutable_sha"] = github_sha
            result["readiness_reset_verified"] = False
            result["readiness_reset_proof_note"] = (
                "Local marker is a reminder only; NOT proof that GitHub variable LEXAGENT_PHASE1_READY was reset."
            )
            receipt_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            return result
    finally:
        if not reset_marker_path.exists():
            _write_reset_marker(reset_marker_path, env, reset_reason)


def main() -> int:
    parser = argparse.ArgumentParser(description="Protected Phase 1 WIF runner")
    parser.add_argument("--mode", choices=("preflight", "live"), required=True)
    parser.add_argument("--receipt", default="phase1_receipt.json")
    parser.add_argument("--reset-marker", default="phase1_reset_marker.json")
    args = parser.parse_args()

    env = dict(os.environ)
    receipt_path = Path(args.receipt)
    reset_marker_path = Path(args.reset_marker)

    if args.mode == "preflight":
        out = run_preflight(env)
        receipt_path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(out, indent=2))
        return 0 if out.get("ok") else 2

    out = asyncio.run(run_live(env, receipt_path=receipt_path, reset_marker_path=reset_marker_path))
    if not receipt_path.exists():
        receipt_path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0 if out.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())
