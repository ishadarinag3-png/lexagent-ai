"""Modular multi-provider AI model router with fallback chains, rate-limit tracking, and strict ₹0 budget lock."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, List, Optional

import httpx

from lexagent.config import Settings
from lexagent.db import Database, utc_now_iso
from lexagent.security import redact_secrets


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
    estimated_cost_inr: float = 0.0
    error: str = ""
    attempts: List[Dict[str, Any]] = field(default_factory=list)


class QuotaExhaustedError(Exception):
    pass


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
        self._cooldown_until: Dict[str, float] = {}
        self.providers = self._build_catalog()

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
                name="OpenAI-Compatible Free/Open Endpoint (Groq/OpenRouter/etc.)",
                tier="free",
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
                tier="unverified",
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
            "FROM usage_ledger WHERE created_at LIKE ?",
            (f"{today}%",),
        ) or {"tin": 0, "tout": 0, "cost": 0.0, "calls": 0}
        total_tokens = int(row["tin"]) + int(row["tout"])
        return {
            "date_utc": today,
            "calls": int(row["calls"]),
            "tokens_in": int(row["tin"]),
            "tokens_out": int(row["tout"]),
            "total_tokens": total_tokens,
            "daily_token_cap": self.settings.daily_token_cap,
            "cap_remaining": max(0, self.settings.daily_token_cap - total_tokens),
            "estimated_cost_inr": round(float(row["cost"]), 4),
            "budget_inr": self.settings.monthly_budget_inr,
            "free_tier_only": self.settings.free_tier_only,
        }

    def list_status(self) -> Dict[str, Any]:
        now = time.monotonic()
        items = []
        for p in self.providers:
            cooldown_sec = max(0, int(self._cooldown_until.get(p.id, 0) - now))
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
        return {"providers": items, "usage": self.daily_usage()}

    def _select_candidates(self, capability: str) -> List[ProviderSpec]:
        now = time.monotonic()
        candidates: List[ProviderSpec] = []
        for p in self.providers:
            if p.id == "antigravity-sdk":
                continue  # Uses dedicated SDK runtime rather than HTTP fallback pool (shares GEMINI_API_KEY quota)
            if capability not in p.capabilities:
                continue
            if self.settings.free_tier_only and p.cost_per_1k_inr > 0:
                continue
            if p.tier in {"paid_blocked", "paid", "unverified"} and not (p.id == "muse-ai" and self.is_configured("muse-ai")):
                continue
            if not self.is_configured(p.id) and self.custom_transport is None:
                continue
            if self._cooldown_until.get(p.id, 0) > now:
                continue
            candidates.append(p)
        pref_order = {
            "complex": ("gemini-hydrogen", "gemini-flash", "gemini-flash-lite", "openai-compat", "local-openai"),
            "standard": ("gemini-flash", "gemini-hydrogen", "gemini-flash-lite", "openai-compat", "local-openai"),
            "fast": ("gemini-flash-lite", "gemini-flash", "openai-compat", "local-openai"),
        }.get(capability, ())
        order_idx = {pid: i for i, pid in enumerate(pref_order)}
        candidates.sort(key=lambda p: order_idx.get(p.id, 99))
        return candidates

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

    async def _default_http_call(
        self, spec: ProviderSpec, system_prompt: str, user_prompt: str, max_tokens: int
    ) -> Dict[str, Any]:
        if spec.id.startswith("gemini-"):
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{spec.model}:generateContent"
            payload = {
                "system_instruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.2},
            }
            async with httpx.AsyncClient(timeout=30.0, verify=True) as client:
                resp = await client.post(url, headers={"x-goog-api-key": self.settings.gemini_api_key}, json=payload)
                if resp.status_code == 429:
                    raise QuotaExhaustedError("Gemini free-tier HTTP 429 rate limit reached")
                resp.raise_for_status()
                data = resp.json()
                text = (
                    data.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                )
                usage = data.get("usageMetadata", {})
                return {
                    "text": text,
                    "tokens_in": int(usage.get("promptTokenCount", 0)),
                    "tokens_out": int(usage.get("candidatesTokenCount", 0)),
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
                    raise QuotaExhaustedError(f"{spec.id} HTTP 429 rate limit reached")
                resp.raise_for_status()
                data = resp.json()
                text = data.get("choices", [{}])[0].get("message", {}).get("content", "")
                usage = data.get("usage", {})
                return {
                    "text": text,
                    "tokens_in": int(usage.get("prompt_tokens", 0)),
                    "tokens_out": int(usage.get("completion_tokens", 0)),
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
    ) -> ModelResult:
        usage = self.daily_usage()
        if usage["total_tokens"] >= self.settings.daily_token_cap:
            self._record_usage("router", "cap", agent_id, task_id, 0, 0, 0.0, "free", "paused_quota_cap")
            return ModelResult(
                ok=False,
                provider="none",
                model="none",
                error=f"Daily free-tier token cap reached ({usage['total_tokens']}/{self.settings.daily_token_cap}). Task paused to stay within ₹0 budget.",
            )

        candidates = self._select_candidates(capability)
        if not candidates:
            return ModelResult(
                ok=False,
                provider="none",
                model="none",
                error="No free/configured AI model provider available. Supply GEMINI_API_KEY, OPENAI_COMPAT_*, or LOCAL_LLM_* to enable LLM reasoning.",
            )

        attempts: List[Dict[str, Any]] = []
        transport = self.custom_transport or self._default_http_call
        last_err = ""
        for spec in candidates:
            for attempt_idx in range(retries_per_provider + 1):
                try:
                    raw = await transport(spec, system_prompt, user_prompt, max_tokens)
                    tin = int(raw.get("tokens_in", 0))
                    tout = int(raw.get("tokens_out", 0))
                    cost = round(((tin + tout) / 1000.0) * spec.cost_per_1k_inr, 6)
                    if self.settings.free_tier_only and cost > 0:
                        raise RuntimeError("Blocked non-zero cost call under ₹0 budget lock")
                    self._record_usage(spec.id, spec.model, agent_id, task_id, tin, tout, cost, spec.tier, "ok")
                    attempts.append({"provider": spec.id, "model": spec.model, "attempt": attempt_idx + 1, "ok": True})
                    return ModelResult(
                        ok=True,
                        provider=spec.id,
                        model=spec.model,
                        text=redact_secrets(str(raw.get("text", ""))),
                        tokens_in=tin,
                        tokens_out=tout,
                        estimated_cost_inr=cost,
                        attempts=attempts,
                    )
                except QuotaExhaustedError as exc:
                    last_err = redact_secrets(str(exc))
                    self._cooldown_until[spec.id] = time.monotonic() + 60.0
                    self._record_usage(spec.id, spec.model, agent_id, task_id, 0, 0, 0.0, spec.tier, "rate_limited")
                    attempts.append({"provider": spec.id, "attempt": attempt_idx + 1, "ok": False, "error": last_err})
                    break  # immediately fall back to next provider
                except Exception as exc:
                    last_err = redact_secrets(str(exc))
                    self._record_usage(spec.id, spec.model, agent_id, task_id, 0, 0, 0.0, spec.tier, "error")
                    attempts.append({"provider": spec.id, "attempt": attempt_idx + 1, "ok": False, "error": last_err})
                    if attempt_idx < retries_per_provider:
                        await asyncio.sleep(0.05 * (2**attempt_idx))
        return ModelResult(
            ok=False,
            provider="fallback_exhausted",
            model="none",
            error=f"All candidate providers failed: {last_err}",
            attempts=attempts,
        )
