"""Canonical, finite India Code *document metadata* candidate staging.

The manifest is an offline allowlist of indexed official documents reviewed on
28 Dec 2026 IST. It is not a current-law verification, live discovery crawl,
section-level authority, a byte download, or permission to publish. Caller
SHA-256 values are only assertions and are never treated as verified hashes.
"""
from datetime import datetime, timezone
from hashlib import sha256
import re

from lexagent.durable_execution import DurableExecution, ExecutionDenied
from lexagent.service_tasks import ServiceTaskError

TABLE = "statute_document_candidates"
SOURCE_CHECKED_ON = "2026-12-28"
# Exact replacement bitstream URLs observed on the current official India Code
# host; legacy hosts, URL variants, query parameters and fragments are denied.
# See docs/STATUTE-CANDIDATE-PILOT.md for provenance and limits.
_SOURCES = (
    ("The Bharatiya Nyaya Sanhita, 2023", "2023-45", "8007a80e-259b-429d-9ca4-1a2f474b5000"),
    ("The Bharatiya Nagarik Suraksha Sanhita, 2023", "2023-46", "73f93470-5f6a-4f0f-bc23-1309e32b9554"),
    ("The Bharatiya Sakshya Adhiniyam, 2023", "2023-47", "fa0f7526-d871-41f2-a644-2a42952211f5"),
)
STATUSES = frozenset({"pending_review", "approved_metadata_only", "rejected", "superseded"})
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")


def _source_url(bitstream):
    return f"https://indiacode.gov.in/server/api/core/bitstreams/{bitstream}/content"


def _candidate_id(url):
    return "prov_" + sha256(url.encode("ascii")).hexdigest()


def source_manifest():
    """Deterministic discovery of exact indexed sources; no network or model call."""
    return [{"act": act, "act_id": act_id, "source_url": _source_url(bitstream),
             "source_as_of": "2025-10-06", "indexed_source_checked_on": SOURCE_CHECKED_ON}
            for act, act_id, bitstream in _SOURCES]


def _bad_payload():
    return ServiceTaskError(422, "Invalid or non-manifest statute metadata candidate.")


def _asserted_hash(value):
    return isinstance(value, str) and _SHA256.fullmatch(value) is not None


def _timestamp(value):
    if not isinstance(value, str) or len(value) > 35:
        return False
    try:
        timestamp = datetime.fromisoformat(value)
        return timestamp.utcoffset() == timezone.utc.utcoffset(timestamp) and timestamp.isoformat() == value
    except ValueError:
        return False


def _known_source(candidate_id):
    for source in source_manifest():
        if candidate_id == _candidate_id(source["source_url"]):
            return source
    raise ServiceTaskError(404, "Statute metadata candidate not found.")


def _view(row, source):
    # Prevent accidental response or re-persistence of arbitrary document data.
    mandatory = {"id", "act", "source_url", "status", "created_at"}
    optional = {"source_sha256", "source_sha256_asserted", "reviewed_at", "superseded_at", "superseded_by", "supersede_reason", "previous_status", "generation"}
    if (not isinstance(row, dict) or not mandatory <= row.keys() or not row.keys() <= mandatory | optional
            or row["id"] != _candidate_id(source["source_url"]) or row["act"] != source["act"]
            or row["source_url"] != source["source_url"] or not isinstance(row["status"], str) or row["status"] not in STATUSES
            or not _timestamp(row["created_at"])):
        raise ExecutionDenied("Invalid canonical statute candidate state.")
    if ("source_sha256" in row) != ("source_sha256_asserted" in row):
        raise ExecutionDenied("Invalid statute hash assertion state.")
    if "source_sha256" in row and (not _asserted_hash(row["source_sha256"]) or row["source_sha256_asserted"] is not True):
        raise ExecutionDenied("Invalid statute hash assertion state.")
    if row["status"] == "pending_review":
        if "reviewed_at" in row:
            raise ExecutionDenied("Invalid pending review state.")
    elif row["status"] == "superseded":
        if not _timestamp(row.get("superseded_at")) or not isinstance(row.get("supersede_reason"), str):
            raise ExecutionDenied("Invalid superseded state.")
    elif not _timestamp(row.get("reviewed_at")):
        raise ExecutionDenied("Invalid completed review state.")
    return {k: row[k] for k in ("id", "act", "source_url", "status", "source_sha256",
                                 "source_sha256_asserted", "created_at", "superseded_at",
                                 "superseded_by", "supersede_reason", "previous_status", "generation") if k in row}


class DurableProvisions(DurableExecution):
    """A finite one-document-per-source canonical index; no SQLite fallback.

    Creation and review use conditional Firestore commits with the shared
    execution control guard. Conflicts and uncertain responses fail closed;
    callers can read canonical state before deciding whether to retry.
    """
    def list_metadata(self):
        items = []
        # Read only the finite known IDs. Do not scan arbitrary collections.
        for source in source_manifest():
            row, _ = self._read(TABLE, _candidate_id(source["source_url"]), optional=True)
            if row is not None:
                items.append(_view(row, source))
        return sorted(items, key=lambda item: (item["created_at"], item["id"]), reverse=True)

    def submit(self, payload, actor):
        if actor not in {self.settings.owner_email, "service:task_submit"}:
            raise ServiceTaskError(403, "Statute candidate submit authority required.")
        if (not isinstance(payload, dict) or not {"act", "source_url"} <= payload.keys()
                or not payload.keys() <= {"act", "source_url", "source_sha256"}):
            raise _bad_payload()
        act, url = payload["act"], payload["source_url"]
        if not isinstance(act, str) or not isinstance(url, str):
            raise _bad_payload()
        source = next((source for source in source_manifest()
                       if source["act"] == act and source["source_url"] == url), None)
        if source is None:
            raise _bad_payload()
        # Caller-asserted hashes are rejected entirely until byte verification
        # exists: an asserted digest must never occupy the canonical slot.
        if "source_sha256" in payload:
            raise ServiceTaskError(422, "Caller-asserted source_sha256 rejected; byte verification required.")
        provided_hash = None
        candidate_id = _candidate_id(source["source_url"])
        old, old_stamp = self._read(TABLE, candidate_id, optional=True)
        generation = 1
        if old is not None:
            current = _view(old, source)
            if current["status"] != "superseded":
                return {**current, "created": False}
            generation = int(old.get("generation", 1)) + 1
        _, guard = self._running()
        row = {"id": candidate_id, "act": source["act"], "source_url": source["source_url"],
               "status": "pending_review", "created_at": self.clock().isoformat(), "generation": generation}
        # Validate before writing, so no invalid record can be staged.
        public = _view(row, source)
        self._commit([guard, self._write(TABLE, candidate_id, row, old_stamp if old is not None else None)])
        return {**public, "created": True}

    def review(self, candidate_id, payload, actor):
        if actor != self.settings.owner_email:
            raise ServiceTaskError(403, "Owner review required.")
        if not isinstance(payload, dict) or payload.keys() != {"decision"} or payload.get("decision") not in ("approved", "rejected"):
            raise ServiceTaskError(422, "Specify approved or rejected metadata review.")
        source = _known_source(candidate_id)
        row, stamp = self._read(TABLE, candidate_id, optional=True)
        if row is None:
            raise ServiceTaskError(404, "Statute metadata candidate not found.")
        _view(row, source)
        if row["status"] != "pending_review":
            raise ServiceTaskError(409, "Metadata review already completed.")
        _, guard = self._running()
        row.update(status="approved_metadata_only" if payload["decision"] == "approved" else "rejected",
                   reviewed_at=self.clock().isoformat())
        public = _view(row, source)
        self._commit([guard, self._write(TABLE, candidate_id, row, stamp)])
        return public

    def supersede(self, candidate_id, payload, actor):
        """Audited correction: owner supersedes a record; history fields retained,
        resubmission then creates next generation. Never silently edits."""
        if actor != self.settings.owner_email:
            raise ServiceTaskError(403, "Owner supersession required.")
        if (not isinstance(payload, dict) or payload.keys() != {"reason"}
                or not isinstance(payload["reason"], str) or not (3 <= len(payload["reason"].strip()) <= 500)):
            raise ServiceTaskError(422, "Specify supersession reason (3-500 chars).")
        source = _known_source(candidate_id)
        row, stamp = self._read(TABLE, candidate_id, optional=True)
        if row is None:
            raise ServiceTaskError(404, "Statute metadata candidate not found.")
        _view(row, source)
        if row["status"] == "superseded":
            raise ServiceTaskError(409, "Candidate already superseded.")
        _, guard = self._running()
        row.update(previous_status=row["status"], status="superseded",
                   superseded_at=self.clock().isoformat(), superseded_by=actor,
                   supersede_reason=payload["reason"].strip())
        row.pop("reviewed_at", None)
        public = _view(row, source)
        self._commit([guard, self._write(TABLE, candidate_id, row, stamp)])
        return public
