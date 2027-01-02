"""Validate and migrate an offline SQLite corpus snapshot into dedicated staging."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import tempfile

from lexagent.db import Database, audit_event_digest
from lexagent.evidence_integrity import (
    DOC_KINDS, bounded_text, check_chunks, check_hash, check_source, clean_payload, digest,
    seal_document, _index_matches, _snapshot, _verify,
)
from lexagent.legal_rag import COLLECTIONS, LEGAL_ENGINE_SCHEMA_SQL, TREATMENT_STATES, ensure_legal_engine_schema
from lexagent.legal_sources import _store_original, MAX_DOCUMENT_BYTES

STAGING_NAME = "corpus.sqlite3"
# Each result and its document commit together. A stopped transaction leaves
# neither a result nor a partially installed document.
SCHEMA = """
CREATE TABLE IF NOT EXISTS corpus_migration (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
    source_sha256 TEXT NOT NULL,
    scope TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('in_progress','complete','rolled_back','quarantined')),
    originals_root TEXT NOT NULL,
    completion_event_id TEXT
);
CREATE TABLE IF NOT EXISTS corpus_migration_results (
    source_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    reason TEXT NOT NULL,
    document_id TEXT
);
"""


class MigrationError(ValueError):
    """An integrity or staging precondition failed."""


def snapshot_hash(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _snapshot_fingerprint(path):
    try:
        info = path.stat()
    except OSError as exc:
        raise MigrationError("Snapshot is unavailable.") from exc
    if (not stat.S_ISREG(info.st_mode) or path.is_symlink() or
            any(Path(f"{path}{suffix}").exists() for suffix in ("-wal", "-shm", "-journal"))):
        raise MigrationError("Input must be a standalone offline SQLite snapshot.")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


@contextmanager
def _source_snapshot(path, expected):
    check_hash(expected)
    fingerprint = _snapshot_fingerprint(path)
    if snapshot_hash(path) != expected or _snapshot_fingerprint(path) != fingerprint:
        raise MigrationError("Source snapshot checksum mismatch.")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"legal_documents", "legal_chunks", "legal_chunks_fts"} <= tables:
            raise MigrationError("Snapshot lacks the expected legal corpus schema.")
        with closing(sqlite3.connect(":memory:")) as schema:
            schema.executescript(LEGAL_ENGINE_SCHEMA_SQL)
            for table in ("legal_documents", "legal_chunks", "legal_chunks_fts"):
                required = {r[1] for r in schema.execute(f"PRAGMA table_info({table})")}
                actual = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
                if required != actual:
                    raise MigrationError("Source corpus schema differs from the supported staging schema.")
        if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise MigrationError("SQLite snapshot integrity check failed.")
        yield conn, tables, fingerprint
        if _snapshot_fingerprint(path) != fingerprint:
            raise MigrationError("Source snapshot changed during migration.")


def _private_directory(path):
    if path.is_symlink() or not path.is_dir():
        raise MigrationError("Staging must be a private directory.")
    info = path.stat()
    if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise MigrationError("Staging directory must be owner-only (0700).")


def _private_database(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
            info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o600):
        raise MigrationError("Staging database must be an owner-only, regular file with one link (0600).")


def _read_original(document, root):
    path = Path(document["raw_path"])
    if (root is None or not path.is_absolute() or path.resolve().parent != root or
            path.stem != document["sha256"] or path.suffix not in (".pdf", ".txt", ".html", ".json")):
        raise ValueError("Original is outside the authorized flat corpus directory.")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ValueError("Original must be a regular file.")
        data = handle.read(MAX_DOCUMENT_BYTES + 1)
    if not 0 < len(data) <= MAX_DOCUMENT_BYTES or hashlib.sha256(data).hexdigest() != document["sha256"]:
        raise ValueError("Original checksum mismatch.")
    return data, path.suffix[1:]


def _validate_document(conn, tables, doc_id, originals_root, scope, conflicts):
    """Read source rows without changing flags or trusting caller-supplied authority."""
    if doc_id in conflicts:
        return None, "conflicting_source_version"
    count, chars = conn.execute("SELECT COUNT(*), COALESCE(SUM(length(CAST(text AS BLOB))),0) FROM legal_chunks WHERE doc_id=?",
                                (doc_id,)).fetchone()
    if not 0 < count <= 20_000 or chars > MAX_DOCUMENT_BYTES:
        return None, "invalid_chunk_volume"
    document, chunks = _snapshot(conn, doc_id)
    if (document["collection"] == "quarantined" or not document["injection_safe"] or
            not document["integrity_ok"] or
            ("legal_evidence_quarantine" in tables and conn.execute(
                "SELECT 1 FROM legal_evidence_quarantine WHERE doc_id = ?", (doc_id,)
            ).fetchone())):
        return None, "source_quarantined"
    try:
        check_hash(document["sha256"])
        bounded_text(doc_id, 120, required=True)
        bounded_text(document["canonical_key"], 200, required=True)
        if (document["collection"] not in COLLECTIONS or document["doc_kind"] not in DOC_KINDS or
                document["treatment_status"] not in TREATMENT_STATES or
                type(document["version"]) is not int or document["version"] < 1 or
                document["authenticity_confirmed"] not in (0, 1)):
            return None, "invalid_document_metadata"
        check_source(document["source_code"], document["official_url"], registered=bool(document["raw_path"]))
        check_chunks([{k: c[k] for k in ("text", "section_ref", "chunk_type", "paragraph_no", "page_no")} for c in chunks])
        if any(c["id"] != f"{doc_id}_c{i:04d}" or c["collection"] != document["collection"]
               for i, c in enumerate(chunks, 1)):
            return None, "invalid_chunk_binding"
        if not clean_payload(document["title"], document["citation"], *(f"{c['section_ref']} {c['text']}" for c in chunks)):
            return None, "unsafe_text"
        if document["supersedes_id"]:
            parent = conn.execute("SELECT version, source_code, collection, jurisdiction FROM legal_documents WHERE id = ?",
                                  (document["supersedes_id"],)).fetchone()
            if (not parent or parent["version"] >= document["version"] or
                    any(parent[field] != document[field] for field in ("source_code", "collection", "jurisdiction"))):
                return None, "invalid_version_lineage"
        raw = _read_original(document, originals_root) if document["raw_path"] else None
        sealed = conn.execute("SELECT * FROM legal_evidence_manifests WHERE doc_id = ?", (doc_id,)).fetchone() if (
            "legal_evidence_manifests" in tables
        ) else None
        if sealed:
            reason = _verify(conn, document, chunks, sealed)
            if reason:
                return None, reason
            provenance = json.loads(sealed["manifest_json"])["provenance"]
        else:
            if not _index_matches(conn, document, chunks):
                return None, "stale_or_modified_index"
            provenance = "unsealed_legacy"
    except (TypeError, ValueError, OSError, KeyError):
        return None, "invalid_source_record"
    if provenance in {"unsealed_legacy", "external_bundle", "migration_discovery"} or (
        document["collection"] == "authoritative_source" and scope == "authorized-test" and
        (not raw or provenance not in {"approved_source_pipeline", "migration_primary"})
    ):
        document["collection"] = "unverified_discovery"
        document["authenticity_confirmed"] = 0
        document["treatment_status"] = "unknown_incomplete"
        return (document, chunks, raw, "migration_discovery"), ""
    if scope == "synthetic":
        document["authenticity_confirmed"] = 0
    destination_provenance = "migration_primary" if raw and document["collection"] == "authoritative_source" else "migration_checked"
    return (document, chunks, raw, destination_provenance), ""


def _insert(conn, table, row):
    # Column names come from the repository schema, never from an input SQLite file.
    columns = tuple(r["name"] for r in conn.execute(f"PRAGMA table_info({table})"))
    if set(columns) != row.keys():
        raise MigrationError("Source and staging row schemas differ.")
    conn.execute(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})",
                 tuple(row[column] for column in columns))


def _validate_scope(scope):
    if scope not in {"synthetic", "authorized-test"}:
        raise MigrationError("Choose synthetic or explicitly authorized test data.")


def _open_staging(directory, source, expected, scope, originals_root):
    directory.mkdir(mode=0o700, exist_ok=True)
    _private_directory(directory)
    path = directory / STAGING_NAME
    if path.resolve() == source.resolve() or path.is_symlink():
        raise MigrationError("Choose a dedicated staging directory.")
    if path.exists():
        _private_database(path)
        # Prove ownership without opening an existing unmanaged DB in write mode.
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='corpus_migration' AND type='table'").fetchone():
                raise MigrationError("Staging database is already in use.")
            existing = conn.execute("SELECT source_sha256, scope, originals_root FROM corpus_migration WHERE singleton=1").fetchone()
            if existing != (expected, scope, str(originals_root or "")):
                raise MigrationError("Staging belongs to a different source, scope or original files directory.")
    else:
        if any(not entry.name.startswith(".initialize-") or entry.is_symlink() or not entry.is_file()
               for entry in directory.iterdir()):
            raise MigrationError("Use an empty directory for new staging.")
        # Prepare a complete staging DB privately before publishing its filename.
        # Simultaneous first callers may retry once the winning claim is visible.
        fd, name = tempfile.mkstemp(prefix=".initialize-", suffix=".sqlite3", dir=directory)
        os.close(fd)
        scratch = Path(name)
        try:
            seed = Database(scratch)
            ensure_legal_engine_schema(seed)
            with seed.transaction() as conn:
                for statement in SCHEMA.split(";"):
                    if statement.strip():
                        conn.execute(statement)
                conn.execute("INSERT INTO corpus_migration VALUES (1, ?, ?, 'in_progress', ?, NULL)",
                             (expected, scope, str(originals_root or "")))
            with closing(sqlite3.connect(scratch)) as conn:
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                conn.execute("PRAGMA journal_mode=DELETE")
            try:
                os.link(scratch, path)
                dir_fd = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW)
                try:
                    os.fsync(dir_fd)
                finally:
                    os.close(dir_fd)
            except FileExistsError:
                raise MigrationError("Another process created staging. Retry against its checkpoint.") from None
        finally:
            scratch.unlink()
    return Database(path)


def _report(conn):
    stage = conn.execute("SELECT state, completion_event_id FROM corpus_migration").fetchone()
    state = stage["state"]
    counts = dict(conn.execute("SELECT status, COUNT(*) FROM corpus_migration_results GROUP BY status").fetchall())
    reasons = dict(conn.execute("SELECT reason, COUNT(*) FROM corpus_migration_results WHERE reason != '' GROUP BY reason").fetchall())
    report = {"state": state, "counts": counts, "reasons": reasons, "publication_allowed": False}
    if state == "complete":
        record = conn.execute("SELECT entry_hash FROM execution_events WHERE event_id = ?", (stage["completion_event_id"],)).fetchone()
        if record:
            report["completion_receipt"] = record["entry_hash"]
    return report


def _completion_details(conn):
    state = conn.execute("SELECT source_sha256, scope FROM corpus_migration WHERE singleton=1").fetchone()
    outcomes = [list(row) for row in conn.execute(
        "SELECT r.source_id, r.status, r.reason, r.document_id, m.manifest_sha256 "
        "FROM corpus_migration_results r LEFT JOIN legal_evidence_manifests m ON m.doc_id=r.document_id "
        "ORDER BY r.source_id"
    )]
    return {"source_sha256": state["source_sha256"], "scope": state["scope"],
            "outcomes_sha256": digest(outcomes), "documents_checked": len(outcomes)}


def _completion_matches(conn):
    event = conn.execute(
        "SELECT e.* FROM corpus_migration m JOIN execution_events e ON e.event_id=m.completion_event_id "
        "WHERE m.singleton=1 AND e.event_type='migration_completed'"
    ).fetchone()
    return bool(event and audit_event_digest(event) == event["entry_hash"] and
                json.loads(event["details_json"]) == _completion_details(conn))


def _check_staging(db, conn, expected):
    """Reconcile results with the pinned source before a staging dataset can be used."""
    results = {r["source_id"]: r for r in conn.execute("SELECT * FROM corpus_migration_results")}
    coverage_mismatches = results.keys() ^ expected.keys()
    installed = set()
    failures = []
    for source_id, row in results.items():
        doc_id = row["document_id"]
        if not doc_id:
            if row["status"] not in {"quarantined", "duplicate"} or not row["reason"]:
                failures.append((source_id, "invalid_staging_outcome"))
            continue
        installed.add(doc_id)
        document, chunks = _snapshot(conn, doc_id)
        seal = conn.execute("SELECT * FROM legal_evidence_manifests WHERE doc_id = ?", (doc_id,)).fetchone()
        if not document or not chunks or not seal:
            failures.append((source_id, "staging_record_missing"))
        elif (doc_id != source_id or expected.get(source_id) !=
              (document["sha256"], document["canonical_key"], document["version"], document["supersedes_id"])
              or row["status"] != ("discovery" if document["collection"] == "unverified_discovery" else "migrated")):
            failures.append((source_id, "staging_identity_mismatch"))
        elif reason := _verify(conn, document, chunks, seal):
            failures.append((source_id, reason))
    unexpected = {r[0] for r in conn.execute("SELECT id FROM legal_documents")} - installed
    already_complete = conn.execute("SELECT state FROM corpus_migration").fetchone()[0] == "complete"
    binding_mismatch = already_complete and not _completion_matches(conn)
    if failures or unexpected or coverage_mismatches or binding_mismatch:
        conn.execute("UPDATE corpus_migration SET state='quarantined'")
        for source_id, reason in failures:
            conn.execute("UPDATE corpus_migration_results SET status='quarantined', reason=? WHERE source_id=?",
                         (reason, source_id))
        db.append_event_in_transaction(
            conn, "evidence-integrity", "migration_quarantined", "Staging failed final evidence validation.",
            {"affected_documents": len(failures), "unmanaged_documents": len(unexpected),
             "coverage_mismatches": len(coverage_mismatches), "completion_binding_mismatch": binding_mismatch},
        )
        return False
    return True


def _version_conflicts(conn):
    """Every member of a competing source version is ambiguous."""
    return {r[0] for r in conn.execute(
        "WITH conflicts AS (SELECT canonical_key, version, collection FROM legal_documents "
        "GROUP BY canonical_key, version, collection HAVING COUNT(*) > 1) "
        "SELECT d.id FROM legal_documents d JOIN conflicts c USING (canonical_key, version, collection)"
    )}


def migrate(source: Path, expected_sha256: str, *, scope: str, staging: Path | None = None,
            originals_root: Path | None = None, batch_size: int = 16, max_batches: int | None = None):
    """Dry run when staging is absent. Work is limited by transactional batch checkpoints."""
    _validate_scope(scope)
    if not 1 <= batch_size <= 128 or (max_batches is not None and max_batches < 1):
        raise MigrationError("Invalid batch bound.")
    originals_root = originals_root.resolve(strict=True) if originals_root is not None else None
    with _source_snapshot(source, expected_sha256) as (src, tables, fingerprint):
        conflicts = _version_conflicts(src)
        if staging is None:
            counts, reasons, seen, collections = Counter(), Counter(), set(), {}
            for (doc_id,) in src.execute("SELECT id FROM legal_documents ORDER BY version, id"):
                record, reason = _validate_document(src, tables, doc_id, originals_root, scope, conflicts)
                status = "quarantined"
                if record:
                    document = record[0]
                    key = (document["canonical_key"], document["version"], document["collection"])
                    parent = document["supersedes_id"]
                    if parent and collections.get(parent) != document["collection"]:
                        status, reason = "quarantined", "unavailable_migrated_parent"
                    elif key in seen:
                        status, reason = "quarantined", "conflicting_destination_version"
                    else:
                        status = "discovery" if document["collection"] == "unverified_discovery" else "migrated"
                        seen.add(key)
                        collections[doc_id] = document["collection"]
                counts[status] += 1
                if reason:
                    reasons[reason] += 1
            return {"state": "dry_run", "counts": dict(counts), "reasons": dict(reasons), "publication_allowed": False}

        if staging.is_symlink():
            raise MigrationError("Staging cannot be a symbolic link.")
        staging = staging.resolve()
        expected = {r[0]: tuple(r)[1:] for r in src.execute(
            "SELECT id, sha256, canonical_key, version, supersedes_id FROM legal_documents"
        )}
        db = _open_staging(staging, source, expected_sha256, scope, originals_root)
        with db.read_snapshot() as conn:
            state = _report(conn)
            done = {r[0] for r in conn.execute("SELECT source_id FROM corpus_migration_results")}
        if state["state"] == "complete":
            with db.transaction() as conn:
                if _report(conn)["state"] == "complete":
                    _check_staging(db, conn, expected)
                return _report(conn)
        if state["state"] != "in_progress":
            return state
        cursor = src.execute("SELECT id FROM legal_documents ORDER BY version, id")
        batches = 0
        while batch := cursor.fetchmany(batch_size):
            pending = [doc_id for (doc_id,) in batch if doc_id not in done]
            if not pending:
                continue
            if _snapshot_fingerprint(source) != fingerprint:
                raise MigrationError("Source snapshot changed during migration.")
            with db.transaction() as conn:
                if _report(conn)["state"] != "in_progress":
                    return _report(conn)
                for doc_id in pending:
                    if conn.execute("SELECT 1 FROM corpus_migration_results WHERE source_id = ?", (doc_id,)).fetchone():
                        continue
                    # Keep only one original and its extracted chunks in memory.
                    record, reason = _validate_document(src, tables, doc_id, originals_root, scope, conflicts)
                    status, installed = "quarantined", None
                    if record:
                        document, chunks, raw, provenance = record
                        parent_id = document["supersedes_id"]
                        parent = conn.execute("SELECT collection FROM legal_documents WHERE id = ?", (parent_id,)).fetchone()
                        duplicate = conn.execute("SELECT 1 FROM legal_documents WHERE sha256 = ?", (document["sha256"],)).fetchone()
                        competing = conn.execute(
                            "SELECT 1 FROM legal_documents WHERE canonical_key = ? AND version = ? AND collection = ?",
                            (document["canonical_key"], document["version"], document["collection"]),
                        ).fetchone()
                        if parent_id and (not parent or parent["collection"] != document["collection"]):
                            reason = "unavailable_migrated_parent"
                        elif duplicate:
                            status, reason = "duplicate", "duplicate_original"
                        elif competing:
                            reason = "conflicting_destination_version"
                        else:
                            if raw:
                                originals = staging / "originals"
                                originals.mkdir(mode=0o700, exist_ok=True)
                                _private_directory(originals)
                                document["raw_path"] = str(_store_original(originals, *raw)[0])
                            _insert(conn, "legal_documents", document)
                            for chunk in chunks:
                                chunk["collection"] = document["collection"]
                                _insert(conn, "legal_chunks", chunk)
                                conn.execute("INSERT INTO legal_chunks_fts VALUES (?,?,?,?,?,?)",
                                             (chunk["id"], doc_id, chunk["collection"], chunk["jurisdiction"],
                                              f"{document['citation']} {chunk['section_ref']}".strip(), chunk["text"]))
                            seal_document(db, conn, doc_id, provenance)
                            if _verify(conn, *_snapshot(conn, doc_id),
                                       conn.execute("SELECT * FROM legal_evidence_manifests WHERE doc_id=?", (doc_id,)).fetchone()):
                                raise MigrationError("Migrated evidence failed its destination integrity check.")
                            installed = doc_id
                            status = "discovery" if document["collection"] == "unverified_discovery" else "migrated"
                    conn.execute("INSERT INTO corpus_migration_results VALUES (?,?,?,?)", (doc_id, status, reason, installed))
            batches += 1
            if max_batches is not None and batches >= max_batches:
                with db.read_snapshot() as conn:
                    return _report(conn)
        if snapshot_hash(source) != expected_sha256 or _snapshot_fingerprint(source) != fingerprint:
            raise MigrationError("Source snapshot changed before completion.")
        with db.transaction() as conn:
            if _report(conn)["state"] == "in_progress" and _check_staging(db, conn, expected):
                event_id = db.append_event_in_transaction(
                    conn, "evidence-integrity", "migration_completed",
                    "Pinned source and final staging outcomes verified.", _completion_details(conn),
                )
                conn.execute("UPDATE corpus_migration SET state='complete', completion_event_id=?", (event_id,))
            return _report(conn)


def rollback(staging: Path, expected_sha256: str):
    """Remove installed staging rows atomically. Preserve receipts and private originals."""
    check_hash(expected_sha256)
    _private_directory(staging)
    path = staging / STAGING_NAME
    if not path.is_file() or path.is_symlink():
        raise MigrationError("Staging database does not exist.")
    _private_database(path)
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as reader:
        if not reader.execute("SELECT 1 FROM sqlite_master WHERE name='corpus_migration' AND type='table'").fetchone():
            raise MigrationError("Staging database is already in use.")
        existing = reader.execute("SELECT source_sha256 FROM corpus_migration WHERE singleton=1").fetchone()
        if existing != (expected_sha256,):
            raise MigrationError("Rollback identity does not match staging.")
    db = Database(path)
    with db.transaction() as conn:
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name='legal_chunk_embeddings' AND type='table'").fetchone():
            conn.execute("DELETE FROM legal_chunk_embeddings WHERE doc_id IN (SELECT document_id FROM corpus_migration_results)")
        for table, key in (("legal_chunks_fts", "doc_id"), ("legal_evidence_quarantine", "doc_id"),
                           ("legal_evidence_manifests", "doc_id"), ("legal_chunks", "doc_id"), ("legal_documents", "id")):
            conn.execute(f"DELETE FROM {table} WHERE {key} IN (SELECT document_id FROM corpus_migration_results)")
        conn.execute("UPDATE corpus_migration SET state='rolled_back' WHERE state != 'rolled_back'")
        return _report(conn)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_or_staging", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--scope", choices=("synthetic", "authorized-test"))
    parser.add_argument("--originals-root", type=Path)
    parser.add_argument("--staging", type=Path)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--max-batches", type=int)
    parser.add_argument("--rollback", action="store_true")
    args = parser.parse_args()
    try:
        if args.rollback:
            report = rollback(args.source_or_staging, args.sha256)
        else:
            report = migrate(args.source_or_staging, args.sha256, scope=args.scope, staging=args.staging,
                             originals_root=args.originals_root, batch_size=args.batch_size, max_batches=args.max_batches)
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"Corpus migration rejected: {exc}\n")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
