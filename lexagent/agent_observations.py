"""Privacy-minimized worker-reported tool observations, never approval or legal authority."""
from lexagent.agents import AGENT_BY_ID

# Field definitions are static per source role. No free-form values, file names,
# citations, URLs, prompts, reported legal conclusions, secrets, or instructions.
BOOL = (bool, None, None)
COUNT = (int, 0, 10_000_000)
BYTES = (int, 0, 10**12)
HTTP = (int, 100, 599)
SAMPLE = (int, 0, 10)
INTEGRATIONS = (int, 0, 10)

_REPO = {"repo_mapped": (("repo_map", "ok"), BOOL)}
_PROBE = {
    "source_reachable": ("reachable", BOOL),
    "source_http_status": ("status_code", HTTP),
    "source_manual_required": ("manual_required", BOOL),
    "source_tls_verified": ("tls_verified", BOOL),
    "source_captcha_detected": ("captcha_detected", BOOL),
}
_CHAIN = {"audit_chain_ok": (("audit_chain", "ok"), BOOL),
          "audit_events_checked": (("audit_chain", "checked"), COUNT)}
_RAG = {
    "rag_in_sync": (("rag", "details", "in_sync"), BOOL),
    "rag_indexed": (("rag", "details", "judgments_indexed"), COUNT),
    "rag_total": (("rag", "details", "judgments_total"), COUNT),
}
def _probe(section):
    return {k: ((section, path), rule) for k, (path, rule) in _PROBE.items()}

_FIELDS = {a: dict(_REPO) for a in ("software-architect", "frontend-dev", "backend-dev",
           "fullstack-integrator", "ui-ux-designer", "debugging-repair")}
_FIELDS.update({
    "chief-supervisor": {
        "local_calls": (("quota_snapshot", "calls"), COUNT),
        "local_tokens": (("quota_snapshot", "total_tokens"), COUNT),
    },
    "database-engineer": {
        "sqlite_integrity_ok": (("db", "integrity", "sqlite_ok"), BOOL),
        "audit_chain_ok": (("db", "chain", "ok"), BOOL),
        "audit_events_checked": (("db", "chain", "checked"), COUNT),
    },
    "qa-testing": {"test_repo_available": (("tests", "repo_available"), BOOL)},
    "sci-research": _probe("source_SCI"),
    "phhc-research": _probe("source_PHHC"),
    "statutory-research": _probe("source_INDIACODE"),
    "judgment-verifier": {},
    "rag-engineer": dict(_RAG),
    "legal-content": dict(_RAG),
    "cybersecurity": {
        **_CHAIN,
        **{f"security_{s}_count": (("security_scan", "counts_by_severity", s), COUNT)
           for s in ("critical", "high", "medium", "low")},
    },
    "devops-deployment": {},
    "website-monitor": {},
    "performance-optimizer": {
        "perf_repo_mapped": (("perf", "ok"), BOOL),
        "perf_sampled_bytes": (("perf", "total_bytes"), BYTES),
    },
    "resource-cost-manager": {
        "local_requests_remaining": (("daily_usage", "requests_remaining"), COUNT),
        "local_tokens_remaining": (("daily_usage", "cap_remaining"), COUNT),
        "local_minutes_remaining": (("monthly_cloud_budget", "minutes_remaining_before_stop"), COUNT),
        "local_free_tier_only": (("daily_usage", "free_tier_only"), BOOL),
    },
    "independent-auditor": dict(_CHAIN),
})
assert set(_FIELDS) == set(AGENT_BY_ID)
_RULES = {agent: {k: rule for k, (_, rule) in fields.items()} for agent, fields in _FIELDS.items()}
_RULES["judgment-verifier"].update({k: SAMPLE for k in
    ("judgment_sampled", "judgment_samples", "judgment_with_hash")})
for _agent in ("devops-deployment", "website-monitor"):
    _RULES[_agent].update({"integrations_reported": INTEGRATIONS, "integrations_connected": INTEGRATIONS})

_INTEGRATION_IDS = frozenset({"github", "firebase_auth", "firestore", "judgment_storage",
    "hosting", "search_rag", "github_actions", "health_monitor", "telegram", "antigravity_sdk"})
_INTEGRATION_STATES = frozenset({"connected", "configured", "verified_read_only", "degraded",
    "error", "missing_cli", "not_found", "mismatch", "needs_review", "not_configured",
    "pending_push", "ready", "unavailable", "blocked", "missing_dependency"})


def _valid(value, rule):
    typ, lo, hi = rule
    return type(value) is typ and (lo is None or lo <= value <= hi)


def _at(data, path):
    for part in path:
        if not isinstance(data, dict) or part not in data:
            return None
        data = data[part]
    return data


def validate_observations(agent, observations):
    rules = _RULES.get(agent)
    if rules is None or not isinstance(observations, dict) or not observations:
        raise ValueError("Invalid source observations.")
    if any(k not in rules or not _valid(v, rules[k]) for k, v in observations.items()):
        raise ValueError("Invalid source observation field.")
    # Aggregate counts are meaningful only if internally consistent.
    if agent == "judgment-verifier":
        if set(observations) != set(rules) or any(observations[k] > observations["judgment_sampled"]
                for k in ("judgment_samples", "judgment_with_hash")):
            raise ValueError("Invalid judgment inventory counts.")
    elif agent in {"devops-deployment", "website-monitor"}:
        if (set(observations) != set(rules)
                or observations["integrations_connected"] > observations["integrations_reported"]):
            raise ValueError("Invalid integration inventory counts.")
    return dict(sorted(observations.items()))


def extract_observations(agent, evidence):
    """Derive from tool payload, not model text or a caller-supplied observations object.

    This is worker-reported evidence. It does not authenticate a court document,
    verify a source's current law, establish budget authority, or authorize a tool.
    Malformed/missing fields are omitted, not converted to reassuring defaults.
    """
    out = {}
    for key, (path, rule) in _FIELDS[agent].items():
        value = _at(evidence, path)
        if _valid(value, rule):
            out[key] = value
    if agent == "judgment-verifier":
        rows = _at(evidence, ("judgments",))
        if isinstance(rows, list) and len(rows) <= 10 and all(
            isinstance(r, dict) and type(r.get("is_sample")) in {bool, int}
            and r["is_sample"] in (0, 1) and type(r.get("has_hash")) is bool for r in rows):
            out = {"judgment_sampled": len(rows),
                   "judgment_samples": sum(bool(r["is_sample"]) for r in rows),
                   "judgment_with_hash": sum(r["has_hash"] for r in rows)}
    elif agent in {"devops-deployment", "website-monitor"}:
        rows = _at(evidence, ("integrations",))
        if isinstance(rows, dict):
            known = [v for k, v in rows.items() if k in _INTEGRATION_IDS
                     and isinstance(v, str) and v in _INTEGRATION_STATES]
            if known:
                out = {"integrations_reported": len(known),
                       "integrations_connected": sum(v == "connected" for v in known)}
    return validate_observations(agent, out) if out else {}
