"""Modular multi-provider AI model router with fallback chains, rate-limit tracking, and strict ₹0 budget lock."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, List, Optional

import httpx

from lexagent.config import Settings
from lexagent.db import Database, utc_now_iso
from lexagent.security import detect_confidential_data, redact_secrets

# Verified Dec 2026 official Gemini API Free Tier models (paid models like gemini-4-neon are excluded).
VERIFIED_FREE_GEMINI_MODELS: tuple[str, ...] = (
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
)

# Explicit model policy table for honest discovery, audit, and iPhone Control Centre display.
# Gemini 4 Helium is NOT assumed free-tier until verified directly via project model discovery.
MODEL_POLICY_TABLE: tuple[dict[str, str], ...] = (
    {"model": "gemini-4-hydrogen", "tier": "free_allowlisted_unverified_project", "note": "Complex reasoning; requires project billing-unlinked proof before live call."},
    {"model": "gemini-3.8-flash", "tier": "free_allowlisted_unverified_project", "note": "Standard/engineering fallback; requires project billing-unlinked proof."},
    {"model": "gemini-3.5-flash-lite", "tier": "free_allowlisted_unverified_project", "note": "Fast/low-token smoke candidate; requires project billing-unlinked proof."},
    {"model": "gemini-4-helium", "tier": "unverified_blocked_under_zero_budget", "note": "Blocked until project-scoped Gemini free-tier discovery confirms availability and ₹0 billing."},
    {"model": "gemini-4-neon", "tier": "paid_only_blocked", "note": "Unavailable on Gemini API Free Tier; hard-blocked when free_tier_only=true."},
    {"model": "gemini-4-argon", "tier": "paid_only_blocked", "note": "Paid-only; hard-blocked when free_tier_only=true."},
    {"model": "gemini-4-carbon", "tier": "paid_only_blocked", "note": "Paid-only; hard-blocked when free_tier_only=true."},
)


@dataclass(frozen=True)
class ProviderSpec:
    id: str
    name: str
    tier: str  # "free" | "local_free" | "paid_blocked" | "unverified"
    capabilities: tuple[str, ...]  # "complex" | "standard" | "fast"
    model: str
    cost_per_1k_inr: float = 0.0
    notes: str = ""


@dataclass
class ModelResult:
    ok: bool
    provider: str
    model: str
    text: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    tokens_thinking: int = 0
    estimated_cost_inr: float = 0.0
    latency_ms: float = 0.0
    inference_type: str = "live_llm"  # "live_llm" | "blocked_pii" | "blocked_quota" | "unconfigured" | "error"
    blocked_reason: str = ""
    routing_reason: str = ""
    error: str = ""
    error_code: str = ""
    retry_after_seconds: float = 0.0
    response_id: str = ""
    model_version: str = ""
    attempts: List[Dict[str, Any]] = field(default_factory=list)


class SharedBudgetDenied(Exception):
    pass


class QuotaExhaustedError(Exception):
    def __init__(self, message: str, retry_after_seconds: float = 60.0):
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class NonRetryableProviderError(Exception):
    """Raised on deterministic HTTP 400/401/403/404 errors that must never retry."""

    def __init__(self, message: str, *, status_code: int = 0, error_code: str = "non_retryable"):
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code


TransportFn = Callable[[ProviderSpec, str, str, int], Awaitable[Dict[str, Any]]]


class ModelRouter:
    """Routes prompts across configured free/open-source/local providers with ₹0 enforcement."""

    def __init__(
        self,
        settings: Settings,
        db: Database,
        custom_transport: Optional[TransportFn] = None,
    ):
        self.settings = settings
        self.db = db
        self.custom_transport = custom_transport
        self.shared_reserve = None  # injected by authorized runtime/worker only
        self.shared_reconcile = None  # optional (estimated_tokens, actual_tokens) callback
        self.preferred_gemini_model: str = "auto"
        self._cooldown_until: Dict[str, float] = {}
        self._ensure_cooldown_table()
        self.providers = self._build_catalog()

    def _ensure_cooldown_table(self) -> None:
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS provider_cooldowns ("
            "provider_id TEXT PRIMARY KEY, "
            "cooldown_until_epoch REAL NOT NULL, "
            "reason TEXT NOT NULL DEFAULT '', "
            "updated_at TEXT NOT NULL)"
        )

    def _set_cooldown(self, provider_id: str, seconds: float, reason: str = "rate_limited") -> None:
        clamped = max(1.0, min(3600.0, float(seconds)))
        self._cooldown_until[provider_id] = time.monotonic() + clamped
        until_epoch = time.time() + clamped
        self.db.execute(
            "INSERT INTO provider_cooldowns (provider_id, cooldown_until_epoch, reason, updated_at) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(provider_id) DO UPDATE SET cooldown_until_epoch=excluded.cooldown_until_epoch, "
            "reason=excluded.reason, updated_at=excluded.updated_at",
            (provider_id, until_epoch, redact_secrets(reason)[:200], utc_now_iso()),
        )

    def _cooldown_remaining(self, provider_id: str) -> float:
        mono_rem = self._cooldown_until.get(provider_id, 0.0) - time.monotonic()
        epoch_rem = 0.0
        row = self.db.query_one(
            "SELECT cooldown_until_epoch FROM provider_cooldowns WHERE provider_id = ?",
            (provider_id,),
        )
        if row:
            epoch_rem = float(row["cooldown_until_epoch"]) - time.time()
        return max(0.0, mono_rem, epoch_rem)

    def test_hooks_active(self) -> bool:
        """Report whether a test-only transport hook is attached."""
        return self.custom_transport is not None

    def get_cooldowns(self) -> Dict[str, int]:
        out: Dict[str, int] = {}
        now_ep = time.time()
        for r in self.db.query_all("SELECT provider_id, cooldown_until_epoch FROM provider_cooldowns"):
            rem = int(max(0.0, float(r["cooldown_until_epoch"]) - now_ep))
            if rem > 0:
                out[str(r["provider_id"])] = rem
        return out

    def _build_catalog(self) -> List[ProviderSpec]:
        return [
            ProviderSpec(
                id="gemini-hydrogen",
                name="Google Gemini 4 Hydrogen (Free Tier)",
                tier="free",
                capabilities=("complex", "standard"),
                model="gemini-4-hydrogen",
                cost_per_1k_inr=0.0,
                notes="Strongest verified free-tier Gemini model (1M context, thinking tokens included free). Free-tier data may be used by Google to improve products — do not send confidential client data.",
            ),
            ProviderSpec(
                id="gemini-flash",
                name="Google Gemini 3.8 Flash (Free Tier)",
                tier="free",
                capabilities=("complex", "standard", "fast"),
                model="gemini-3.8-flash",
                cost_per_1k_inr=0.0,
                notes="Distinct free-tier fallback for software engineering, autonomous agents, and complex reasoning.",
            ),
            ProviderSpec(
                id="gemini-flash-lite",
                name="Google Gemini 3.5 Flash-Lite (Free Tier)",
                tier="free",
                capabilities=("fast", "standard", "complex"),
                model="gemini-3.5-flash-lite",
                cost_per_1k_inr=0.0,
                notes="High-volume free-tier fallback for extraction, classification, translation, and monitoring.",
            ),
            ProviderSpec(
                id="gemini-neon-paid",
                name="Google Gemini 4 Neon (Paid Only)",
                tier="paid_blocked" if self.settings.free_tier_only else "paid",
                capabilities=("complex",),
                model="gemini-4-neon",
                cost_per_1k_inr=0.25,
                notes="Verified unavailable on Gemini API Free Tier. Blocked when FREE_TIER_ONLY=true.",
            ),
            ProviderSpec(
                id="antigravity-sdk",
                name="Google Antigravity SDK",
                tier="free",
                capabilities=("complex", "standard"),
                model="sdk-default",
                cost_per_1k_inr=0.0,
                notes="Uses google-antigravity v0.1.24 with SubagentConfig/BudgetConfig/policies (dedicated agent runtime).",
            ),
            ProviderSpec(
                id="deepseek",
                name="DeepSeek (OpenAI-Compatible)",
                tier="paid_blocked" if self.settings.free_tier_only else "free",
                capabilities=("complex", "standard"),
                model="deepseek-chat",
                cost_per_1k_inr=0.02,
                notes="Free DeepSeek web chat does NOT include free API credit. Disabled when FREE_TIER_ONLY=true.",
            ),
            ProviderSpec(
                id="openai-compat",
                name="OpenAI-Compatible Endpoint (free only if owner-verified)",
                tier="free" if getattr(self.settings, "openai_compat_free_verified", False) else "unverified",
                capabilities=("complex", "standard", "fast"),
                model=self.settings.openai_compat_model or "unconfigured",
                cost_per_1k_inr=0.0,
                notes="Supports any free OpenAI-compatible API endpoint.",
            ),
            ProviderSpec(
                id="local-openai",
                name="Local OpenAI-Compat Server (Ollama / LM Studio)",
                tier="local_free",
                capabilities=("standard", "fast"),
                model=self.settings.local_llm_model or "local-model",
                cost_per_1k_inr=0.0,
                notes="Zero cloud cost; runs on owner hardware when configured.",
            ),
            ProviderSpec(
                id="muse-ai",
                name="Muse AI",
                tier="free" if getattr(self.settings, "muse_ai_free_verified", False) else "unverified",
                capabilities=("standard",),
                model="unconfigured",
                cost_per_1k_inr=0.0,
                notes="No verified public Muse AI API endpoint available.",
            ),
        ]

    def is_configured(self, provider_id: str) -> bool:
        if provider_id in {"gemini-hydrogen", "gemini-flash", "gemini-flash-lite", "gemini-neon-paid"}:
            return bool(self.settings.gemini_api_key)
        if provider_id == "antigravity-sdk":
            return bool(self.settings.gemini_api_key or self.settings.local_llm_base_url or self.settings.litert_model_path)
        if provider_id == "deepseek":
            return bool(self.settings.deepseek_api_key)
        if provider_id == "openai-compat":
            return bool(self.settings.openai_compat_base_url and self.settings.openai_compat_api_key and self.settings.openai_compat_model)
        if provider_id == "local-openai":
            return bool(self.settings.local_llm_base_url and self.settings.local_llm_model)
        if provider_id == "muse-ai":
            return bool(self.settings.muse_ai_base_url and self.settings.muse_ai_api_key)
        return False

    def daily_usage(self) -> Dict[str, Any]:
        today = utc_now_iso()[:10]
        row = self.db.query_one(
            "SELECT COALESCE(SUM(tokens_in),0) AS tin, COALESCE(SUM(tokens_out),0) AS tout, "
            "COALESCE(SUM(estimated_cost_inr),0.0) AS cost, COUNT(*) AS calls "
            "FROM usage_ledger WHERE created_at LIKE ? AND status IN ('ok','rate_limited','error','reserved')",
            (f"{today}%",),
        ) or {"tin": 0, "tout": 0, "cost": 0.0, "calls": 0}
        by_model_rows = self.db.query_all(
            "SELECT model, COUNT(*) AS calls, COALESCE(SUM(tokens_in),0) AS tin, COALESCE(SUM(tokens_out),0) AS tout "
            "FROM usage_ledger WHERE created_at LIKE ? AND status = 'ok' GROUP BY model ORDER BY calls DESC",
            (f"{today}%",),
        )
        total_tokens = int(row["tin"]) + int(row["tout"])
        calls = int(row["calls"])
        return {
            "date_utc": today,
            "calls": calls,
            "daily_request_cap": self.settings.daily_request_cap,
            "requests_remaining": max(0, self.settings.daily_request_cap - calls),
            "tokens_in": int(row["tin"]),
            "tokens_out": int(row["tout"]),
            "total_tokens": total_tokens,
            "daily_token_cap": self.settings.daily_token_cap,
            "cap_remaining": max(0, self.settings.daily_token_cap - total_tokens),
            "estimated_cost_inr": round(float(row["cost"]), 4),
            "budget_inr": self.settings.monthly_budget_inr,
            "free_tier_only": self.settings.free_tier_only,
            "by_model": by_model_rows,
        }

    def monthly_cloud_budget(self) -> Dict[str, Any]:
        month = utc_now_iso()[:7]
        rows = self.db.query_all(
            "SELECT id, status, report_json, created_at FROM runs WHERE source IN ('github_actions_cloud', 'github_actions_cron') AND created_at LIKE ?",
            (f"{month}%",),
        )
        mins = 0
        for r in rows:
            try:
                import json as _json
                rep = _json.loads(r.get("report_json") or "{}")
                mins += max(1, int(rep.get("billed_minutes_estimate", 1)))
            except Exception:
                mins += 1
        # Add baseline allowance for scheduled daily/weekly cron runs in this month (conservatively 1 min each).
        cron_events = self.db.query_one(
            "SELECT COUNT(*) AS n FROM execution_events WHERE event_type = 'cloud_cron_ingested' AND created_at LIKE ?",
            (f"{month}%",),
        ) or {"n": 0}
        est_minutes = mins + int(cron_events["n"])
        cap = self.settings.monthly_actions_minute_cap
        return {
            "month_utc": month,
            "cloud_runs_count": len(rows),
            "cron_ingests_count": int(cron_events["n"]),
            "estimated_billed_minutes": est_minutes,
            "safe_monthly_minute_cap": cap,
            "github_free_private_minutes": 2000,
            "minutes_remaining_before_stop": max(0, cap - est_minutes),
            "allowed_to_dispatch": est_minutes < cap,
        }

    def discover_gemini_models(self, *, http_client: Optional[httpx.Client] = None) -> Dict[str, Any]:
        """Query the live Gemini /v1beta/models catalog and classify free-tier eligibility strictly."""
        key = self.settings.gemini_api_key
        if not key:
            return {"ok": False, "error": "GEMINI_API_KEY is not configured.", "models": [], "free_eligible": []}
        if http_client is not None and self.settings.execution_mode != "mock":
            return {"ok": False, "error": "Test http_client hook is forbidden outside execution_mode='mock'.", "models": [], "free_eligible": []}
        if http_client is None and not self._reserve_shared(0):
            return {"ok": False, "error": "Shared budget not authorized.", "models": [], "free_eligible": []}
        url = "https://generativelanguage.googleapis.com/v1beta/models"
        close_client = http_client is None
        client = http_client or httpx.Client(timeout=20.0, verify=True)
        try:
            resp = client.get(url, headers={"x-goog-api-key": key})
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            return {"ok": False, "error": redact_secrets(str(exc)), "models": [], "free_eligible": []}
        finally:
            if close_client:
                client.close()

        models: List[Dict[str, Any]] = []
        free_eligible: List[str] = []
        for m in data.get("models", []):
            raw_name = str(m.get("name", ""))
            model_id = raw_name.removeprefix("models/")
            methods = m.get("supportedGenerationMethods", []) or []
            supports_gen = "generateContent" in methods
            if model_id in VERIFIED_FREE_GEMINI_MODELS:
                eligibility = "verified_free_tier"
                if supports_gen:
                    free_eligible.append(model_id)
            elif model_id in {"gemini-4-neon", "gemini-4-argon", "gemini-4-carbon"} or "neon" in model_id:
                eligibility = "paid_only_blocked"
            elif model_id == "gemini-4-helium" or "helium" in model_id:
                eligibility = "unverified_blocked_under_zero_budget"
            else:
                eligibility = "unverified_blocked_under_zero_budget"
            models.append(
                {
                    "id": model_id,
                    "display_name": str(m.get("displayName", model_id)),
                    "supports_generate_content": supports_gen,
                    "input_token_limit": int(m.get("inputTokenLimit", 0) or 0),
                    "output_token_limit": int(m.get("outputTokenLimit", 0) or 0),
                    "free_tier_eligibility": eligibility,
                }
            )
        ordered_free = [mid for mid in VERIFIED_FREE_GEMINI_MODELS if mid in free_eligible]
        return {
            "ok": True,
            "checked_at": utc_now_iso(),
            "total_models_returned": len(models),
            "free_eligible": ordered_free,
            "models": models,
        }

    def list_status(self) -> Dict[str, Any]:
        items = []
        for p in self.providers:
            cooldown_sec = int(self._cooldown_remaining(p.id))
            configured = self.is_configured(p.id)
            if p.tier == "paid_blocked" and self.settings.free_tier_only:
                status = "blocked_by_zero_budget"
            elif not configured:
                status = "not_configured"
            elif cooldown_sec > 0:
                status = "rate_limited_cooldown"
            else:
                status = "ready"
            items.append(
                {
                    "id": p.id,
                    "name": p.name,
                    "tier": p.tier,
                    "model": p.model,
                    "capabilities": list(p.capabilities),
                    "configured": configured,
                    "status": status,
                    "cooldown_seconds": cooldown_sec,
                    "cost_per_1k_inr": p.cost_per_1k_inr,
                    "notes": p.notes,
                }
            )
        return {
            "providers": items,
            "usage": self.daily_usage(),
            "model_policy": list(MODEL_POLICY_TABLE),
            "test_hooks_active": self.test_hooks_active(),
        }

    def _select_candidates(self, capability: str) -> List[ProviderSpec]:
        allow_mock_hook = self.custom_transport is not None and self.settings.execution_mode == "mock"
        candidates: List[ProviderSpec] = []
        for p in self.providers:
            if p.id == "antigravity-sdk":
                continue  # Uses dedicated SDK runtime rather than HTTP fallback pool (shares GEMINI_API_KEY quota)
            if capability not in p.capabilities:
                continue
            if self.settings.free_tier_only and p.cost_per_1k_inr > 0:
                continue
            if p.tier in {"paid_blocked", "paid", "unverified"}:
                continue  # unknown endpoints are never assumed free
            if not self.is_configured(p.id) and not allow_mock_hook:
                continue
            if self._cooldown_remaining(p.id) > 0:
                continue
            candidates.append(p)
        pref_order = {
            "complex": ("gemini-hydrogen", "gemini-flash", "gemini-flash-lite", "openai-compat", "local-openai"),
            "standard": ("gemini-flash", "gemini-hydrogen", "gemini-flash-lite", "openai-compat", "local-openai"),
            "fast": ("gemini-flash-lite", "gemini-flash", "openai-compat", "local-openai"),
        }.get(capability, ())
        order_idx = {pid: i for i, pid in enumerate(pref_order)}
        pref_model = getattr(self, "preferred_gemini_model", "auto")
        if pref_model in VERIFIED_FREE_GEMINI_MODELS:
            candidates.sort(key=lambda p: (-1 if p.model == pref_model else order_idx.get(p.id, 99)))
        else:
            candidates.sort(key=lambda p: order_idx.get(p.id, 99))
        return candidates

    def refresh_settings(self, settings: Settings, preferred_gemini_model: str = "auto") -> None:
        self.settings = settings
        self.preferred_gemini_model = preferred_gemini_model if preferred_gemini_model in VERIFIED_FREE_GEMINI_MODELS else "auto"
        self.providers = self._build_catalog()

    def _record_usage(
        self,
        provider: str,
        model: str,
        agent_id: str,
        task_id: Optional[str],
        tokens_in: int,
        tokens_out: int,
        cost: float,
        tier: str,
        status: str,
    ) -> None:
        self.db.execute(
            "INSERT INTO usage_ledger (provider, model, agent_id, task_id, tokens_in, tokens_out, estimated_cost_inr, tier, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (provider, model, agent_id, task_id, tokens_in, tokens_out, cost, tier, status, utc_now_iso()),
        )

    def _reserve_usage(self, agent_id: str, task_id: Optional[str], est_tokens: int) -> Optional[int]:
        """Atomically reserve estimated tokens+1 request against daily caps.

        Returns ledger row id, or None if the reservation would exceed a cap.
        Reserved rows count in daily_usage, so parallel calls cannot overshoot.
        """
        today = utc_now_iso()[:10]
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT COALESCE(SUM(tokens_in+tokens_out),0) AS tot, COUNT(*) AS calls FROM usage_ledger "
                "WHERE created_at LIKE ? AND status IN ('ok','rate_limited','error','reserved')",
                (f"{today}%",),
            ).fetchone()
            tot = int(row["tot"]); calls = int(row["calls"])
            if tot + est_tokens > self.settings.daily_token_cap or calls + 1 > self.settings.daily_request_cap:
                return None
            cur = conn.execute(
                "INSERT INTO usage_ledger (provider, model, agent_id, task_id, tokens_in, tokens_out, "
                "estimated_cost_inr, tier, status, created_at) VALUES ('router','reservation',?,?,?,0,0.0,'free','reserved',?)",
                (agent_id, task_id, est_tokens, utc_now_iso()),
            )
            return int(cur.lastrowid)

    def _settle_reservation(self, row_id: int, provider: str, model: str, tin: int, tout: int,
                            cost: float, tier: str, status: str) -> None:
        self.db.execute(
            "UPDATE usage_ledger SET provider=?, model=?, tokens_in=?, tokens_out=?, estimated_cost_inr=?, "
            "tier=?, status=? WHERE id=? AND status='reserved'",
            (provider, model, tin, tout, cost, tier, status, row_id),
        )

    def _reserve_shared(self, tokens: int) -> bool:
        # Never make a credentialed real cloud request on local-only accounting.
        try:
            return (self.settings.free_tier_only is True
                    and self.db.get_control_mode()["mode"] == "running"
                    and self.shared_reserve is not None and self.shared_reserve(tokens) is True)
        except Exception:
            return False

    async def _default_http_call(
        self, spec: ProviderSpec, system_prompt: str, user_prompt: str, max_tokens: int
    ) -> Dict[str, Any]:
        if spec.id.startswith("gemini-"):
            # Count every actual HTTP attempt, including fallback and retries.
            # Conservative UTF-8 bytes estimate; not a provider-enforced ceiling.
            estimate = len(system_prompt.encode("utf-8")) + len(user_prompt.encode("utf-8")) + max_tokens + 256
            if not self._reserve_shared(estimate):
                raise SharedBudgetDenied("Shared budget reservation denied")
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{spec.model}:generateContent"
            payload = {
                "system_instruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                # maxOutputTokens includes thinking tokens; default thinking can
                # consume these small caps and return no answer.
                "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.2,
                                     "thinkingConfig": {"thinkingLevel": "LOW"}},
            }
            async with httpx.AsyncClient(timeout=30.0, verify=True) as client:
                resp = await client.post(url, headers={"x-goog-api-key": self.settings.gemini_api_key}, json=payload)
                if resp.status_code == 429:
                    try:
                        retry_after = float(resp.headers.get("Retry-After", "60"))
                    except ValueError:
                        retry_after = 60.0
                    raise QuotaExhaustedError(
                        "Gemini free-tier HTTP 429 rate limit reached",
                        retry_after_seconds=max(10.0, min(600.0, retry_after)),
                    )
                if resp.status_code in {400, 401, 403, 404}:
                    code = {400: "bad_request", 401: "auth_failed", 403: "permission_denied", 404: "model_not_found"}[resp.status_code]
                    raise NonRetryableProviderError(
                        f"Gemini HTTP {resp.status_code} ({code}); not retrying.",
                        status_code=resp.status_code,
                        error_code=code,
                    )
                resp.raise_for_status()
                data = resp.json()
                candidates = data.get("candidates") or []
                candidate = candidates[0] if candidates else {}
                parts = (candidate.get("content") or {}).get("parts") or []
                # Thought parts are not final answers. Account for thinking
                # tokens as generated usage but do not forward thought text.
                text = "".join(part["text"] for part in parts
                               if isinstance(part, dict) and part.get("thought") is not True
                               and isinstance(part.get("text"), str))
                usage = data.get("usageMetadata") or {}
                tokens_in = int(usage.get("promptTokenCount", 0))
                tokens_thinking = int(usage.get("thoughtsTokenCount", 0))
                tokens_out = int(usage.get("candidatesTokenCount", 0)) + tokens_thinking
                if self.shared_reconcile is not None:
                    self.shared_reconcile(estimate, tokens_in + tokens_out)
                return {
                    "text": text,
                    "finish_reason": candidate.get("finishReason"),
                    "tokens_in": tokens_in,
                    "tokens_out": tokens_out,
                    "tokens_thinking": tokens_thinking,
                    "response_id": str(data.get("responseId") or resp.headers.get("x-request-id") or ""),
                    "model_version": str(data.get("modelVersion") or spec.model),
                }

        if spec.id in {"openai-compat", "local-openai", "muse-ai", "deepseek"}:
            if spec.id == "openai-compat":
                base, key = self.settings.openai_compat_base_url, self.settings.openai_compat_api_key
            elif spec.id == "local-openai":
                base, key = self.settings.local_llm_base_url, ""
            elif spec.id == "deepseek":
                base, key = self.settings.deepseek_base_url, self.settings.deepseek_api_key
            else:
                base, key = self.settings.muse_ai_base_url, self.settings.muse_ai_api_key
            if spec.id != "local-openai":
                estimate = len(system_prompt.encode("utf-8")) + len(user_prompt.encode("utf-8")) + max_tokens + 256
                if not self._reserve_shared(estimate):
                    raise SharedBudgetDenied("Shared budget reservation denied")
            headers = {"Content-Type": "application/json"}
            if key:
                headers["Authorization"] = f"Bearer {key}"
            url = base.rstrip("/") + "/chat/completions"
            payload = {
                "model": spec.model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "max_tokens": max_tokens,
                "temperature": 0.2,
            }
            async with httpx.AsyncClient(timeout=30.0, verify=True) as client:
                resp = await client.post(url, headers=headers, json=payload)
                if resp.status_code == 429:
                    try:
                        retry_after = float(resp.headers.get("Retry-After", "60"))
                    except ValueError:
                        retry_after = 60.0
                    raise QuotaExhaustedError(
                        f"{spec.id} HTTP 429 rate limit reached",
                        retry_after_seconds=max(10.0, min(600.0, retry_after)),
                    )
                if resp.status_code in {400, 401, 403, 404}:
                    code = {400: "bad_request", 401: "auth_failed", 403: "permission_denied", 404: "model_not_found"}[resp.status_code]
                    raise NonRetryableProviderError(
                        f"{spec.id} HTTP {resp.status_code} ({code}); not retrying.",
                        status_code=resp.status_code,
                        error_code=code,
                    )
                resp.raise_for_status()
                data = resp.json()
                choice = data.get("choices", [{}])[0]
                text = choice.get("message", {}).get("content", "")
                usage = data.get("usage", {})
                return {
                    "text": text,
                    "tokens_in": int(usage.get("prompt_tokens", 0)),
                    "tokens_out": int(usage.get("completion_tokens", 0)),
                    "response_id": str(data.get("id") or resp.headers.get("x-request-id") or ""),
                    "model_version": str(data.get("model") or spec.model),
                }

        raise RuntimeError(f"Unsupported HTTP provider: {spec.id}")

    async def complete(
        self,
        *,
        capability: str,
        system_prompt: str,
        user_prompt: str,
        agent_id: str,
        task_id: Optional[str] = None,
        max_tokens: int = 1024,
        retries_per_provider: int = 1,
        enforce_pii_guard: bool = True,
        reasoning_max_tokens: Optional[int] = None,
        pinned_model: Optional[str] = None,
        allow_fallback: bool = True,
    ) -> ModelResult:
        # Defense-in-depth: never allow test-only transport hooks outside mock mode.
        if self.custom_transport is not None and self.settings.execution_mode != "mock":
            return ModelResult(
                ok=False,
                provider="none",
                model="none",
                inference_type="error",
                error_code="test_hook_forbidden",
                error="custom_transport hook is forbidden outside execution_mode='mock'.",
            )
        # Defense-in-depth: never transmit confidential client info / PII to free-tier cloud LLMs.
        if self.settings.free_tier_only and enforce_pii_guard:
            pii = detect_confidential_data(user_prompt)
            if pii["blocked"]:
                self._record_usage("router", "pii_guard", agent_id, task_id, 0, 0, 0.0, "free", "blocked_pii")
                return ModelResult(
                    ok=False,
                    provider="none",
                    model="none",
                    inference_type="blocked_pii",
                    blocked_reason=",".join(pii["reasons"]),
                    error_code="blocked_pii",
                    error=(
                        f"Blocked before calling free-tier AI provider: detected sensitive/confidential content "
                        f"({', '.join(pii['reasons'])}). Remove PII/confidential markers before retrying."
                    ),
                )

        candidates = self._select_candidates(capability)
        if pinned_model:
            candidates = [c for c in candidates if c.model == pinned_model]
            if not candidates:
                usage = self.daily_usage()
                if usage["total_tokens"] >= self.settings.daily_token_cap or usage["calls"] >= self.settings.daily_request_cap:
                    return ModelResult(
                        ok=False,
                        provider="none",
                        model=pinned_model,
                        inference_type="blocked_quota",
                        blocked_reason="daily_request_cap" if usage["calls"] >= self.settings.daily_request_cap else "daily_token_cap",
                        error_code="daily_cap_exceeded",
                        error=f"Daily free-tier cap reached ({usage['total_tokens']}/{self.settings.daily_token_cap} tokens, {usage['calls']}/{self.settings.daily_request_cap} requests).",
                    )
                return ModelResult(
                    ok=False,
                    provider="none",
                    model=pinned_model,
                    inference_type="unconfigured",
                    error_code="pinned_model_unavailable",
                    error=f"Pinned model '{pinned_model}' is not eligible or configured; fallback suppressed.",
                )
        if not allow_fallback and len(candidates) > 1:
            candidates = candidates[:1]
        if not candidates:
            usage = self.daily_usage()
            if usage["total_tokens"] >= self.settings.daily_token_cap or usage["calls"] >= self.settings.daily_request_cap:
                return ModelResult(
                    ok=False,
                    provider="none",
                    model="none",
                    inference_type="blocked_quota",
                    blocked_reason="daily_request_cap" if usage["calls"] >= self.settings.daily_request_cap else "daily_token_cap",
                    error_code="daily_cap_exceeded",
                    error=(
                        f"Daily free-tier cap reached ({usage['total_tokens']}/{self.settings.daily_token_cap} tokens, "
                        f"{usage['calls']}/{self.settings.daily_request_cap} requests). Task paused to stay within ₹0 budget."
                    ),
                )
            cooldowns = self.get_cooldowns()
            if cooldowns:
                soonest = min(cooldowns.values())
                return ModelResult(
                    ok=False,
                    provider="none",
                    model="none",
                    inference_type="error",
                    error_code="rate_limited_cooldown",
                    retry_after_seconds=float(soonest),
                    error=f"All eligible free-tier providers are in rate-limit cooldown (retry in ~{soonest}s).",
                )
            return ModelResult(
                ok=False, provider="none", model="none", inference_type="unconfigured",
                error_code="no_eligible_provider",
                error="No free/configured AI model provider available. Supply GEMINI_API_KEY, verified-free OPENAI_COMPAT_*, or LOCAL_LLM_* to enable LLM reasoning.",
            )
        est_in = max(1, (len(system_prompt) + len(user_prompt) + 3) // 4)
        attempts: List[Dict[str, Any]] = []
        transport = self.custom_transport or self._default_http_call
        last_err = ""
        last_error_code = ""
        last_retry_after = 0.0
        for spec_idx, spec in enumerate(candidates):
            attempt_max = max_tokens
            if spec.id == "gemini-hydrogen" and reasoning_max_tokens is not None:
                attempt_max = max(max_tokens, min(reasoning_max_tokens, 768))
            for attempt_idx in range(retries_per_provider + 1):
                # A fallback/retry is a distinct request, even if the previous
                # one returned no visible text. Reserve the actual output cap.
                reservation_id = self._reserve_usage(agent_id, task_id, est_in + max(0, attempt_max))
                if reservation_id is None:
                    usage = self.daily_usage()
                    return ModelResult(ok=False, provider="none", model="none", inference_type="blocked_quota",
                        blocked_reason="daily_request_cap" if usage["calls"] >= self.settings.daily_request_cap else "daily_token_cap",
                        error_code="daily_cap_exceeded",
                        error=(f"Daily free-tier cap reached; reservation would exceed it ({usage['total_tokens']}/"
                               f"{self.settings.daily_token_cap} tokens, {usage['calls']}/{self.settings.daily_request_cap} requests)."
                               " Task paused to stay within ₹0 budget."), attempts=attempts)
                usage_before = self.daily_usage()
                t0 = time.monotonic()
                try:
                    raw = await transport(spec, system_prompt, user_prompt, attempt_max)
                    lat_ms = round((time.monotonic() - t0) * 1000.0, 2)
                    tin = int(raw.get("tokens_in", 0)) or est_in
                    tout = int(raw.get("tokens_out", 0)) or max(0, attempt_max)
                    tthink = int(raw.get("tokens_thinking", 0))
                    cost = round(((tin + tout) / 1000.0) * spec.cost_per_1k_inr, 6)
                    if self.settings.free_tier_only and cost > 0:
                        raise RuntimeError("Blocked non-zero cost call under ₹0 budget lock")
                    text = raw.get("text")
                    finish = raw.get("finish_reason")
                    if not isinstance(text, str) or not text.strip() or finish not in (None, "STOP"):
                        self._settle_reservation(reservation_id, spec.id, spec.model, tin, tout, cost, spec.tier, "error")
                        last_err = "Provider returned empty or incomplete final output"
                        last_error_code = "empty_output"
                        attempts.append({"provider": spec.id, "model": spec.model, "attempt": attempt_idx + 1,
                                         "ok": False, "error": last_err, "error_code": last_error_code, "latency_ms": lat_ms})
                        break  # do not burn another request on the same empty-output model
                    self._settle_reservation(reservation_id, spec.id, spec.model, tin, tout, cost, spec.tier, "ok")
                    attempts.append({"provider": spec.id, "model": spec.model, "attempt": attempt_idx + 1, "ok": True, "latency_ms": lat_ms})
                    reason = (
                        f"capability={capability}; selected={spec.model}; "
                        f"fallback={spec_idx > 0}; attempt={attempt_idx + 1}; "
                        f"remaining_tokens={usage_before['cap_remaining']}; "
                        f"free_tier_only={self.settings.free_tier_only}"
                    )
                    return ModelResult(
                        ok=True,
                        provider=spec.id,
                        model=spec.model,
                        text=redact_secrets(text),
                        tokens_in=tin,
                        tokens_out=tout,
                        tokens_thinking=tthink,
                        estimated_cost_inr=cost,
                        latency_ms=lat_ms,
                        inference_type="live_llm",
                        routing_reason=reason,
                        response_id=str(raw.get("response_id") or ""),
                        model_version=str(raw.get("model_version") or spec.model),
                        attempts=attempts,
                    )
                except SharedBudgetDenied:
                    self._settle_reservation(reservation_id, "router", "blocked", est_in, attempt_max, 0.0, "free", "error")
                    return ModelResult(ok=False, provider="none", model="none", inference_type="blocked_quota",
                                       blocked_reason="shared_budget_unverified", routing_reason="shared_budget_denied",
                                       error_code="shared_budget_denied",
                                       error="Shared budget reservation denied")
                except NonRetryableProviderError as exc:
                    last_err = redact_secrets(str(exc))
                    last_error_code = exc.error_code
                    self._settle_reservation(reservation_id, spec.id, spec.model, est_in, attempt_max, 0.0, spec.tier, "error")
                    attempts.append({"provider": spec.id, "model": spec.model, "attempt": attempt_idx + 1, "ok": False, "error": last_err, "error_code": exc.error_code})
                    break  # fail fast on 400/401/403/404; never burn retries
                except QuotaExhaustedError as exc:
                    last_err = redact_secrets(str(exc))
                    last_error_code = "rate_limited"
                    last_retry_after = float(exc.retry_after_seconds)
                    self._set_cooldown(spec.id, exc.retry_after_seconds, last_err)
                    self._settle_reservation(reservation_id, spec.id, spec.model, est_in, attempt_max, 0.0, spec.tier, "rate_limited")
                    attempts.append({"provider": spec.id, "model": spec.model, "attempt": attempt_idx + 1, "ok": False, "error": last_err, "error_code": "rate_limited", "retry_after_s": exc.retry_after_seconds})
                    break  # immediately fall back to next provider
                except Exception as exc:
                    last_err = redact_secrets(str(exc))
                    last_error_code = "provider_error"
                    self._settle_reservation(reservation_id, spec.id, spec.model, est_in, attempt_max, 0.0, spec.tier, "error")
                    attempts.append({"provider": spec.id, "model": spec.model, "attempt": attempt_idx + 1, "ok": False, "error": last_err, "error_code": last_error_code})
                    if attempt_idx < retries_per_provider:
                        await asyncio.sleep(min(2.0, 0.05 * (2**attempt_idx)))
        return ModelResult(
            ok=False,
            provider="fallback_exhausted",
            model="none",
            inference_type="error",
            error_code=last_error_code or "fallback_exhausted",
            retry_after_seconds=last_retry_after,
            routing_reason=f"capability={capability}; candidates_exhausted={len(candidates)}",
            error=f"All candidate providers failed: {last_err}",
            attempts=attempts,
        )
