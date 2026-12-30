"""Deterministic website-repair mission: catalog plan, handlers, inventories."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from lexagent.chief import ChiefSupervisor
from lexagent.config import Settings
from lexagent.db import Database
from lexagent.dev_tools import DevWorkspace
from lexagent.integrations import IntegrationManager
from lexagent.legal_research import LegalResearchEngine
from lexagent.memory import MemoryStore
from lexagent.model_router import ModelRouter
from lexagent.queue import TaskQueue
from lexagent.website_mission import (
    MISSION_ID,
    content_inventory,
    is_mission_instruction,
    mission_plan,
    route_inventory,
)

SEO_TS = """import type { Metadata } from 'next';

export function isPublicIndexingEnabled(
  env: Record<string, string | undefined> = process.env
): boolean {
  return env.ALLOW_PUBLIC_INDEXING?.trim().toLowerCase() === 'true';
}

export function getCanonicalSiteUrl(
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
}
"""

ROBOTS_TS = """import type { MetadataRoute } from 'next';
import { getCanonicalSiteUrl, isPublicIndexingEnabled } from '@/lib/seo';

export default function robots(): MetadataRoute.Robots {
  if (!isPublicIndexingEnabled()) {
    return { rules: { userAgent: '*', disallow: '/' } };
  }
  const base = getCanonicalSiteUrl();
  return {
    rules: { userAgent: '*', allow: '/' },
    sitemap: `${base}/sitemap.xml`,
  };
}
"""

SITEMAP_TS = """import type { MetadataRoute } from 'next';
import { getCanonicalSiteUrl, isPublicIndexingEnabled } from '@/lib/seo';

export default function sitemap(): MetadataRoute.Sitemap {
  if (!isPublicIndexingEnabled()) {
    return [];
  }
  const base = getCanonicalSiteUrl();
  const lastModified = new Date();
  return [{ url: `${base}/`, lastModified }];
}
"""


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


@pytest.fixture
def mission_chief(tmp_path: Path):
    repo = tmp_path / "v5"
    (repo / "lib").mkdir(parents=True)
    (repo / "app").mkdir()
    (repo / "tests" / "unit").mkdir(parents=True)
    (repo / "lib" / "seo.ts").write_text(SEO_TS, encoding="utf-8")
    (repo / "app" / "robots.ts").write_text(ROBOTS_TS, encoding="utf-8")
    (repo / "app" / "sitemap.ts").write_text(SITEMAP_TS, encoding="utf-8")
    (repo / "app" / "page.tsx").write_text(
        "export default function Page() { return <a href=\"/missing-page\">x</a>; }\n",
        encoding="utf-8")
    (repo / "package.json").write_text('{"name":"v5-test","scripts":{}}', encoding="utf-8")
    _git(repo, "init", "-q", "-b", "commercial-launch")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "fixture")
    settings = Settings(data_dir=tmp_path / "data", target_repo_path=repo,
                        owner_token="lex_test_owner_token_1234567890", allow_preview=True)
    settings.ensure_dirs()
    db = Database(settings.db_path)
    dev = DevWorkspace(settings)
    chief = ChiefSupervisor(settings, db, MemoryStore(db), TaskQueue(db),
                            ModelRouter(settings, db), dev,
                            LegalResearchEngine(settings, db),
                            IntegrationManager(settings, db, dev))
    return chief, repo


def test_mission_instruction_and_plan_shape():
    assert is_mission_instruction(f"Run {MISSION_ID} now")
    assert is_mission_instruction("Repair the SEO canonical URL defect in V5")
    assert not is_mission_instruction("Check website health")
    plan = mission_plan("repair seo canonical")
    agents = [t["agent"] for t in plan["tasks"]]
    assert agents == ["software-architect", "backend-dev", "debugging-repair",
                      "frontend-dev", "qa-testing", "cybersecurity",
                      "devops-deployment", "independent-auditor"]
    assert plan["tasks"][-1]["depends_on"] == [t["key"] for t in plan["tasks"][:-1]]


@pytest.mark.asyncio
async def test_mission_handlers_edit_real_files(mission_chief):
    chief, repo = mission_chief
    inspect = await chief._custom_handlers["mission_inspect"]({"assigned_agent": "backend-dev"})
    assert inspect["ok"] and inspect["defect_reproduced_statically"]["loopback_fallback"]
    repair = await chief._custom_handlers["mission_repair"]({"assigned_agent": "debugging-repair"})
    assert repair["ok"], repair
    integrate = await chief._custom_handlers["mission_integrate"]({"assigned_agent": "frontend-dev"})
    assert integrate["ok"], integrate
    wt = Path(repair["worktree"])
    seo = (wt / "lib" / "seo.ts").read_text(encoding="utf-8")
    assert "string | null" in seo and "parsed.username" in seo
    assert "http://127.0.0.1:8080';" not in seo
    assert "if (!base)" in (wt / "app" / "robots.ts").read_text(encoding="utf-8")
    assert "if (!base) return [];" in (wt / "app" / "sitemap.ts").read_text(encoding="utf-8")
    assert (wt / "tests" / "unit" / "seo-canonical.test.ts").is_file()
    # Target checkout itself is untouched: edits live only in the worktree.
    assert "127.0.0.1:8080" in (repo / "lib" / "seo.ts").read_text(encoding="utf-8")
    security = await chief._custom_handlers["mission_security"]({"assigned_agent": "cybersecurity"})
    assert security["ok"] and security["scope_within_catalog"], security


def test_route_and_content_inventory(mission_chief):
    _, repo = mission_chief
    routes = route_inventory(repo)
    assert routes["ok"] and routes["page_routes"] == 1
    assert routes["broken_count"] == 1
    assert routes["broken_refs"][0]["target"] == "/missing-page"
    content = content_inventory(repo)
    assert content["ok"] and content["coverage_verified"] is False


def test_write_new_file_refuses_overwrite(mission_chief):
    chief, _ = mission_chief
    wt = chief.dev.create_worktree("lexagent/test-write-new", "HEAD")
    assert chief.dev.write_new_file_in_worktree(wt, "tests/unit/new.test.ts", "x")["ok"]
    assert not chief.dev.write_new_file_in_worktree(wt, "tests/unit/new.test.ts", "y")["ok"]
