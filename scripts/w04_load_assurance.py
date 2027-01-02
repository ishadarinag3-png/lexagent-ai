"""Measure W04 on a disposable synthetic corpus. This harness never opens a user database."""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
import json
from multiprocessing import get_context
from pathlib import Path
import resource
import sqlite3
from statistics import median
import tempfile
from time import perf_counter, sleep

from lexagent.corpus_migration import migrate, snapshot_hash
from lexagent.db import Database
from lexagent.evidence_integrity import verified_hits
from lexagent.legal_rag import HybridLegalRAG
from lexagent.legal_sources import ingest_primary_bytes


def _stats(samples):
    ordered = sorted(samples)
    return {"n": len(samples), "p50_ms": round(median(samples) * 1000, 2),
            "p95_ms": round(ordered[(95 * len(samples) + 99) // 100 - 1] * 1000, 2),
            "max_ms": round(ordered[-1] * 1000, 2)}


def _sqlite_sizes(db):
    return {r["name"]: r["bytes"] for r in db.query_all(
        "SELECT name, SUM(pgsize) AS bytes FROM dbstat "
        "WHERE name LIKE 'legal_chunks%' OR name='legal_evidence_manifests' GROUP BY name"
    )}


def _reader(db_path, worker, queries):
    db = Database(db_path)
    rag = HybridLegalRAG(db)
    retrieval, verification = [], []
    for i in range(queries):
        query = f"Synthetic written appeal before the district registrar section {worker * queries + i + 1}"
        start = perf_counter()
        hits = rag.search(query, limit=8)
        retrieval.append(perf_counter() - start)
        start = perf_counter()
        checked = verified_hits(db, hits, limit=8)
        verification.append(perf_counter() - start)
        if not checked or [h["id"] for h in checked] != [h["id"] for h in hits]:
            raise RuntimeError("Synthetic retrieval did not preserve verified hits.")
    return retrieval, verification, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss


def _writer(path):
    waits = []
    with closing(sqlite3.connect(path, timeout=15, isolation_level=None)) as conn:
        for _ in range(10):
            start = perf_counter()
            conn.execute("BEGIN IMMEDIATE")
            waits.append(perf_counter() - start)
            conn.execute("UPDATE load_contention SET n=n+1")
            # Fixed synthetic write hold, so independent writers contend.
            sleep(0.008)
            conn.execute("COMMIT")
    return waits


def run_case(count, workers):
    with tempfile.TemporaryDirectory(prefix="w04-synthetic-") as work:
        path = Path(work)
        root = path / "originals"
        db = Database(path / "source.sqlite3")
        rag = HybridLegalRAG(db)
        start = perf_counter()
        for i in range(count):
            text = (
                f"Section {i + 1}. Synthetic written appeal before the district registrar must be filed after notice. "
                f"The fixture identifier is {i + 1} and the record is for a demonstration only.\n"
                f"Section {count + i + 1}. A synthetic written receipt records the filing counter, register and assigned date. "
                f"Demonstration fixture {i + 1} retains a separate administrative index.\n"
            )
            result = ingest_primary_bytes(
                db, root, text.encode(), source_code="INDIACODE", official_url="https://indiacode.gov.in/offline-fixture",
                title=f"Synthetic scale fixture {i + 1}", doc_kind="statute", file_ext="txt",
                verified_official_origin=True, rag=rag,
            )
            if result["collection"] != "authoritative_source":
                raise RuntimeError("Unexpected corpus fixture classification.")
        ingestion = perf_counter() - start
        chunks = db.query_one("SELECT COUNT(*) AS n FROM legal_chunks")["n"]
        sizes = _sqlite_sizes(db)
        source_bytes = sum(p.stat().st_size for p in path.glob("source.sqlite3*"))
        single, overhead, single_ram = _reader(db.path, 0, 12)
        db.execute("CREATE TABLE load_contention(n INTEGER)")
        db.execute("INSERT INTO load_contention VALUES (0)")
        with ProcessPoolExecutor(max_workers=workers * 2, mp_context=get_context("spawn")) as pool:
            start = perf_counter()
            readers = [pool.submit(_reader, db.path, i, 8) for i in range(workers)]
            writes = [pool.submit(_writer, db.path) for _ in range(workers)]
            results = [job.result() for job in readers]
            write_waits = [t for job in writes for t in job.result()]
            concurrent_duration = perf_counter() - start
        snapshot = path / "snapshot.sqlite3"
        with closing(sqlite3.connect(db.path)) as original, closing(sqlite3.connect(snapshot)) as dest:
            original.backup(dest)
            dest.execute("PRAGMA journal_mode=DELETE")
        checksum = snapshot_hash(snapshot)
        staging = path / "staging"
        start = perf_counter()
        partial = migrate(snapshot, checksum, scope="synthetic", staging=staging, originals_root=root,
                          batch_size=16, max_batches=1)
        pause = perf_counter()
        final = migrate(snapshot, checksum, scope="synthetic", staging=staging, originals_root=root, batch_size=16)
        end = perf_counter()
        if partial["state"] != "in_progress" or final["counts"] != {"migrated": count} or final["state"] != "complete":
            raise RuntimeError("Synthetic migration did not resume cleanly.")
        return {
            "scope": "synthetic", "documents": count, "chunks": chunks,
            "ingest_seconds": round(ingestion, 3), "ingest_docs_per_second": round(count / ingestion, 2),
            "source_sqlite_bytes": source_bytes, "index_bytes": sizes,
            "single_read": _stats(single), "verify_top_8": _stats(overhead),
            "concurrent_readers": workers, "concurrent_writers": workers,
            "concurrent_seconds_with_startup": round(concurrent_duration, 3),
            "concurrent_read": _stats([v for ts, _, _ in results for v in ts]),
            "concurrent_verification": _stats([v for _, ts, _ in results for v in ts]),
            "writer_wait_with_8ms_hold": _stats(write_waits),
            "max_process_rss_kib": max(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                                       single_ram, *(result[2] for result in results)),
            "migration_seconds": round(end - start, 3), "migration_resume_seconds": round(end - pause, 3),
            "migration_recovered_from_docs": partial["counts"]["migrated"],
            "publication_allowed": False,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--documents", type=int, required=True)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    if not 17 <= args.documents <= 4096 or not 1 <= args.workers <= 4:
        parser.error("Use 17–4096 synthetic documents and one to four readers and writers.")
    print(json.dumps(run_case(args.documents, args.workers), sort_keys=True))


if __name__ == "__main__":
    main()
