"""Offline audit receipts. Keep the journal and latest receipt outside the database's trust boundary."""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
import re
import sqlite3
import stat
from pathlib import Path

from lexagent.db import Database, audit_event_digest
from lexagent.evidence_integrity import canonical_json, digest

_MAX_LINE = 1024


def _is_hash(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


class CheckpointError(ValueError):
    """The journal is unsafe or the database does not extend its recorded prefix."""


@contextlib.contextmanager
def open_journal(path: Path, *, append: bool):
    """One cooperative writer at a time, with no group or other access."""
    directory = path.parent
    if directory.is_symlink() or not directory.is_dir():
        raise CheckpointError("Use an existing private checkpoint directory.")
    dir_state = directory.stat()
    if dir_state.st_uid != os.geteuid() or stat.S_IMODE(dir_state.st_mode) != 0o700:
        raise CheckpointError("Checkpoint directory must be owner-only (0700).")
    flags = (os.O_RDWR | os.O_APPEND | os.O_CREAT) if append else os.O_RDONLY
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "a+b" if append else "rb") as journal:
        info = os.fstat(journal.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
                info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o600):
            raise CheckpointError("Checkpoint journal must be a private, regular file (0600).")
        fcntl.flock(journal, fcntl.LOCK_EX if append else fcntl.LOCK_SH)
        journal.seek(0)
        yield journal


def _read_journal(journal):
    sequence, previous, previous_count = 1, "GENESIS", -1
    records = []
    while line := journal.readline(_MAX_LINE):
        if not line.endswith(b"\n"):
            raise CheckpointError("Incomplete or oversized checkpoint entry.")
        try:
            payload = json.loads(line)
            record_hash = payload.pop("checkpoint")
            valid = (
                set(payload) == {"version", "index", "events", "audit_head", "previous"} and
                type(payload["version"]) is int and payload["version"] == 1 and
                type(payload["index"]) is int and payload["index"] == sequence and
                type(payload["events"]) is int and payload["events"] > previous_count and
                payload["previous"] == previous and
                (payload["audit_head"] == "GENESIS" if payload["events"] == 0 else _is_hash(payload["audit_head"])) and
                digest(payload) == record_hash
            )
        except (ValueError, TypeError, KeyError, AttributeError):
            valid = False
        if not valid:
            raise CheckpointError("Invalid checkpoint chain.")
        records.append(dict(payload, checkpoint=record_hash))
        sequence += 1
        previous, previous_count = record_hash, payload["events"]
    return records


def _database_state(db_path, required):
    """Verify an exact read snapshot and check each externally retained prefix."""
    points = {record["events"]: record["audit_head"] for record in required}
    count, head = 0, "GENESIS"
    with contextlib.closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        conn.execute("BEGIN")
        for count, row in enumerate(conn.execute("SELECT * FROM execution_events ORDER BY seq"), 1):
            if row["prev_hash"] != head or audit_event_digest(row) != row["entry_hash"]:
                raise CheckpointError("Database audit chain is invalid.")
            head = row["entry_hash"]
            if count in points and points[count] != head:
                raise CheckpointError("Database diverges from a retained audit checkpoint.")
    if points and count < max(points):
        raise CheckpointError("Database is older than a retained audit checkpoint.")
    return count, head


def checkpoint(db: Database | Path, journal_path: Path, *, append: bool = False, expected_receipt: str | None = None):
    """Return a receipt with counts and digests only. Verification requires a retained receipt."""
    db_path = db.path if isinstance(db, Database) else db
    if journal_path.parent.resolve() == db_path.resolve().parent:
        raise CheckpointError("Keep the audit journal outside the database directory.")
    if expected_receipt is not None and not _is_hash(expected_receipt):
        raise CheckpointError("Invalid retained receipt.")
    if not append and expected_receipt is None:
        raise CheckpointError("Recovery verification requires a separately retained receipt.")
    with open_journal(journal_path, append=append) as journal:
        records = _read_journal(journal)
        if records and expected_receipt is None:
            raise CheckpointError("Extending a journal requires its latest retained receipt.")
        if expected_receipt and (not records or records[-1]["checkpoint"] != expected_receipt):
            raise CheckpointError("Journal head does not match the latest retained receipt.")
        events, audit_head = _database_state(db_path, records)
        latest = records[-1] if records else None
        if append and (not latest or latest["events"] != events):
            payload = dict(version=1, index=len(records) + 1, events=events, audit_head=audit_head,
                           previous=latest["checkpoint"] if latest else "GENESIS")
            latest = dict(payload, checkpoint=digest(payload))
            journal.write((canonical_json(latest) + "\n").encode())
            journal.flush()
            os.fsync(journal.fileno())
            dir_fd = os.open(journal_path.parent, os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        return {"database_events": events, **latest}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("append", "verify"))
    parser.add_argument("database", type=Path)
    parser.add_argument("journal", type=Path)
    parser.add_argument("--expected-receipt")
    args = parser.parse_args()
    if not args.database.is_file():
        parser.error("Database file does not exist.")
    try:
        result = checkpoint(args.database, args.journal, append=args.action == "append",
                            expected_receipt=args.expected_receipt)
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"Audit checkpoint rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
