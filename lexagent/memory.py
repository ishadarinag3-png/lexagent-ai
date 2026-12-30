"""Persistent versioned agent memory with provenance, staleness tracking, and FTS5 retrieval."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from lexagent.db import Database, new_id, utc_now_iso
from lexagent.security import redact_secrets


class MemoryStore:
    """Shared and per-agent versioned memory preventing stale propagation."""

    def __init__(self, db: Database):
        self.db = db

    def write(
        self,
        namespace: str,
        mem_key: str,
        content: str,
        *,
        provenance: str,
        source_ref: str = "",
        confidence: float = 0.85,
        verified_by: str = "",
    ) -> Dict[str, Any]:
        clean_content = redact_secrets(content).strip()
        clean_prov = redact_secrets(provenance).strip()
        if not namespace or not mem_key or not clean_content:
            raise ValueError("namespace, mem_key, and content are required")
        now = utc_now_iso()
        entry_id = new_id("mem")
        with self.db.transaction() as conn:
            prev = conn.execute(
                "SELECT id, version FROM memory_entries WHERE namespace = ? AND mem_key = ? "
                "ORDER BY version DESC LIMIT 1",
                (namespace, mem_key),
            ).fetchone()
            next_version = (int(prev["version"]) + 1) if prev else 1
            supersedes_id = prev["id"] if prev else None
            if prev:
                conn.execute(
                    "UPDATE memory_entries SET stale = 1 WHERE namespace = ? AND mem_key = ?",
                    (namespace, mem_key),
                )
            conn.execute(
                "INSERT INTO memory_entries "
                "(id, namespace, mem_key, version, content, provenance, source_ref, confidence, verified_by, stale, supersedes_id, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)",
                (
                    entry_id,
                    namespace,
                    mem_key,
                    next_version,
                    clean_content,
                    clean_prov,
                    redact_secrets(source_ref),
                    max(0.0, min(1.0, float(confidence))),
                    verified_by,
                    supersedes_id,
                    now,
                ),
            )
            conn.execute(
                "INSERT INTO memory_fts (id, namespace, mem_key, content, provenance) VALUES (?, ?, ?, ?, ?)",
                (entry_id, namespace, mem_key, clean_content, clean_prov),
            )
        return self.get_latest(namespace, mem_key) or {"id": entry_id, "version": next_version}

    def get_latest(self, namespace: str, mem_key: str) -> Optional[Dict[str, Any]]:
        return self.db.query_one(
            "SELECT * FROM memory_entries WHERE namespace = ? AND mem_key = ? AND stale = 0 "
            "ORDER BY version DESC LIMIT 1",
            (namespace, mem_key),
        )

    def history(self, namespace: str, mem_key: str) -> List[Dict[str, Any]]:
        return self.db.query_all(
            "SELECT * FROM memory_entries WHERE namespace = ? AND mem_key = ? ORDER BY version DESC",
            (namespace, mem_key),
        )

    def mark_stale(self, entry_id: str, reason: str = "") -> None:
        self.db.execute("UPDATE memory_entries SET stale = 1 WHERE id = ?", (entry_id,))
        self.db.append_event("chief-supervisor", "memory_marked_stale", f"Memory {entry_id} marked stale: {reason}")

    def search(
        self,
        query: str,
        *,
        namespace_prefix: Optional[str] = None,
        include_stale: bool = False,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        tokens = [t for t in "".join(c if c.isalnum() or c == "_" else " " for c in query).split() if t]
        if not tokens:
            sql = "SELECT * FROM memory_entries WHERE 1=1"
            params: List[Any] = []
            if not include_stale:
                sql += " AND stale = 0"
            if namespace_prefix:
                sql += " AND namespace LIKE ?"
                params.append(f"{namespace_prefix}%")
            sql += " ORDER BY created_at DESC LIMIT ?"
            params.append(limit)
            return self.db.query_all(sql, tuple(params))

        match_expr = " OR ".join(f"{tok}*" for tok in tokens[:8])
        sql = (
            "SELECT m.*, bm25(memory_fts) AS rank FROM memory_fts "
            "JOIN memory_entries m ON m.id = memory_fts.id "
            "WHERE memory_fts MATCH ?"
        )
        params = [match_expr]
        if not include_stale:
            sql += " AND m.stale = 0"
        if namespace_prefix:
            sql += " AND m.namespace LIKE ?"
            params.append(f"{namespace_prefix}%")
        sql += " ORDER BY rank LIMIT ?"
        params.append(limit)
        return self.db.query_all(sql, tuple(params))
