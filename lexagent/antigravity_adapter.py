"""Native Google Antigravity SDK integration layer (real SDK types, policies, budgets, and subagents)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence

from lexagent.agents import AGENT_BY_ID, AgentSpec, AGENTS
from lexagent.config import Settings

try:
    from google.antigravity import (
        Agent,
        LiteRTAgentConfig,
        LocalAgentConfig,
        LocalOpenAIAgentConfig,
        types as ag_types,
    )
    from google.antigravity.hooks import policy as ag_policy

    SDK_AVAILABLE = True
except Exception as exc:  # pragma: no cover - surfaced honestly if SDK missing
    Agent = None  # type: ignore[assignment]
    LiteRTAgentConfig = None  # type: ignore[assignment]
    LocalAgentConfig = None  # type: ignore[assignment]
    LocalOpenAIAgentConfig = None  # type: ignore[assignment]
    ag_types = None  # type: ignore[assignment]
    ag_policy = None  # type: ignore[assignment]
    SDK_AVAILABLE = False
    _IMPORT_ERROR = str(exc)


# Map LexAgent logical tool permissions onto native Antigravity BuiltinTools.
_LOGICAL_TO_BUILTIN: Dict[str, str] = {
    "inspect_repo": "LIST_DIR",
    "read_file": "VIEW_FILE",
    "search_code": "SEARCH_DIR",
    "edit_file_worktree": "EDIT_FILE",
    "run_allowlisted_cmd": "RUN_COMMAND",
    "fetch_official_court": "READ_URL_CONTENT",
    "delegate_task": "START_SUBAGENT",
}


def sdk_capabilities_report(settings: Settings) -> Dict[str, Any]:
    """Honest runtime compatibility & availability report for native Antigravity capabilities."""
    return {
        "sdk_installed": SDK_AVAILABLE,
        "sdk_package": "google-antigravity",
        "gemini_api_key_set": bool(settings.gemini_api_key),
        "local_openai_configured": bool(settings.local_llm_base_url),
        "litert_model_configured": bool(settings.litert_model_path),
        "live_sdk_execution_ready": bool(
            SDK_AVAILABLE and not settings.gemini_api_key and (settings.local_llm_base_url or settings.litert_model_path)
        ),
        "cloud_automations_free_tier": False,
        "cloud_automations_note": (
            "Verified against antigravity.google/docs/remote-agents.md: Antigravity Cloud Automations require "
            "Google AI Pro/Ultra/Team/PAYG (not Free). LexAgent uses GitHub Actions free-tier cron workflows instead "
            "to remain within ₹0."
        ),
        "supported_free_models_doc": ["Gemini Helium", "Gemini Hydrogen"],
        "total_agents_mapped": len(AGENTS),
        "subagent_depth_ceiling": 2,
    }


def _resolve_builtin_tools(spec: AgentSpec) -> List[Any]:
    if not SDK_AVAILABLE or ag_types is None:
        return []
    tools: List[Any] = []
    seen = set()
    for logical in spec.allowed_tools:
        enum_name = _LOGICAL_TO_BUILTIN.get(logical)
        if enum_name and hasattr(ag_types.BuiltinTools, enum_name) and enum_name not in seen:
            tools.append(getattr(ag_types.BuiltinTools, enum_name))
            seen.add(enum_name)
    if spec.can_delegate_to and "START_SUBAGENT" not in seen:
        tools.append(ag_types.BuiltinTools.START_SUBAGENT)
    return tools


def build_subagent_config(spec: AgentSpec) -> Any:
    """Build a genuine google.antigravity.types.SubagentConfig for a specialist agent."""
    if not SDK_AVAILABLE or ag_types is None:
        raise RuntimeError(f"google-antigravity SDK unavailable: {globals().get('_IMPORT_ERROR', 'unknown')}")
    enabled_tools = _resolve_builtin_tools(spec)
    kwargs: Dict[str, Any] = {
        "enabled_tools": enabled_tools,
        "agent_behavior": ag_types.AgentBehavior.AUTONOMOUS,
    }
    if spec.can_delegate_to:
        kwargs["allowed_subagents"] = list(spec.can_delegate_to)
    return ag_types.SubagentConfig(
        name=spec.id.replace("-", "_"),
        description=f"[{spec.department}] {spec.role}",
        capabilities=ag_types.SubagentCapabilities(**kwargs),
    )


def build_safety_policies(spec: AgentSpec, approval_handler: Optional[Callable[..., Any]] = None) -> List[Any]:
    """Least-privilege deny-by-default Antigravity SDK policies."""
    if not SDK_AVAILABLE or ag_policy is None:
        return []
    policies: List[Any] = [ag_policy.deny_all()]
    # Always allow safe read tools if permitted by spec.
    if "read_file" in spec.allowed_tools or "inspect_repo" in spec.allowed_tools:
        policies.extend([ag_policy.allow("view_file"), ag_policy.allow("list_directory")])
    if "search_code" in spec.allowed_tools:
        policies.extend([ag_policy.allow("search_directory"), ag_policy.allow("find_file")])
    if "edit_file_worktree" in spec.allowed_tools:
        policies.append(ag_policy.allow("edit_file"))
    if "fetch_official_court" in spec.allowed_tools:
        policies.append(ag_policy.allow("read_url_content"))
    if spec.can_delegate_to:
        policies.append(ag_policy.allow("start_subagent"))
    if "run_allowlisted_cmd" in spec.allowed_tools and approval_handler is not None:
        policies.append(ag_policy.ask_user("run_command", handler=approval_handler))
    else:
        policies.append(ag_policy.deny("run_command"))
    # Explicit argument-level denies on dangerous shell tokens.
    policies.append(
        ag_policy.deny(
            "run_command",
            when=lambda args: any(
                bad in str(args.get("CommandLine", ""))
                for bad in ("rm -rf", "git push --force", "git reset --hard", "curl -k", "--insecure")
            ),
            name="deny_destructive_or_insecure_cmd",
        )
    )
    return policies


def build_chief_agent_config(
    settings: Settings,
    active_specialist_ids: Optional[Sequence[str]] = None,
    custom_tools: Optional[Sequence[Callable[..., Any]]] = None,
    approval_handler: Optional[Callable[..., Any]] = None,
) -> Any:
    """Create a real LocalAgentConfig / LocalOpenAIAgentConfig / LiteRTAgentConfig for Chief Agent."""
    if not SDK_AVAILABLE or ag_types is None:
        raise RuntimeError(f"google-antigravity SDK unavailable: {globals().get('_IMPORT_ERROR', 'unknown')}")

    chief = AGENT_BY_ID["chief-supervisor"]
    selected_ids = list(active_specialist_ids) if active_specialist_ids else list(chief.can_delegate_to)
    subagents = [build_subagent_config(AGENT_BY_ID[sid]) for sid in selected_ids if sid in AGENT_BY_ID]
    budget = ag_types.BudgetConfig(
        max_model_calls=chief.budget.max_model_calls,
        max_tool_calls=chief.budget.max_tool_calls,
        max_total_tokens=chief.budget.max_total_tokens,
    )
    capabilities = ag_types.CapabilitiesConfig(
        enable_subagents=True,
        max_subagent_depth=2,
        allowed_subagents=[s.replace("-", "_") for s in selected_ids if s in AGENT_BY_ID],
        agent_behavior=ag_types.AgentBehavior.AUTONOMOUS,
        run_command_config=ag_types.RunCommandConfig(enable_sandbox=True),
    )
    common_kwargs: Dict[str, Any] = {
        "system_instructions": chief.system_prompt,
        "subagents": subagents,
        "capabilities": capabilities,
        "budget_config": budget,
        "policies": build_safety_policies(chief, approval_handler=approval_handler),
        "workspaces": [str(settings.target_repo_path)],
        "app_data_dir": str((settings.data_dir / "agy_brain").resolve()),
    }
    if custom_tools:
        common_kwargs["tools"] = list(custom_tools)

    if settings.gemini_api_key:
        # Leave model unset so SDK uses its supported default unless explicitly overridden.
        return LocalAgentConfig(api_key=settings.gemini_api_key, **common_kwargs)
    if settings.local_llm_base_url and settings.local_llm_model:
        return LocalOpenAIAgentConfig(
            model=settings.local_llm_model,
            base_url=settings.local_llm_base_url,
            **common_kwargs,
        ).lightweight()
    if settings.litert_model_path:
        return LiteRTAgentConfig(
            model_path=settings.litert_model_path,
            **common_kwargs,
        )
    raise RuntimeError(
        "No live model credential configured for google-antigravity SDK. Set GEMINI_API_KEY, "
        "LOCAL_LLM_BASE_URL+LOCAL_LLM_MODEL, or LITERT_MODEL_PATH."
    )


async def run_chief_with_sdk(
    prompt: str,
    settings: Settings,
    active_specialist_ids: Optional[Sequence[str]] = None,
    custom_tools: Optional[Sequence[Callable[..., Any]]] = None,
) -> Dict[str, Any]:
    """Execute a live turn through the native Google Antigravity SDK when credentials exist."""
    # SDK does not expose a verified per-attempt shared reservation boundary.
    if settings.gemini_api_key:
        raise RuntimeError("Live SDK cloud execution is locked until shared per-attempt authorization is implemented.")
    cfg = build_chief_agent_config(
        settings=settings,
        active_specialist_ids=active_specialist_ids,
        custom_tools=custom_tools,
    )
    async with Agent(config=cfg) as agent:
        response = await agent.chat(prompt)
        text = await response.text()
        usage = getattr(response, "usage_metadata", None)
        return {
            "provider": "google-antigravity-sdk",
            "text": text,
            "tokens_in": getattr(usage, "prompt_token_count", 0) or 0,
            "tokens_out": getattr(usage, "candidates_token_count", 0) or 0,
        }
