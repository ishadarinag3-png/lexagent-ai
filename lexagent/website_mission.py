"""Deterministic autonomous website-repair missions for the V5 target repo.

Closed catalog only: an owner instruction naming a catalog mission runs a
fixed Chief DAG whose specialists execute registered DevWorkspace tools
(map, read, search, worktree, edit, write-new, checks, security scan,
commit + draft PR). No model calls, no generated commands, no arbitrary
file edits: every edit, check argv and PR text is pinned in the catalog.

Interpreter checks (bun/npm) are arbitrary-code execution, so they run
only through validate_command(allow_interpreters=True) — the explicit
owner-approval gate in lexagent/security.py, which this module does not
modify. Submitting a catalog mission as the owner is that approval, and
only the fixed catalog argv lists below can ever run.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from lexagent.security import redact_secrets, validate_command

MISSION_ID = "v5-seo-canonical-fail-closed-v1"
MISSION_BRANCH = "lexagent/seo-canonical-fail-closed-20261230"
MISSION_BASE_BRANCH = "review/v5-pr20-mission-20261230"
MISSION_FILES = ["lib/seo.ts", "app/robots.ts", "app/sitemap.ts", "tests/unit/seo-canonical.test.ts"]

_SEO_OLD = """export function getCanonicalSiteUrl(
  env: Record<string, string | undefined> = process.env
): string {
  const raw = env.APP_URL?.trim();
  if (raw) {
    try {
      const parsed = new URL(raw);
      if (parsed.protocol === 'https:' || parsed.protocol === 'http:') {
        return parsed.origin;
      }
    } catch {
      // fall through
    }
  }
  return 'http://127.0.0.1:8080';
}"""

_SEO_NEW = """const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '::1', '[::1]']);

/**
 * Canonical public origin, or null when APP_URL is missing/invalid.
 * Fail closed: never advertise a loopback or insecure origin to crawlers.
 * https is required except for loopback development; URLs carrying
 * userinfo are rejected instead of silently stripped.
 */
export function getCanonicalSiteUrl(
  env: Record<string, string | undefined> = process.env
): string | null {
  const raw = env.APP_URL?.trim();
  if (!raw) return null;
  let parsed: URL;
  try {
    parsed = new URL(raw);
  } catch {
    return null;
  }
  if (parsed.username || parsed.password) return null;
  if (parsed.protocol === 'https:') return parsed.origin;
  if (parsed.protocol === 'http:' && LOOPBACK_HOSTS.has(parsed.hostname)) {
    return parsed.origin;
  }
  return null;
}"""

_ROBOTS_OLD = """  const base = getCanonicalSiteUrl();
  return {"""
_ROBOTS_NEW = """  const base = getCanonicalSiteUrl();
  if (!base) {
    // Indexing requested but no valid canonical origin: fail closed.
    return { rules: { userAgent: '*', disallow: '/' } };
  }
  return {"""

_SITEMAP_OLD = """  const base = getCanonicalSiteUrl();
  const lastModified = new Date();"""
_SITEMAP_NEW = """  const base = getCanonicalSiteUrl();
  if (!base) return [];
  const lastModified = new Date();"""

_TEST_FILE = """import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { getCanonicalSiteUrl } from '../../lib/seo';

describe('getCanonicalSiteUrl fails closed', () => {
  it('returns null when APP_URL is missing or blank', () => {
    assert.equal(getCanonicalSiteUrl({}), null);
    assert.equal(getCanonicalSiteUrl({ APP_URL: '   ' }), null);
  });

  it('returns null for placeholder or unparseable APP_URL', () => {
    assert.equal(getCanonicalSiteUrl({ APP_URL: 'your-app-url' }), null);
    assert.equal(getCanonicalSiteUrl({ APP_URL: 'https://' }), null);
  });

  it('accepts a valid https origin and strips path/query', () => {
    assert.equal(
      getCanonicalSiteUrl({ APP_URL: 'https://academy.example/courses?x=1' }),
      'https://academy.example'
    );
  });

  it('rejects plain http for non-loopback hosts', () => {
    assert.equal(getCanonicalSiteUrl({ APP_URL: 'http://academy.example' }), null);
  });

  it('allows http only for loopback development', () => {
    assert.equal(
      getCanonicalSiteUrl({ APP_URL: 'http://127.0.0.1:8080' }),
      'http://127.0.0.1:8080'
    );
    assert.equal(
      getCanonicalSiteUrl({ APP_URL: 'http://localhost:3000' }),
      'http://localhost:3000'
    );
  });

  it('rejects userinfo instead of silently stripping it', () => {
    assert.equal(
      getCanonicalSiteUrl({ APP_URL: 'https://academy.example@evil.example/' }),
      null
    );
    assert.equal(
      getCanonicalSiteUrl({ APP_URL: 'https://user:pass@academy.example/' }),
      null
    );
  });

  it('rejects non-http(s) schemes', () => {
    assert.equal(getCanonicalSiteUrl({ APP_URL: 'ftp://academy.example' }), null);
    assert.equal(getCanonicalSiteUrl({ APP_URL: 'javascript:alert(1)' }), null);
  });
});
"""

# Fixed check catalog: (name, argv, timeout_seconds, required)
MISSION_CHECKS = [
    ("unit_tests", ["bun", "test", "tests/unit"], 600, True),
    ("typecheck", ["bun", "run", "typecheck"], 300, True),
    ("lint", ["bun", "run", "lint"], 600, True),
    ("build", ["bun", "run", "build"], 900, True),
]
MISSION_INSTALL = ["bun", "install", "--frozen-lockfile", "--ignore-scripts"]


@dataclass(frozen=True)
class Mission:
    id: str
    words: Tuple[str, ...]  # all must appear when the id is not named
    branch: str
    base_branch: str
    inspect_path: str
    defects: Dict[str, Callable[[str], bool]]
    symbol: str
    repair: Tuple[str, str, str]  # path, old, new
    test_path: str
    test_body: str
    integrate: Tuple[Tuple[str, str, str], ...]
    commit: str
    title: str
    body: str  # one line: the command gate rejects newlines and shell metacharacters
    requires_public_exposure_approval: bool = False

    @property
    def files(self) -> List[str]:
        return list(dict.fromkeys([self.repair[0], *(e[0] for e in self.integrate), self.test_path]))

    @property
    def checks(self):
        return [("targeted_test", ["bun", "test", self.test_path], 180, True), *MISSION_CHECKS]


_SEO_BODY = (
    "This draft was created by an AI agent (OpenHands LexAgent) on behalf of the owner. "
    "Fail closed on a missing or invalid APP_URL canonical origin in robots and sitemap. Draft only, no merge."
)

_DEMO_TEST = """import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { NextRequest } from 'next/server';
import { middleware } from '../../middleware';

const source = readFileSync(new URL('../../public/demo/app.mjs', import.meta.url), 'utf8');
const imports = [...source.matchAll(/from '\\.\\/([\\w-]+\\.mjs)'/g)].map((match) => match[1]);
const get = async (name: string) => (await middleware(new NextRequest(`http://localhost/demo/${name}`))).status;

describe('static demonstration assets', () => {
  it('serves every module the demo page imports', async () => {
    assert.ok(imports.includes('data.mjs'));
    for (const name of imports) assert.equal(await get(name), 200, name);
  });

  it('keeps the deployment config private', async () => {
    assert.equal(await get('vercel.json'), 404);
  });
});
"""

MISSIONS: Tuple[Mission, ...] = (
    Mission(
        id=MISSION_ID, words=("seo", "canonical", "repair"), branch=MISSION_BRANCH,
        base_branch=MISSION_BASE_BRANCH, inspect_path="lib/seo.ts",
        defects={"loopback_fallback": lambda c: "http://127.0.0.1:8080" in c,
                 "http_accepted": lambda c: "parsed.protocol === 'http:'" in c,
                 "userinfo_not_rejected": lambda c: "parsed.username" not in c},
        symbol=r"getCanonicalSiteUrl", repair=("lib/seo.ts", _SEO_OLD, _SEO_NEW),
        test_path="tests/unit/seo-canonical.test.ts", test_body=_TEST_FILE,
        integrate=(("app/robots.ts", _ROBOTS_OLD, _ROBOTS_NEW), ("app/sitemap.ts", _SITEMAP_OLD, _SITEMAP_NEW)),
        commit="fix(seo): fail closed on invalid APP_URL canonical origin",
        title="V5 SEO: fail closed on invalid APP_URL (LexAgent autonomous mission)", body=_SEO_BODY,
    ),
    Mission(
        id="v5-demo-data-module-v1", words=("demo", "data module", "repair"),
        branch="lexagent/demo-data-module-20261230",
        base_branch="release-lexagent-v204-verification-20261230", inspect_path="middleware.ts",
        defects={"demo_data_module_blocked": lambda c: "/^\\/demo\\/data\\.mjs$/i" in c},
        symbol=r"data\.mjs", repair=("middleware.ts", "  /^\\/demo\\/data\\.mjs$/i,\n", ""),
        test_path="tests/unit/demo-assets.test.ts", test_body=_DEMO_TEST, integrate=(),
        commit="fix(demo): serve the data module the public demonstration imports",
        title="V5: make the public safe demonstration load again (LexAgent mission)",
        body=(
            "This draft was created by an AI agent (OpenHands LexAgent running a reviewed fixed recipe) on behalf of the owner. "
            "Problem: the demonstration page linked from Advanced Practice imports data.mjs, but middleware answered 404 for it, "
            "so the page could not start. Fix: remove that one blocked path. vercel.json stays blocked. "
            "Please confirm before merging: this makes the generated demonstration data, including draft curriculum workspaces, "
            "publicly readable, which docs/phases/PHASES-30-40-DEMONSTRATION.md describes as intended. No merge, no deployment."
        ),
        requires_public_exposure_approval=True,
    ),
)
_BY_ID = {m.id: m for m in MISSIONS}


def _find_mission(instruction: str) -> Optional[Mission]:
    text = instruction.lower()
    return next((m for m in MISSIONS if m.id in text), None) or next(
        (m for m in MISSIONS if all(w in text for w in m.words)), None)


def is_mission_instruction(instruction: str) -> bool:
    return _find_mission(instruction) is not None


def mission_plan(instruction: str) -> Dict[str, Any]:
    mission = _find_mission(instruction)
    tasks = [
        {"key": "arch", "agent": "software-architect", "title": "Map V5 repository architecture", "kind": "map_repo", "depends_on": []},
        {"key": "inspect", "agent": "backend-dev", "title": "Inspect and reproduce the catalog defect", "kind": "mission_inspect", "depends_on": ["arch"]},
        {"key": "repair", "agent": "debugging-repair", "title": f"Create isolated worktree, repair {mission.repair[0]}, add regression test", "kind": "mission_repair", "depends_on": ["inspect"]},
        {"key": "integrate", "agent": "frontend-dev", "title": "Apply the dependent edits and record the diff", "kind": "mission_integrate", "depends_on": ["repair"]},
        {"key": "qa", "agent": "qa-testing", "title": "Run real targeted/unit/typecheck/lint/build checks", "kind": "mission_qa", "depends_on": ["integrate"]},
        {"key": "sec", "agent": "cybersecurity", "title": "Security scan of mission worktree and diff", "kind": "mission_security", "depends_on": ["integrate"]},
        {"key": "pr", "agent": "devops-deployment", "title": "Commit, push isolated branch, open draft PR", "kind": "mission_pr", "depends_on": ["qa", "sec"]},
        {"key": "audit", "agent": "independent-auditor", "title": "Independent audit and verification", "kind": "independent_audit",
         "depends_on": ["arch", "inspect", "repair", "integrate", "qa", "sec", "pr"]},
    ]
    for task in tasks:
        task["input"] = {"mission": mission.id}
        if task["kind"] == "mission_pr" and mission.requires_public_exposure_approval:
            task["requires_approval"] = True
            task["approval_reason"] = (
                "Exposes draft curriculum workspaces publicly via /demo/data.mjs; "
                "explicit owner approval is required before preparing this draft PR."
            )
    return {
        "instruction": redact_secrets(instruction),
        "selected_agents": ["chief-supervisor"] + [t["agent"] for t in tasks],
        "tasks": tasks,
    }


def _run_owner_approved(argv: List[str], cwd: Path, timeout: float) -> Dict[str, Any]:
    """Run one fixed catalog argv through the owner-approval interpreter gate."""
    cmd = validate_command(argv, allow_interpreters=True)
    env = {k: v for k, v in os.environ.items()
           if k in {"PATH", "HOME", "LANG", "LC_ALL", "TERM", "USER", "TMPDIR"}}
    env.update({"CI": "true", "NEXT_TELEMETRY_DISABLED": "1", "GIT_TERMINAL_PROMPT": "0"})
    try:
        proc = subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True,
                              text=True, timeout=timeout, shell=False, check=False)
        return {"argv": cmd, "returncode": proc.returncode,
                "stdout_tail": redact_secrets(proc.stdout[-4000:]),
                "stderr_tail": redact_secrets(proc.stderr[-2000:])}
    except subprocess.TimeoutExpired:
        return {"argv": cmd, "returncode": 124, "stdout_tail": "", "stderr_tail": "timeout"}


def register_mission_handlers(chief: Any) -> None:
    """Bind catalog mission kinds to a ChiefSupervisor instance."""
    state: Dict[str, Any] = {}

    async def inspect(task: Dict[str, Any]) -> Dict[str, Any]:
        mission = _BY_ID[(task.get("input") or {}).get("mission", MISSION_ID)]
        import asyncio
        dev = chief.dev
        if not dev.is_available():
            return {"ok": False, "retryable": False, "error": "Target V5 repository not cloned locally."}
        read = await asyncio.to_thread(dev.read_file, mission.inspect_path)
        search = await asyncio.to_thread(dev.search_code, mission.symbol, 20)
        content = read.get("content", "")
        defect = {name: check(content) for name, check in mission.defects.items()}
        state["base_head"] = dev.map_repository(1).get("head", "")
        ok = read.get("ok") and all(defect.values())
        return {"ok": bool(ok), "retryable": False, "mission": mission.id,
                "mode": "deterministic", "defect_reproduced_statically": defect,
                "callers": [h["path"] for h in search.get("hits", [])],
                "base_head": state["base_head"],
                "error": "" if ok else "Catalog defect not present at target head; refusing to edit."}

    async def repair(task: Dict[str, Any]) -> Dict[str, Any]:
        mission = _BY_ID[(task.get("input") or {}).get("mission", MISSION_ID)]
        import asyncio
        dev = chief.dev
        wt = await asyncio.to_thread(dev.create_worktree, mission.branch, "HEAD")
        state["worktree"] = wt
        path, old, new = mission.repair
        edit = await asyncio.to_thread(dev.edit_file_in_worktree, wt, path, old, new)
        if not edit.get("ok"):
            current = (wt / path).read_text(encoding="utf-8")
            if old in current:
                return {"ok": False, "retryable": False, "step": f"edit_{path}", **edit}
            edit = {"ok": True, "already_applied": True}
        write = await asyncio.to_thread(dev.write_new_file_in_worktree, wt,
                                        mission.test_path, mission.test_body)
        if not write.get("ok"):
            existing = wt / mission.test_path
            if not existing.is_file() or existing.read_text(encoding="utf-8") != mission.test_body:
                return {"ok": False, "retryable": False, "step": "write_test", **write}
            write = {"ok": True, "already_applied": True}
        return {"ok": True, "mission": mission.id, "mode": "deterministic",
                "branch": mission.branch, "worktree": str(wt),
                "files": [path, mission.test_path]}

    async def integrate(task: Dict[str, Any]) -> Dict[str, Any]:
        mission = _BY_ID[(task.get("input") or {}).get("mission", MISSION_ID)]
        import asyncio
        dev, wt = chief.dev, state.get("worktree")
        if wt is None:
            return {"ok": False, "retryable": False, "error": "Mission worktree missing (repair step did not run)."}
        for path, old, new in mission.integrate:
            edit = await asyncio.to_thread(dev.edit_file_in_worktree, wt, path, old, new)
            if not edit.get("ok") and new not in (wt / path).read_text(encoding="utf-8"):
                return {"ok": False, "retryable": False, "step": f"edit_{path}", **edit}
        diff = await asyncio.to_thread(dev.git_diff, wt)
        state["diff_sha256"] = hashlib.sha256(diff.get("diff", "").encode()).hexdigest()
        return {"ok": True, "mission": mission.id, "mode": "deterministic",
                "files": mission.files, "git_status": diff.get("status", ""),
                "diff_sha256": state["diff_sha256"]}

    async def qa(task: Dict[str, Any]) -> Dict[str, Any]:
        mission = _BY_ID[(task.get("input") or {}).get("mission", MISSION_ID)]
        import asyncio
        wt = state.get("worktree")
        if wt is None:
            return {"ok": False, "retryable": False, "error": "Mission worktree missing."}
        results: List[Dict[str, Any]] = []
        if not (wt / "node_modules").is_dir():
            install = await asyncio.to_thread(_run_owner_approved, MISSION_INSTALL, wt, 600)
            results.append({"name": "install_deps", "required": True, **install})
            if install["returncode"] != 0:
                return {"ok": False, "retryable": False, "checks": results,
                        "error": "Dependency install failed."}
        for name, argv, timeout, required in mission.checks:
            res = await asyncio.to_thread(_run_owner_approved, argv, wt, timeout)
            results.append({"name": name, "required": required, **res})
        failed = [r["name"] for r in results if r["required"] and r["returncode"] != 0]
        return {"ok": not failed, "retryable": False, "mission": mission.id,
                "mode": "deterministic", "checks": results, "failed_checks": failed,
                "error": "" if not failed else f"Required checks failed: {', '.join(failed)}"}

    async def security(task: Dict[str, Any]) -> Dict[str, Any]:
        mission = _BY_ID[(task.get("input") or {}).get("mission", MISSION_ID)]
        import asyncio
        dev, wt = chief.dev, state.get("worktree")
        if wt is None:
            return {"ok": False, "retryable": False, "error": "Mission worktree missing."}
        scan = await asyncio.to_thread(dev.scan_security, wt)
        status = await asyncio.to_thread(
            dev.run_check, ["git", "status", "--porcelain=v1", "-uall"], wt, 20)
        changed = {line[3:].strip() for line in status.stdout.splitlines() if len(line) > 3}
        base = state.get("base_head") or ""
        if base:
            committed = await asyncio.to_thread(
                dev.run_check, ["git", "diff", "--name-only", f"{base}...HEAD"], wt, 20)
            changed |= {line.strip() for line in committed.stdout.splitlines() if line.strip()}
        changed = sorted(changed)
        scope_ok = set(changed) <= set(mission.files)
        crit = scan.get("counts_by_severity", {}).get("critical", 0)
        ok = scope_ok and crit == 0
        return {"ok": ok, "retryable": False, "mission": mission.id, "mode": "deterministic",
                "changed_files": changed, "scope_within_catalog": scope_ok,
                "scan_counts": scan.get("counts_by_severity", {}),
                "files_scanned": scan.get("files_scanned", 0),
                "error": "" if ok else "Scope or critical-secret check failed."}

    async def pr(task: Dict[str, Any]) -> Dict[str, Any]:
        mission = _BY_ID[(task.get("input") or {}).get("mission", MISSION_ID)]
        if mission.requires_public_exposure_approval and task.get("approval_status") != "approved":
            return {
                "ok": False,
                "retryable": False,
                "approval_required": True,
                "error": "Explicit owner approval required before proposing public exposure of draft curriculum data.",
            }
        import asyncio
        dev, wt = chief.dev, state.get("worktree")
        if wt is None:
            return {"ok": False, "retryable": False, "error": "Mission worktree missing."}
        try:
            res = await asyncio.to_thread(
                dev.commit_and_open_pr, wt, mission.branch, mission.commit, mission.title,
                mission.body, mission.base_branch, mission.files, True)
        except Exception as exc:  # surface exact blocker, never retry-mask it
            res = {"ok": False, "step": "exception", "error": redact_secrets(str(exc))}
        return {"mission": mission.id, "mode": "deterministic", "retryable": False, **res,
                "error": "" if res.get("ok") else str(res.get("error", "PR step failed."))}

    for kind, handler in [("mission_inspect", inspect), ("mission_repair", repair),
                          ("mission_integrate", integrate), ("mission_qa", qa),
                          ("mission_security", security), ("mission_pr", pr)]:
        chief.register_custom_handler(kind, handler)


# --- Maintenance inventory tools (P3 bounded gaps, deterministic, offline) ---

_ROUTE_RE = re.compile(r"(?:href|fetch|router\.push|redirect)\s*[=(]?\s*['\"`](/(?!/)[^'\"`#? ]*)")


def route_inventory(repo: Path) -> Dict[str, Any]:
    """Inventory Next.js routes and literal internal references; report broken refs."""
    app = repo / "app"
    if not app.is_dir():
        return {"ok": False, "error": "No app/ directory in target repository."}
    pages, apis = [], []
    for p in sorted(app.rglob("*")):
        if p.name == "page.tsx":
            rel = p.parent.relative_to(app).as_posix()
            pages.append("/" if rel == "." else f"/{rel}")
        elif p.name == "route.ts":
            rel = p.parent.relative_to(app).as_posix()
            apis.append(f"/{rel}")
    def known(path: str) -> bool:
        public = repo / "public" / path.lstrip("/")
        if public.is_file() and public.resolve().is_relative_to((repo / "public").resolve()):
            return True
        for route in pages + apis:
            pattern = re.sub(r"\[\.\.\.[^\]]+\]", r".+", route)
            pattern = re.sub(r"\[[^\]]+\]", r"[^/]+", pattern)
            if re.fullmatch(pattern, path):
                return True
        return False
    broken: List[Dict[str, str]] = []
    refs = 0
    for p in sorted(repo.rglob("*")):
        if any(part in {"node_modules", ".next", ".git"} for part in p.parts):
            continue
        if p.suffix not in {".ts", ".tsx"} or not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for m in _ROUTE_RE.finditer(text):
            target = m.group(1).rstrip("/") or "/"
            if target.startswith(("/api/",)) and known(target):
                refs += 1
                continue
            refs += 1
            if not known(target) and "${" not in target:
                broken.append({"path": p.relative_to(repo).as_posix(), "target": target})
    return {"ok": True, "mode": "deterministic", "page_routes": len(pages),
            "api_routes": len(apis), "literal_refs_checked": refs,
            "broken_refs": broken[:50], "broken_count": len(broken)}


def content_inventory(repo: Path) -> Dict[str, Any]:
    """Hash study-material files; report exact duplicates. Report-only."""
    roots = [repo / "lib" / "phase-curriculum", repo / "lib" / "advanced-practice",
             repo / "lib" / "legal-data.ts", repo / "lib" / "curriculum-phase03.ts"]
    seen: Dict[str, str] = {}
    duplicates: List[Dict[str, str]] = []
    files = 0
    for root in roots:
        candidates = [root] if root.is_file() else sorted(root.rglob("*.ts")) if root.is_dir() else []
        for p in candidates:
            if not p.is_file():
                continue
            files += 1
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            rel = p.relative_to(repo).as_posix()
            if digest in seen:
                duplicates.append({"file": rel, "duplicate_of": seen[digest]})
            else:
                seen[digest] = rel
    return {"ok": True, "mode": "deterministic", "content_files_hashed": files,
            "exact_duplicates": duplicates, "coverage_verified": False}
