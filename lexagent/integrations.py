"""Real non-destructive integration health checks for all LegalTech dependencies."""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import httpx

from lexagent.antigravity_adapter import sdk_capabilities_report
from lexagent.config import Settings
from lexagent.db import Database, utc_now_iso
from lexagent.dev_tools import DevWorkspace
from lexagent.security import redact_secrets, run_safe_command, validate_outbound_url


class IntegrationManager:
    """Runs honest live probes across GitHub, Firebase/Firestore, Hosting, RAG, Actions, Monitoring & Telegram."""

    def __init__(self, settings: Settings, db: Database, dev: DevWorkspace):
        self.settings = settings
        self.db = db
        self.dev = dev

    def _save(self, integration_id: str, name: str, status: str, permissions: str, details: Dict[str, Any]) -> Dict[str, Any]:
        now = utc_now_iso()
        clean = json.loads(redact_secrets(json.dumps(details, ensure_ascii=False)))
        self.db.execute(
            "INSERT INTO integration_checks (integration_id, name, status, permissions, details_json, checked_at) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(integration_id) DO UPDATE SET name=excluded.name, status=excluded.status, "
            "permissions=excluded.permissions, details_json=excluded.details_json, checked_at=excluded.checked_at",
            (integration_id, name, status, permissions, json.dumps(clean), now),
        )
        return {
            "integration_id": integration_id,
            "name": name,
            "status": status,
            "permissions": permissions,
            "details": clean,
            "checked_at": now,
        }

    def check_all(self) -> List[Dict[str, Any]]:
        results = [
            self.check_github(),
            self.check_firebase_config(),
            self.check_firestore_isolation(),
            self.check_judgment_storage(),
            self.check_hosting(),
            self.check_rag_search(),
            self.check_github_actions(),
            self.check_health_monitor(),
            self.check_telegram(),
            self.check_antigravity_sdk(),
        ]
        self.db.append_event("fullstack-integrator", "integrations_checked", f"Checked {len(results)} integrations.")
        return results

    def list_saved(self) -> List[Dict[str, Any]]:
        rows = self.db.query_all("SELECT * FROM integration_checks ORDER BY integration_id ASC")
        for r in rows:
            r["details"] = json.loads(r.pop("details_json", "{}") or "{}")
        return rows

    def check_github(self) -> Dict[str, Any]:
        if not shutil.which("gh"):
            return self._save("github", "GitHub Repository & PRs", "missing_cli", "none", {"error": "gh CLI not installed"})
        r = run_safe_command(
            ["gh", "repo", "view", self.settings.target_repo, "--json", "nameWithOwner,defaultBranchRef,viewerPermission,isPrivate"],
            self.dev.repo_path if self.dev.repo_path.is_dir() else Path("."),
            timeout_seconds=15,
        )
        if r.returncode == 0 and r.stdout.strip():
            data = json.loads(r.stdout)
            return self._save(
                "github",
                "GitHub Repository & PRs",
                "connected",
                str(data.get("viewerPermission", "READ")),
                {"repo": data.get("nameWithOwner"), "default_branch": (data.get("defaultBranchRef") or {}).get("name"), "local_checkout": self.dev.is_available()},
            )
        stderr = (r.stderr or "")[:240]
        status = "access_denied" if ("403" in stderr or "not accessible" in stderr.lower()) else "error"
        return self._save(
            "github",
            "GitHub Repository & PRs",
            status,
            "blocked" if status == "access_denied" else "unknown",
            {
                "repo": self.settings.target_repo,
                "stderr": stderr,
                "owner_action": (
                    "Grant GitHub App or CLPA_REPO_READ_TOKEN read/PR access to ishadarinag3-png/crimimal-law-updation-v5-antigravity (never substitute V4)."
                    if status == "access_denied"
                    else ""
                ),
            },
        )

    def check_firebase_config(self) -> Dict[str, Any]:
        cfg_file = self.dev.repo_path / "firebase-applet-config.json"
        if not cfg_file.is_file():
            return self._save("firebase_auth", "Firebase Authentication", "not_found", "read_only", {"error": "firebase-applet-config.json missing"})
        cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
        matches = cfg.get("projectId") == self.settings.firebase_project_id
        return self._save(
            "firebase_auth",
            "Firebase Authentication",
            "configured" if matches else "mismatch",
            "google_sign_in_config_read_only",
            {"projectId": cfg.get("projectId"), "authDomain": cfg.get("authDomain"), "matches_expected": matches, "billing_warning": "Never enable paid billing automatically."},
        )

    def check_firestore_isolation(self) -> Dict[str, Any]:
        rules_file = self.dev.repo_path / "firestore.rules"
        cfg_file = self.dev.repo_path / "firebase-applet-config.json"
        exists_rules = rules_file.is_file()
        db_id = ""
        if cfg_file.is_file():
            db_id = json.loads(cfg_file.read_text(encoding="utf-8")).get("firestoreDatabaseId", "")
        isolated = db_id == self.settings.firestore_database_id
        return self._save(
            "firestore",
            "Firestore Database (Isolated CLPA)",
            "verified_read_only" if (isolated and exists_rules) else "needs_review",
            "read_only_no_direct_prod_writes",
            {"databaseId": db_id, "isolation_match": isolated, "rules_present": exists_rules, "prod_write_gate": "explicit_owner_approval_required"},
        )

    def check_judgment_storage(self) -> Dict[str, Any]:
        self.settings.ensure_dirs()
        pdfs = list(self.settings.downloads_dir.glob("*.pdf"))
        total_bytes = sum(p.stat().st_size for p in pdfs)
        return self._save(
            "judgment_storage",
            "Judgment PDF Storage (Local + SHA-256)",
            "connected",
            "append_verified_pdfs",
            {"pdf_count": len(pdfs), "total_bytes": total_bytes, "path": str(self.settings.downloads_dir)},
        )

    def check_hosting(self) -> Dict[str, Any]:
        url = self.settings.target_website_url
        if not url:
            return self._save(
                "hosting",
                "Website Hosting Provider",
                "not_configured",
                "read_only",
                {"note": "Set LEXAGENT_TARGET_WEBSITE_URL to enable live uptime probes on deployed CLPA URL."},
            )
        try:
            validate_outbound_url(url, (httpx.URL(url).host,), resolve_dns=True)
            with httpx.Client(timeout=8.0, verify=True) as client:
                resp = client.get(url)
            return self._save("hosting", "Website Hosting Provider", "connected" if resp.status_code < 400 else "degraded", "read_only", {"url": url, "status_code": resp.status_code})
        except Exception as exc:
            return self._save("hosting", "Website Hosting Provider", "error", "read_only", {"url": url, "error": redact_secrets(str(exc))[:200]})

    def check_rag_search(self) -> Dict[str, Any]:
        jdg_count = (self.db.query_one("SELECT COUNT(*) AS c FROM judgments") or {"c": 0})["c"]
        fts_count = (self.db.query_one("SELECT COUNT(*) AS c FROM judgments_fts") or {"c": 0})["c"]
        mem_count = (self.db.query_one("SELECT COUNT(*) AS c FROM memory_entries WHERE stale = 0") or {"c": 0})["c"]
        return self._save(
            "search_rag",
            "Search & RAG Infrastructure (FTS5 + TF-IDF)",
            "connected",
            "local_zero_cost",
            {"judgments_indexed": fts_count, "judgments_total": jdg_count, "active_memories": mem_count, "in_sync": jdg_count == fts_count},
        )

    def check_github_actions(self) -> Dict[str, Any]:
        from lexagent.github_dispatch import is_server_dispatch_configured

        server_dispatch = is_server_dispatch_configured()
        wf_dir = Path(__file__).resolve().parent.parent / ".github" / "workflows"
        local_wfs = sorted(p.name for p in wf_dir.glob("*.yml")) if wf_dir.is_dir() else []
        gh_available = bool(shutil.which("gh"))
        remote_runs = []
        gh_note = ""
        if gh_available:
            r = run_safe_command(
                ["gh", "run", "list", "-R", self.settings.target_repo, "--limit", "3", "--json", "workflowName,conclusion,createdAt"],
                self.dev.repo_path if self.dev.repo_path.is_dir() else Path("."),
                timeout_seconds=15,
            )
            if r.returncode == 0 and r.stdout.strip():
                try:
                    remote_runs = json.loads(r.stdout)
                except ValueError:
                    gh_note = "Could not parse gh run list output."
            elif r.stderr:
                gh_note = redact_secrets(r.stderr.strip())[:200]
        else:
            gh_note = "gh CLI not installed in this runtime; remote run list skipped."
        return self._save(
            "github_actions",
            "GitHub Actions (Manual Cloud Worker)",
            "missing_cli" if not gh_available else ("connected" if local_wfs or remote_runs else "pending_push"),
            "server_dispatch_credential_configured" if server_dispatch else "manual_workflow_only",
            {
                "lexagent_workflows": local_wfs,
                "target_repo_recent_runs": remote_runs,
                "server_dispatch_configured": server_dispatch,
                "gh_cli_available": gh_available,
                **({"note": gh_note} if gh_note else {}),
            },
        )

    def check_health_monitor(self) -> Dict[str, Any]:
        integrity = self.db.integrity_check()
        return self._save(
            "health_monitor",
            "Website & System Health Monitor",
            "connected" if integrity["sqlite_ok"] and integrity["audit_chain"]["ok"] else "degraded",
            "read_only",
            integrity,
        )

    def check_telegram(self) -> Dict[str, Any]:
        if not self.settings.telegram_bot_token:
            return self._save(
                "telegram",
                "Private Telegram Bot",
                "not_configured",
                "owner_id_locked",
                {"note": "Set TELEGRAM_BOT_TOKEN and TELEGRAM_ALLOWED_USER_ID to activate private iPhone bot control."},
            )
        try:
            url = f"https://api.telegram.org/bot{self.settings.telegram_bot_token}/getMe"
            with httpx.Client(timeout=8.0, verify=True) as client:
                resp = client.get(url)
            if resp.status_code == 200 and resp.json().get("ok"):
                bot = resp.json().get("result", {})
                return self._save(
                    "telegram",
                    "Private Telegram Bot",
                    "connected",
                    "owner_id_locked",
                    {"username": bot.get("username"), "owner_id_configured": bool(self.settings.telegram_allowed_user_id)},
                )
            return self._save("telegram", "Private Telegram Bot", "error", "owner_id_locked", {"status_code": resp.status_code})
        except Exception as exc:
            return self._save("telegram", "Private Telegram Bot", "error", "owner_id_locked", {"error": redact_secrets(str(exc))[:200]})

    def check_antigravity_sdk(self) -> Dict[str, Any]:
        rep = sdk_capabilities_report(self.settings)
        status = "ready" if rep["live_sdk_execution_ready"] else ("installed_needs_key" if rep["sdk_installed"] else "missing")
        return self._save("antigravity_sdk", "Google Antigravity SDK", status, "least_privilege_policy", rep)
