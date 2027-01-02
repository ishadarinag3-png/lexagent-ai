"""Isolated, strictly namespaced Sprint 12 integration adapters.

Provides four clean adapter boundaries without merging Civil & Criminal corpora
or modifying Chief Agent orchestration, credentials, or PR #52 activation workflows:
  1. `CivilAcademyAdapter`     — isolated namespace wrapping `lexagent.civil_adapter` (read-only).
  2. `CriminalV5Adapter`       — isolated namespace strictly pinned to V5 repo (refuses V4/Civil).
  3. `VerifierEngineAdapter`   — bridges a namespaced DB to `IndependentLegalVerifier` (blind Stage 2).
  4. `ChiefTaskContractAdapter`— dry-run/read-only task contract compatible with future Chief orchestration.

Every returned structure enforces `publication_allowed=False` and Gate 0 `OPEN`.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from lexagent import civil_adapter
from lexagent.advanced_retrieval import advanced_db_search
from lexagent.colab_embeddings import BGE_M3_MODEL
from lexagent.config import FORBIDDEN_CROSS_ACADEMY_PATTERNS
from lexagent.db import Database, new_id, utc_now_iso
from lexagent.legal_rag import HybridLegalRAG, ensure_legal_engine_schema
from lexagent.legal_verifier import IndependentLegalVerifier

CIVIL_NAMESPACE = "civil_law_practice_academy"
CRIMINAL_V5_NAMESPACE = "criminal_law_practice_academy_v5"
CRIMINAL_V5_REPO = "ishadarinag3-png/crimimal-law-updation-v5-antigravity"

_V4_FORBIDDEN_MARKERS = ("version-4", "version_4", "consolidateion-to-phases", "clpa-v4")
_APPROVAL_REQUIRED_ACTIONS = frozenset({
    "write_file", "create_pr", "merge_to_main", "publish_judgment",
    "production_deploy", "credential_change", "schedule_change",
})


class NamespaceIsolationError(ValueError):
    """Raised on any cross-academy, V4 substitution, or path-escape attempt."""


def _assert_clean_criminal_v5_target(repo: str, db_namespace: str) -> None:
    low_repo = (repo or "").lower()
    low_ns = (db_namespace or "").lower()
    for pat in FORBIDDEN_CROSS_ACADEMY_PATTERNS:
        if pat in low_repo or pat in low_ns:
            raise NamespaceIsolationError(f"Cross-academy Civil identifier '{pat}' refused in Criminal V5 adapter.")
    for v4 in _V4_FORBIDDEN_MARKERS:
        if v4 in low_repo or v4 in low_ns:
            raise NamespaceIsolationError(f"Legacy V4 identifier '{v4}' refused; only V5 is permitted.")
    if repo != CRIMINAL_V5_REPO:
        raise NamespaceIsolationError(f"Unexpected repo '{repo}'; expected '{CRIMINAL_V5_REPO}'.")


@dataclass(frozen=True)
class NamespaceSpec:
    namespace: str
    collection: str
    db_filename: str
    repo: str
    read_only_default: bool = True


def _resolve_isolated_db(base_dir: Path, spec: NamespaceSpec) -> Path:
    root = Path(base_dir).resolve()
    target = (root / spec.namespace / spec.db_filename).resolve()
    if root not in target.parents:
        raise NamespaceIsolationError("Isolated DB path escapes base_dir.")
    return target


class CivilAcademyAdapter:
    """Read-only Civil Law Practice Academy adapter (separate DB namespace)."""

    def __init__(self, base_data_dir: Path, *, repo: str = "ishadarinag3-png/Consolidated-Version-1-Jan-Civil-Web") -> None:
        if "crimimal" in repo.lower() or "criminal" in repo.lower():
            raise NamespaceIsolationError("Criminal repo identifier refused in Civil adapter.")
        self.spec = NamespaceSpec(
            namespace=CIVIL_NAMESPACE,
            collection="authoritative_source",
            db_filename="civil_rag.sqlite",
            repo=repo,
            read_only_default=True,
        )
        self.db_path = _resolve_isolated_db(base_data_dir, self.spec)

    def snapshot_summary(self, repo_root: Path = civil_adapter.REPO_ROOT) -> Dict[str, Any]:
        snap = civil_adapter.load_snapshot(repo_root)
        return {
            "namespace": self.spec.namespace,
            "repo": self.spec.repo,
            "db_path": str(self.db_path),
            "sprint": snap["sprint"],
            "claims_count": len(snap["claims"]),
            "corrections_count": len(snap["corrections"]),
            "gate0_status": snap["gate0_status"],
            "level_a": snap["level_a"],
            "publication_allowed": False,
        }

    def search(self, query: str, *, model_name: str = BGE_M3_MODEL, limit: int = 8) -> Dict[str, Any]:
        if not self.db_path.is_file():
            return {
                "ok": False,
                "namespace": self.spec.namespace,
                "reason": "isolated_db_not_initialized",
                "hits": [],
                "publication_allowed": False,
            }
        db = Database(self.db_path)
        res = advanced_db_search(db, query, collection=self.spec.collection, model_name=model_name, limit=limit)
        return {"ok": True, "namespace": self.spec.namespace, **res, "publication_allowed": False}


class CriminalV5Adapter:
    """Isolated Criminal Law Practice Academy V5 adapter (strictly refuses V4 & Civil)."""

    def __init__(self, base_data_dir: Path, *, repo: str = CRIMINAL_V5_REPO) -> None:
        _assert_clean_criminal_v5_target(repo, CRIMINAL_V5_NAMESPACE)
        self.spec = NamespaceSpec(
            namespace=CRIMINAL_V5_NAMESPACE,
            collection="authoritative_source",
            db_filename="criminal_v5_rag.sqlite",
            repo=repo,
            read_only_default=True,
        )
        self.db_path = _resolve_isolated_db(base_data_dir, self.spec)

    def init_isolated_db(self) -> Database:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        db = Database(self.db_path)
        ensure_legal_engine_schema(db)
        return db

    def search(self, query: str, *, model_name: str = BGE_M3_MODEL, limit: int = 8) -> Dict[str, Any]:
        if not self.db_path.is_file():
            return {
                "ok": False,
                "namespace": self.spec.namespace,
                "repo": self.spec.repo,
                "reason": "isolated_db_not_initialized",
                "hits": [],
                "publication_allowed": False,
            }
        db = Database(self.db_path)
        res = advanced_db_search(db, query, collection=self.spec.collection, model_name=model_name, limit=limit)
        return {"ok": True, "namespace": self.spec.namespace, "repo": self.spec.repo, **res, "publication_allowed": False}


class VerifierEngineAdapter:
    """Bridges an isolated Academy namespace DB to `IndependentLegalVerifier` (blind Stage 2)."""

    def __init__(self, *, namespace: str, db: Database) -> None:
        if namespace not in {CIVIL_NAMESPACE, CRIMINAL_V5_NAMESPACE}:
            raise NamespaceIsolationError(f"Unsupported namespace '{namespace}'.")
        self.namespace = namespace
        self.db = db
        ensure_legal_engine_schema(db)
        self.rag = HybridLegalRAG(db)
        # Deterministic by default — zero live LLM calls without explicit owner activation.
        self.verifier = IndependentLegalVerifier(self.rag, db, async_proposer_fn=None)

    def verify_claim(
        self,
        claim_text: str,
        *,
        category: str = "statutory_statement",
        jurisdiction: str = "India",
        as_of_date: str = "2027-01-02",
        punjabi_text: str = "",
    ) -> Dict[str, Any]:
        out = self.verifier.verify_claim(
            claim_text,
            category=category,
            jurisdiction=jurisdiction,
            as_of_date=as_of_date,
            punjabi_text=punjabi_text,
            persist=True,
        )
        return {
            "namespace": self.namespace,
            "blind_stage2": True,
            "inference_type": out.get("stage1", {}).get("inference_type", "deterministic_only"),
            "status": out.get("status"),
            "stage2_verdict": out.get("stage2", {}).get("verdict"),
            "publication_allowed": False,
            "result": out,
        }


class ChiefTaskContractAdapter:
    """Dry-run/read-only task contract for future Chief Agent orchestration.

    Does NOT import or modify `lexagent/chief.py`, `lexagent/queue.py`, or any
    PR #52 activation workflow. Always emits `publication_allowed=False`.
    """

    def build_task_envelope(
        self,
        *,
        namespace: str,
        action: str,
        query: str,
        requested_by: str = "owner",
        evidence_ids: Optional[Sequence[str]] = None,
    ) -> Dict[str, Any]:
        if namespace not in {CIVIL_NAMESPACE, CRIMINAL_V5_NAMESPACE}:
            raise NamespaceIsolationError(f"Unknown namespace '{namespace}'.")
        requires_approval = action in _APPROVAL_REQUIRED_ACTIONS
        return {
            "contract_version": "sprint12_v1",
            "task_id": new_id("ragtsk"),
            "namespace": namespace,
            "action": action,
            "query": (query or "")[:2000],
            "requested_by": requested_by,
            "evidence_ids": list(evidence_ids or [])[:20],
            "requires_owner_approval": requires_approval,
            "auto_execute_allowed": not requires_approval and action in {"search", "verify_claim", "audit_namespace"},
            "live_llm_requested": False,
            "publication_allowed": False,
            "created_at": utc_now_iso(),
        }
