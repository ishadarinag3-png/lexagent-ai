#!/usr/bin/env python3
"""Persistent, idempotent Google Colab GPU startup & recovery script (Sprint 12).

Safety guarantees:
  - Never deletes, unmounts, or overwrites existing owner files on Drive.
  - Detects actual mounted Google Drive across `/content/drive` and `/content/gdrive`.
  - Restores pinned `lexagent-ai` commit only when missing or clean (never destroys local edits).
  - Reuses existing complete model caches and rejects stub/metadata-only caches.
  - Refuses corrupted checkpoints (SHA-256 + `PRAGMA integrity_check` + `publication_allowed=False`).
  - Uses separate SQLite tables for dense, BGE-M3 native sparse, and multi-vector representations.
  - Strict ₹0, zero live LLM API calls, `publication_allowed=False`.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

REPO_URL = "https://github.com/ishadarinag3-png/lexagent-ai.git"
DEFAULT_PINNED_REF = "feat/sprint11-rag-graph-reliability"
DEFAULT_CHECKPOINT_SUBDIR = "lexagent_rag_checkpoints"
DEFAULT_CACHE_SUBDIR = "lexagent_model_caches"
DEFAULT_REPO_DIR = Path("/content/lexagent-ai")


def _safe_run(cmd: Sequence[str], *, cwd: Optional[Path] = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(list(cmd), cwd=str(cwd) if cwd else None, text=True, capture_output=True, check=check)


def gpu_inventory() -> Dict[str, Any]:
    """Report actual GPU / RAM availability honestly (never fabricates CUDA)."""
    info: Dict[str, Any] = {
        "cuda_available": False,
        "gpu_name": None,
        "vram_total_mb": None,
        "torch_installed": False,
        "flag_embedding_installed": False,
        "sentence_transformers_installed": False,
        "fastembed_installed": False,
    }
    try:
        import torch  # type: ignore[import-not-found]

        info["torch_installed"] = True
        info["cuda_available"] = bool(torch.cuda.is_available())
        if info["cuda_available"]:
            props = torch.cuda.get_device_properties(0)
            info["gpu_name"] = str(props.name)
            info["vram_total_mb"] = round(float(props.total_memory) / (1024 * 1024), 1)
    except Exception:
        pass
    for pkg, key in (
        ("FlagEmbedding", "flag_embedding_installed"),
        ("sentence_transformers", "sentence_transformers_installed"),
        ("fastembed", "fastembed_installed"),
    ):
        try:
            __import__(pkg)
            info[key] = True
        except Exception:
            pass
    return info


def configure_cache_env(cache_dir: Path, *, offline: bool = False) -> Dict[str, str]:
    """Route HuggingFace / sentence-transformers / fastembed caches to persistent storage."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    hf_home = cache_dir / "huggingface"
    hf_hub = hf_home / "hub"
    hf_hub.mkdir(parents=True, exist_ok=True)
    env_set = {
        "HF_HOME": str(hf_home),
        "HF_HUB_CACHE": str(hf_hub),
        "HUGGINGFACE_HUB_CACHE": str(hf_hub),
        "SENTENCE_TRANSFORMERS_HOME": str(cache_dir / "sentence_transformers"),
        "FASTEMBED_CACHE_PATH": str(cache_dir / "fastembed"),
    }
    if offline:
        env_set["HF_HUB_OFFLINE"] = "1"
        env_set["TRANSFORMERS_OFFLINE"] = "1"
    for k, v in env_set.items():
        os.environ[k] = v
    return env_set


def restore_or_verify_repo(
    repo_dir: Path,
    *,
    repo_url: str = REPO_URL,
    pinned_ref: str = DEFAULT_PINNED_REF,
    allow_clone: bool = False,
) -> Dict[str, Any]:
    """Verify existing repo or clone pinned ref cleanly without deleting owner files."""
    if (repo_dir / ".git").exists():
        head = _safe_run(["git", "rev-parse", "HEAD"], cwd=repo_dir, check=False).stdout.strip()
        dirty = bool(_safe_run(["git", "status", "--porcelain"], cwd=repo_dir, check=False).stdout.strip())
        return {
            "ok": True,
            "action": "reused_existing_repo",
            "repo_dir": str(repo_dir),
            "head_sha": head,
            "dirty": dirty,
        }
    if repo_dir.exists() and any(repo_dir.iterdir()):
        # Preserve owner files — never rm -rf a non-empty directory.
        return {
            "ok": False,
            "action": "refused_nonempty_non_git_dir",
            "repo_dir": str(repo_dir),
            "note": "Directory exists with files but is not a git repo; leaving owner files untouched.",
        }
    if not allow_clone:
        return {
            "ok": False,
            "action": "clone_skipped_offline",
            "repo_dir": str(repo_dir),
            "note": "Pass --allow-clone when online in Colab to clone the pinned LexAgent repo.",
        }
    repo_dir.parent.mkdir(parents=True, exist_ok=True)
    proc = _safe_run(["git", "clone", "--depth", "20", "--branch", pinned_ref, repo_url, str(repo_dir)], check=False)
    if proc.returncode != 0:
        # Fallback if pinned_ref is a raw commit SHA.
        proc = _safe_run(["git", "clone", repo_url, str(repo_dir)], check=False)
        if proc.returncode != 0:
            return {"ok": False, "action": "clone_failed", "error": proc.stderr[:400]}
        chk = _safe_run(["git", "checkout", "--detach", pinned_ref], cwd=repo_dir, check=False)
        if chk.returncode != 0:
            return {"ok": False, "action": "checkout_failed", "error": chk.stderr[:400]}
    head = _safe_run(["git", "rev-parse", "HEAD"], cwd=repo_dir, check=False).stdout.strip()
    return {"ok": True, "action": "cloned_pinned_repo", "repo_dir": str(repo_dir), "head_sha": head}


def seed_corpus_if_empty(db_path: Path, corpus_docs: Sequence[Dict[str, Any]], *, collection: str = "authoritative_source") -> Dict[str, Any]:
    """Hydrate verified corpus idempotently (skips any document whose SHA-256 already exists)."""
    from lexagent.colab_embeddings import prevent_duplicate_ingestion
    from lexagent.db import Database
    from lexagent.legal_rag import HybridLegalRAG, ensure_legal_engine_schema

    db = Database(db_path)
    ensure_legal_engine_schema(db)
    rag = HybridLegalRAG(db)
    inserted = 0
    skipped = 0
    for d in corpus_docs:
        sha = str(d.get("text_sha256") or "")
        if not sha:
            import hashlib

            sha = hashlib.sha256(str(d.get("text", "")).encode("utf-8")).hexdigest()
        if prevent_duplicate_ingestion(db, collection=collection, sha256=sha):
            skipped += 1
            continue
        rag.add_document_chunks(
            canonical_key=f"s12:{d['id']}",
            sha256=sha,
            source_code=str(d.get("source_id") or d.get("source_code") or "corpus"),
            title=str(d.get("title") or d.get("citation") or d["id"]),
            doc_kind=str(d.get("doc_kind") or "statute"),
            collection=collection,
            citation=str(d.get("citation") or ""),
            jurisdiction=str(d.get("jurisdiction") or "India"),
            effective_date=str(d.get("effective_date") or ""),
            authenticity_confirmed=bool(d.get("authenticity_status") == "official-primary"),
            chunks=[
                {
                    "chunk_type": "section",
                    "section_ref": str(d.get("section_ref") or ""),
                    "page_no": 1,
                    "paragraph_no": 1,
                    "text": str(d.get("text") or ""),
                }
            ],
        )
        inserted += 1
    return {"ok": True, "inserted": inserted, "skipped_duplicate": skipped, "publication_allowed": False}


def run_startup_audit(
    *,
    repo_dir: Path,
    drive_candidates: Optional[Sequence[Path]] = None,
    extra_cache_roots: Optional[Sequence[Path]] = None,
    allow_clone: bool = False,
    pinned_ref: str = DEFAULT_PINNED_REF,
    offline: bool = False,
) -> Dict[str, Any]:
    """Non-destructive diagnostic + recovery manifest for Colab/local restarts."""
    # Ensure repo_dir is importable if present.
    if (repo_dir / "lexagent").is_dir() and str(repo_dir) not in sys.path:
        sys.path.insert(0, str(repo_dir))
    local_root = Path(__file__).resolve().parents[1]
    if str(local_root) not in sys.path:
        sys.path.insert(0, str(local_root))

    from lexagent.colab_embeddings import (
        BGE_M3_MODEL,
        COLAB_DRIVE_CANDIDATES,
        E5_LARGE_MODEL,
        current_peak_rss_mb,
        detect_mounted_drive,
        discover_checkpoints,
        discover_local_repos,
        discover_model_caches,
    )

    drive_info = detect_mounted_drive(drive_candidates or COLAB_DRIVE_CANDIDATES)
    repo_search: List[Path] = [repo_dir, local_root, Path("/content")]
    cache_roots: List[Path] = [
        Path("/tmp/fastembed_cache"),
        Path.home() / ".cache" / "huggingface" / "hub",
        Path.home() / ".cache" / "fastembed",
        Path("/root/.cache/huggingface/hub"),
    ]
    ckpt_roots: List[Path] = []
    if drive_info["ok"]:
        md = Path(drive_info["mydrive"])
        repo_search.extend([md, md / "lexagent"])
        cache_roots.extend([
            md / DEFAULT_CACHE_SUBDIR / "huggingface" / "hub",
            md / DEFAULT_CACHE_SUBDIR / "fastembed",
            md / "huggingface" / "hub",
        ])
        ckpt_roots.extend([md / DEFAULT_CHECKPOINT_SUBDIR, md / "lexagent_checkpoints", md])
    if extra_cache_roots:
        cache_roots.extend(extra_cache_roots)

    repo_status = restore_or_verify_repo(repo_dir, pinned_ref=pinned_ref, allow_clone=allow_clone)
    existing_repos = discover_local_repos(repo_search)
    cache_status = discover_model_caches(cache_roots, model_names=(BGE_M3_MODEL, E5_LARGE_MODEL))
    checkpoints = discover_checkpoints(ckpt_roots) if ckpt_roots else []

    if drive_info["ok"]:
        env_configured = configure_cache_env(Path(drive_info["mydrive"]) / DEFAULT_CACHE_SUBDIR, offline=offline)
    else:
        env_configured = {}

    return {
        "schema_version": 1,
        "publication_allowed": False,
        "hardware": gpu_inventory(),
        "peak_rss_mb": current_peak_rss_mb(),
        "drive": drive_info,
        "repo_status": repo_status,
        "existing_repos_found": existing_repos,
        "model_caches": cache_status,
        "checkpoints_found": checkpoints,
        "cache_env": env_configured,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="LexAgent Sprint 12 Colab startup & recovery audit")
    parser.add_argument("--repo-dir", type=Path, default=DEFAULT_REPO_DIR)
    parser.add_argument("--pinned-ref", default=DEFAULT_PINNED_REF)
    parser.add_argument("--allow-clone", action="store_true")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    report = run_startup_audit(
        repo_dir=args.repo_dir,
        pinned_ref=args.pinned_ref,
        allow_clone=args.allow_clone,
        offline=args.offline,
    )
    rendered = json.dumps(report, indent=2, ensure_ascii=False)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
