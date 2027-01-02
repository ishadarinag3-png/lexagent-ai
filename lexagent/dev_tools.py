"""Autonomous software development tools: repo mapping, isolated Git worktrees, safe editing, security scanning, and PRs."""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

from lexagent.config import Settings
from lexagent.security import (
    CommandResult,
    SECRET_PATTERNS,
    SecurityError,
    redact_secrets,
    resolve_safe_path,
    run_safe_command,
    scan_untrusted_text,
)

IGNORE_DIRS = {".git", "node_modules", ".next", ".venv", "__pycache__", "dist", ".pytest_cache"}

_NETWORK_ENV_KEYS = (
    "HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "NO_PROXY",
    "https_proxy", "http_proxy", "all_proxy", "no_proxy",
    "SSL_CERT_FILE", "GIT_SSL_CAINFO", "NODE_EXTRA_CA_CERTS",
)


def _network_env() -> Dict[str, str]:
    """Proxy/CA settings for git/gh network calls.

    run_safe_command scrubs the environment; without the host proxy and CA
    bundle, HTTPS to GitHub fails TLS in proxied environments. Only these
    non-secret routing variables are forwarded.
    """
    return {k: os.environ[k] for k in _NETWORK_ENV_KEYS if os.environ.get(k)}

_SECRET_FILE_RE = re.compile(
    r"(^\.env(\..+)?$|\.secret$|\.pem$|\.key$|^id_rsa|^credentials(\.json)?$|\.p12$|\.pfx$)", re.I
)


def _is_secret_filename(name: str) -> bool:
    if name == ".env.example":
        return False
    return bool(_SECRET_FILE_RE.search(name))


def _inside(root: Path, p: Path) -> bool:
    try:
        p.resolve().relative_to(root.resolve())
        return True
    except (ValueError, OSError):
        return False


# Strong secret signatures scanned in staged diffs before any commit.
_STAGED_SECRET_PATTERNS = [
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\b(gh[pousr]_[0-9A-Za-z_]{20,}|github_pat_[0-9A-Za-z_]{20,})")),
    ("google_api_key", re.compile(r"AIza[0-9A-Za-z_\-]{25,}")),
    ("lexagent_token", re.compile(r"\b(lex|lxs)_[A-Za-z0-9_\-]{20,}")),
    ("bearer_token", re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{24,}")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}")),
    ("generic_secret_assignment", re.compile(r"(?i)(api[_-]?key|secret|password|token)\s*[:=]\s*['\"][A-Za-z0-9._\-/+]{20,}['\"]")),
]


class DevWorkspace:
    """Sandboxed interface to the target LegalTech GitHub repository."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.repo_path = settings.target_repo_path

    def is_available(self) -> bool:
        return (self.repo_path / ".git").exists()

    def map_repository(self, max_files: int = 300) -> Dict[str, Any]:
        if not self.repo_path.is_dir():
            return {"ok": False, "error": f"Target repository not found at {self.repo_path}"}
        files: List[str] = []
        counts_by_ext: Dict[str, int] = {}
        total_bytes = 0
        for p in sorted(self.repo_path.rglob("*")):
            if any(part in IGNORE_DIRS for part in p.parts):
                continue
            if not p.is_file():
                continue
            rel = p.relative_to(self.repo_path).as_posix()
            ext = p.suffix.lower() or "<none>"
            counts_by_ext[ext] = counts_by_ext.get(ext, 0) + 1
            try:
                total_bytes += p.stat().st_size
            except OSError:
                pass
            if len(files) < max_files:
                files.append(rel)

        pkg: Dict[str, Any] = {}
        pkg_path = self.repo_path / "package.json"
        if pkg_path.is_file():
            try:
                raw = json.loads(pkg_path.read_text(encoding="utf-8"))
                pkg = {
                    "name": raw.get("name"),
                    "version": raw.get("version"),
                    "scripts": raw.get("scripts", {}),
                    "dependency_count": len(raw.get("dependencies", {})),
                    "dev_dependency_count": len(raw.get("devDependencies", {})),
                }
            except json.JSONDecodeError:
                pass

        branch = ""
        head = ""
        if self.is_available():
            br = run_safe_command(["git", "rev-parse", "--abbrev-ref", "HEAD"], self.repo_path, timeout_seconds=15)
            hd = run_safe_command(["git", "rev-parse", "--short", "HEAD"], self.repo_path, timeout_seconds=15)
            branch = br.stdout.strip() if br.returncode == 0 else ""
            head = hd.stdout.strip() if hd.returncode == 0 else ""

        return {
            "ok": True,
            "repo": self.settings.target_repo,
            "path": str(self.repo_path),
            "branch": branch,
            "head": head,
            "total_files_sampled": len(files),
            "total_bytes": total_bytes,
            "counts_by_ext": dict(sorted(counts_by_ext.items(), key=lambda kv: -kv[1])[:12]),
            "package": pkg,
            "files": files,
        }

    def list_tree(self, subdir: str = "") -> Dict[str, Any]:
        target = self.repo_path if not subdir else resolve_safe_path(self.repo_path, subdir, allow_protected=True)
        if not target.is_dir():
            return {"ok": False, "error": "Directory not found."}
        entries = []
        for child in sorted(target.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
            if child.name in IGNORE_DIRS:
                continue
            if child.is_symlink() and not _inside(self.repo_path, child):
                continue
            entries.append(
                {
                    "name": child.name,
                    "path": child.relative_to(self.repo_path).as_posix(),
                    "type": "dir" if child.is_dir() else "file",
                    "size": child.stat().st_size if child.is_file() else 0,
                }
            )
        return {"ok": True, "path": subdir or "/", "entries": entries}

    def read_file(self, relative_path: str, max_bytes: int = 80_000) -> Dict[str, Any]:
        target = resolve_safe_path(self.repo_path, relative_path, allow_protected=True)
        if _is_secret_filename(target.name):
            raise SecurityError("Reading secret files is forbidden.", code="secret_access_blocked")
        if not target.is_file():
            return {"ok": False, "error": f"File not found: {relative_path}"}
        data = target.read_bytes()[:max_bytes]
        text = data.decode("utf-8", errors="replace")
        scan = scan_untrusted_text(text, source=f"repo:{relative_path}")
        return {
            "ok": True,
            "path": relative_path,
            "bytes": len(data),
            "content": redact_secrets(text),
            "injection_safe": scan.safe,
            "injection_findings": scan.findings,
        }

    def search_code(self, pattern: str, max_hits: int = 40) -> Dict[str, Any]:
        if not pattern or len(pattern) > 120:
            return {"ok": False, "error": "Invalid search pattern."}
        try:
            rx = re.compile(pattern, re.I)
        except re.error as exc:
            return {"ok": False, "error": f"Invalid regex: {exc}"}
        hits: List[Dict[str, Any]] = []
        for p in sorted(self.repo_path.rglob("*")):
            if any(part in IGNORE_DIRS for part in p.parts) or not p.is_file():
                continue
            if not _inside(self.repo_path, p):
                continue  # symlink escape
            if p.suffix.lower() not in {".ts", ".tsx", ".js", ".jsx", ".mjs", ".json", ".md", ".rules", ".css", ".yml", ".yaml", ".py"}:
                continue
            if _is_secret_filename(p.name):
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for idx, line in enumerate(text.splitlines(), 1):
                if rx.search(line):
                    hits.append(
                        {
                            "path": p.relative_to(self.repo_path).as_posix(),
                            "line": idx,
                            "snippet": redact_secrets(line.strip()[:200]),
                        }
                    )
                    if len(hits) >= max_hits:
                        return {"ok": True, "hits": hits, "truncated": True}
        return {"ok": True, "hits": hits, "truncated": False}

    def create_worktree(self, branch_name: str, base_ref: str = "HEAD") -> Path:
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/\-]{2,80}", branch_name):
            raise SecurityError("Invalid Git branch name.", code="invalid_branch")
        if branch_name in {"main", "master"}:
            raise SecurityError("Agents cannot create a worktree targeting main/master directly.", code="cmd_blocked")
        wt_dir = self.settings.worktrees_dir / branch_name.replace("/", "__")
        if wt_dir.exists():
            return wt_dir
        wt_dir.parent.mkdir(parents=True, exist_ok=True)
        res = run_safe_command(
            ["git", "worktree", "add", "-b", branch_name, str(wt_dir), base_ref],
            self.repo_path,
            timeout_seconds=30,
        )
        if res.returncode != 0:
            raise RuntimeError(f"git worktree add failed: {res.stderr or res.stdout}")
        return wt_dir

    def remove_worktree(self, wt_dir: Path) -> None:
        if wt_dir.exists():
            run_safe_command(["git", "worktree", "remove", str(wt_dir)], self.repo_path, timeout_seconds=30)

    def edit_file_in_worktree(self, wt_dir: Path, relative_path: str, old_text: str, new_text: str) -> Dict[str, Any]:
        target = resolve_safe_path(wt_dir, relative_path, allow_protected=False)
        if not target.is_file():
            raise FileNotFoundError(f"File not found in worktree: {relative_path}")
        original = target.read_text(encoding="utf-8")
        count = original.count(old_text)
        if count != 1:
            return {"ok": False, "error": f"Expected exactly 1 match for old_text, found {count}."}
        updated = original.replace(old_text, new_text, 1)
        target.write_text(updated, encoding="utf-8")
        return {"ok": True, "path": relative_path, "changed_bytes": len(updated) - len(original)}

    def write_new_file_in_worktree(self, wt_dir: Path, relative_path: str, content: str) -> Dict[str, Any]:
        """Create a new file in a worktree; refuse overwrite, secrets and protected paths."""
        target = resolve_safe_path(wt_dir, relative_path, allow_protected=False)
        if _is_secret_filename(target.name):
            raise SecurityError("Writing secret files is forbidden.", code="secret_access_blocked")
        if target.exists():
            return {"ok": False, "error": f"File already exists: {relative_path}"}
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return {"ok": True, "path": relative_path, "bytes": len(content.encode("utf-8"))}

    def git_diff(self, target_dir: Optional[Path] = None) -> Dict[str, Any]:
        cwd = target_dir or self.repo_path
        st = run_safe_command(["git", "status", "--short"], cwd, timeout_seconds=15)
        df = run_safe_command(["git", "diff"], cwd, timeout_seconds=20)
        return {
            "ok": df.returncode == 0,
            "status": st.stdout.strip(),
            "diff": redact_secrets(df.stdout[:30_000]),
            "stderr": df.stderr.strip(),
        }

    def run_check(self, args: List[str], cwd: Optional[Path] = None, timeout_seconds: float = 120.0) -> CommandResult:
        return run_safe_command(args, cwd or self.repo_path, timeout_seconds=timeout_seconds)

    def scan_security(self, target_dir: Optional[Path] = None) -> Dict[str, Any]:
        """Static security scan: secret leaks, dangerous sinks, disabled TLS, eslint/config conflicts."""
        root = target_dir or self.repo_path
        findings: List[Dict[str, Any]] = []
        risk_patterns = [
            ("high", "tls_disabled", re.compile(r"rejectUnauthorized\s*:\s*false|verify\s*=\s*False|NODE_TLS_REJECT_UNAUTHORIZED\s*=\s*['\"]?0")),
            ("high", "eval_or_exec", re.compile(r"\beval\s*\(|new\s+Function\s*\(|shell\s*=\s*True")),
            ("medium", "dangerously_set_html", re.compile(r"dangerouslySetInnerHTML")),
            ("medium", "public_secret_prefix", re.compile(r"NEXT_PUBLIC_[A-Z0-9_]*(KEY|SECRET|TOKEN)")),
            ("low", "eslint_ignore_build", re.compile(r"ignoreDuringBuilds\s*:\s*true")),
        ]
        files_scanned = 0
        for p in sorted(root.rglob("*")):
            if any(part in IGNORE_DIRS for part in p.parts) or not p.is_file():
                continue
            if not _inside(root, p):
                continue  # symlink escape
            if p.suffix.lower() not in {".ts", ".tsx", ".js", ".jsx", ".mjs", ".py", ".yml", ".yaml", ".json"}:
                continue
            if p.name == "package-lock.json" or p.name.endswith(".map"):
                continue
            if _is_secret_filename(p.name):
                findings.append({"severity": "high", "rule": "committed_secret_file", "path": p.relative_to(root).as_posix(), "line": 0})
                continue
            files_scanned += 1
            try:
                content = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            rel = p.relative_to(root).as_posix()
            # Firebase web apiKey in firebase-applet-config.json is a public client identifier, not a server secret.
            skip_secret = rel in {"firebase-applet-config.json"}
            for idx, line in enumerate(content.splitlines(), 1):
                if not skip_secret and rel != "lexagent/security.py":
                    for spat in SECRET_PATTERNS[:5]:  # strong token signatures
                        if spat.search(line) and "MY_GEMINI_API_KEY" not in line and "REDACTED" not in line:
                            findings.append({"severity": "critical", "rule": "potential_secret_leak", "path": rel, "line": idx})
                            break
                for sev, rule, rx in risk_patterns:
                    if rule == "public_secret_prefix" and rel in {"lib/env.ts", "tests/unit/isolation-and-env.test.ts"}:
                        continue
                    if rx.search(line):
                        findings.append({"severity": sev, "rule": rule, "path": rel, "line": idx})
        # Also detect duplicate ESLint config files (flat + legacy).
        if (root / "eslint.config.mjs").is_file() and (root / ".eslintrc.json").is_file():
            findings.append(
                {
                    "severity": "low",
                    "rule": "dual_eslint_config",
                    "path": ".eslintrc.json",
                    "line": 1,
                    "note": "Both eslint.config.mjs (ESLint 9 flat) and legacy .eslintrc.json exist.",
                }
            )
        summary_counts: Dict[str, int] = {}
        for f in findings:
            summary_counts[f["severity"]] = summary_counts.get(f["severity"], 0) + 1
        return {
            "ok": True,
            "files_scanned": files_scanned,
            "findings_count": len(findings),
            "counts_by_severity": summary_counts,
            "findings": findings[:80],
        }

    def list_github_prs_and_runs(self) -> Dict[str, Any]:
        if not shutil.which("gh"):
            return {
                "status": "missing_cli",
                "gh_cli_available": False,
                "prs": [],
                "runs": [],
                "errors": ["gh CLI not installed in this runtime."],
            }
        prs = run_safe_command(
            ["gh", "pr", "list", "-R", self.settings.target_repo, "--state", "all", "--limit", "10", "--json", "number,title,state,headRefName,baseRefName,url"],
            self.repo_path,
            timeout_seconds=20,
        )
        runs = run_safe_command(
            ["gh", "run", "list", "-R", self.settings.target_repo, "--limit", "10", "--json", "databaseId,workflowName,status,conclusion,createdAt,headBranch"],
            self.repo_path,
            timeout_seconds=20,
        )
        return {
            "status": "connected" if (prs.returncode == 0 or runs.returncode == 0) else "error",
            "gh_cli_available": True,
            "prs": json.loads(prs.stdout) if prs.returncode == 0 and prs.stdout.strip() else [],
            "runs": json.loads(runs.stdout) if runs.returncode == 0 and runs.stdout.strip() else [],
            "errors": [e for e in (prs.stderr.strip(), runs.stderr.strip()) if e],
        }

    def scan_staged_diff(self, wt_dir: Path) -> Dict[str, Any]:
        """Scan staged filenames + added lines for secret signatures; block on any hit."""
        names = run_safe_command(["git", "diff", "--cached", "--name-only"], wt_dir, timeout_seconds=20)
        findings: List[Dict[str, Any]] = []
        for rel in names.stdout.splitlines():
            rel = rel.strip()
            if rel and _is_secret_filename(Path(rel).name):
                findings.append({"rule": "secret_filename", "path": rel})
        diff = run_safe_command(["git", "diff", "--cached", "--unified=0"], wt_dir, timeout_seconds=30, redact_output=False, max_output_chars=2_000_000)
        current = ""
        for line in diff.stdout.splitlines():
            if line.startswith("+++ b/"):
                current = line[6:]
                continue
            if not line.startswith("+") or line.startswith("+++"):
                continue
            added = line[1:]
            if "REDACTED" in added or "example" in current.lower():
                continue
            for rule, rx in _STAGED_SECRET_PATTERNS:
                if rx.search(added):
                    findings.append({"rule": rule, "path": current})
                    break
        return {"ok": not findings, "findings": findings[:20]}

    def commit_and_open_pr(
        self,
        wt_dir: Path,
        branch_name: str,
        commit_message: str,
        pr_title: str,
        pr_body: str,
        base_branch: str = "main",
        files: Optional[List[str]] = None,
        draft: bool = True,
    ) -> Dict[str, Any]:
        """Commit strictly on feature branch, push (never main), and open a draft PR via gh."""
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/\-]{2,80}", branch_name or "") or ":" in branch_name:
            raise SecurityError("Invalid branch name.", code="invalid_branch")
        if branch_name in {"main", "master"} or base_branch == branch_name:
            raise SecurityError("Refusing commit/push to main/master.", code="cmd_blocked")
        if files:
            for rel in files:
                if _is_secret_filename(Path(rel).name):
                    raise SecurityError(f"Refusing to commit secret file '{rel}'.", code="secret_access_blocked")
                resolve_safe_path(wt_dir, rel, allow_protected=True)
        add_cmd = ["git", "add", "--"] + (files if files else ["."])
        r_add = run_safe_command(add_cmd, wt_dir, timeout_seconds=20)
        if r_add.returncode != 0:
            return {"ok": False, "step": "git_add", "error": r_add.stderr}
        scan = self.scan_staged_diff(wt_dir)
        if not scan["ok"]:
            run_safe_command(["git", "restore", "--staged", "."], wt_dir, timeout_seconds=20)
            return {"ok": False, "step": "secret_scan", "error": "Secret scanning blocked commit.", "findings": scan["findings"]}
        staged = run_safe_command(["git", "diff", "--cached", "--quiet"], wt_dir, timeout_seconds=20)
        if staged.returncode == 1:
            r_com = run_safe_command(["git", "commit", "-m", commit_message], wt_dir, timeout_seconds=20)
            if r_com.returncode != 0:
                return {"ok": False, "step": "git_commit", "error": r_com.stderr or r_com.stdout}
        elif staged.returncode != 0:
            return {"ok": False, "step": "git_diff_cached", "error": staged.stderr or staged.stdout}
        # returncode 0: nothing staged (already committed on a retry) — proceed to push/PR.
        r_push = run_safe_command(["git", "push", "-u", "origin", branch_name], wt_dir,
                                  timeout_seconds=60, extra_env=_network_env())
        if r_push.returncode != 0:
            return {"ok": False, "step": "git_push", "error": r_push.stderr or r_push.stdout}
        if not shutil.which("gh"):
            return {
                "ok": False,
                "status": "missing_cli",
                "gh_cli_available": False,
                "step": "gh_pr_create",
                "branch": branch_name,
                "error": "gh CLI not installed in this runtime.",
            }
        r_pr = run_safe_command(
            [
                "gh", "pr", "create",
                *(["--draft"] if draft else []),
                "-R", self.settings.target_repo,
                "--base", base_branch,
                "--head", branch_name,
                "--title", pr_title,
                "--body", pr_body,
            ],
            wt_dir,
            timeout_seconds=60,
            extra_env=_network_env(),
        )
        if r_pr.returncode != 0:
            return {"ok": False, "step": "gh_pr_create", "error": r_pr.stderr or r_pr.stdout}
        return {"ok": True, "branch": branch_name, "pr_url": r_pr.stdout.strip()}
