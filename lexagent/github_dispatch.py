"""Secure, fail-closed server-side GitHub Actions workflow dispatch.

Eliminates storing privileged GitHub PATs in browser storage. The token is read
only from server environment variables (LEXAGENT_GITHUB_DISPATCH_TOKEN or
GITHUB_DISPATCH_TOKEN), never logged, never returned in API responses, and sent
strictly to the pinned GitHub REST API workflow_dispatch endpoint with TLS
verification enabled and redirects disabled.
"""

from __future__ import annotations

import os
import re
from typing import Any, Dict, Optional

import httpx

from lexagent.security import redact_secrets

_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_WORKFLOW_RE = re.compile(r"^[A-Za-z0-9_.-]+\.ya?ml$")
_REF_RE = re.compile(r"^[A-Za-z0-9_./-]{1,80}$")
_PINNED_REPO = "ishadarinag3-png/lexagent-ai"
_PINNED_WORKFLOW = "chief-cloud-agent.yml"
_ALLOWED_INPUT_KEYS = frozenset({"run_id", "mode"})


def _resolve_dispatch_token() -> str:
    return (
        os.getenv("LEXAGENT_GITHUB_DISPATCH_TOKEN", "").strip()
        or os.getenv("GITHUB_DISPATCH_TOKEN", "").strip()
    )


def is_server_dispatch_configured() -> bool:
    """Return boolean availability without exposing token material."""
    return bool(_resolve_dispatch_token())


def dispatch_workflow(
    *,
    repo: str,
    workflow: str,
    ref: str = "main",
    inputs: Optional[Dict[str, str]] = None,
    timeout_seconds: float = 12.0,
) -> Dict[str, Any]:
    """Trigger a GitHub Actions workflow_dispatch event from the server."""
    token = _resolve_dispatch_token()
    if not token:
        return {
            "dispatched": False,
            "dispatch_source": "queued_only",
            "server_dispatch_configured": False,
            "error": "Server-side GitHub dispatch token is not configured yet.",
        }

    repo = repo.strip()
    workflow = workflow.strip()
    ref = ref.strip() or "main"
    if not _REPO_RE.match(repo) or ".." in repo:
        return {
            "dispatched": False,
            "dispatch_source": "blocked",
            "server_dispatch_configured": True,
            "error": "Invalid target repository format for workflow dispatch.",
        }
    if not _WORKFLOW_RE.match(workflow) or ".." in workflow:
        return {
            "dispatched": False,
            "dispatch_source": "blocked",
            "server_dispatch_configured": True,
            "error": "Invalid workflow filename for workflow dispatch.",
        }
    if not _REF_RE.match(ref) or ".." in ref:
        return {
            "dispatched": False,
            "dispatch_source": "blocked",
            "server_dispatch_configured": True,
            "error": "Invalid Git ref for workflow dispatch.",
        }

    if (repo != _PINNED_REPO or workflow != _PINNED_WORKFLOW or ref != "main"):
        return {"dispatched": False, "dispatch_source": "blocked",
                "server_dispatch_configured": True, "error": "Unapproved workflow destination."}

    safe_inputs: Dict[str, str] = {}
    for k, v in (inputs or {}).items():
        if k not in _ALLOWED_INPUT_KEYS:
            return {
                "dispatched": False,
                "dispatch_source": "blocked",
                "server_dispatch_configured": True,
                "error": f"Disallowed workflow input key '{k}'.",
            }
        safe_inputs[k] = str(v)

    if (set(safe_inputs) != _ALLOWED_INPUT_KEYS
            or not re.fullmatch(r"cloud_[A-Za-z0-9_-]{1,110}", safe_inputs["run_id"])
            or safe_inputs["mode"] not in {"queued", "discover_models", "test_all_21"}):
        return {"dispatched": False, "dispatch_source": "blocked",
                "server_dispatch_configured": True, "error": "Invalid run or mode."}

    url = f"https://api.github.com/repos/{repo}/actions/workflows/{workflow}/dispatches"
    try:
        resp = httpx.post(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "LexAgent-AI-ServerDispatch/1.0",
            },
            json={"ref": ref, "inputs": safe_inputs},
            timeout=timeout_seconds,
            verify=True,
            follow_redirects=False,
        )
        if resp.status_code in (200, 201, 204):
            return {
                "dispatched": True,
                "dispatch_source": "server",
                "server_dispatch_configured": True,
                "status_code": resp.status_code,
            }
        return {
            "dispatched": False,
            "dispatch_source": "server_failed",
            "server_dispatch_configured": True,
            "status_code": resp.status_code,
            "error": redact_secrets(f"GitHub Actions dispatch returned HTTP {resp.status_code}."),
        }
    except Exception:
        return {
            "dispatched": False,
            "dispatch_source": "server_failed",
            "server_dispatch_configured": True,
            "error": "GitHub dispatch response unavailable; launch may have been accepted. Do not retry automatically.",
        }
