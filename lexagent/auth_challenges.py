"""Offline WebAuthn challenge storage for processes sharing a SQLite volume."""
from __future__ import annotations

from hashlib import sha256
from secrets import token_bytes
import time

from lexagent.db import Database

MAX_ACTIVE = 4096
TTL_SECONDS = 120
PURPOSES = frozenset({"register", "authenticate"})


class ChallengeStore:
    """Calls require a trusted session binding and an already validated RP ID."""

    def __init__(self, db: Database):
        self.db = db
        with db.transaction() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS auth_challenges (
                    fingerprint TEXT PRIMARY KEY, session_binding TEXT NOT NULL, rp_id TEXT NOT NULL,
                    purpose TEXT NOT NULL, expires REAL NOT NULL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS auth_challenges_expires ON auth_challenges(expires)")

    @staticmethod
    def _binding(session: str, rp_id: str, purpose: str) -> str:
        if (not isinstance(session, str) or not 1 <= len(session) <= 512 or
                not isinstance(rp_id, str) or not 1 <= len(rp_id) <= 253 or purpose not in PURPOSES):
            raise ValueError("Invalid challenge binding.")
        return sha256(session.encode()).hexdigest()

    def issue(self, *, session: str, rp_id: str, purpose: str) -> bytes:
        binding = self._binding(session, rp_id, purpose)
        challenge = token_bytes(32)
        with self.db.transaction() as conn:
            now = time.time()
            conn.execute("DELETE FROM auth_challenges WHERE expires <= ?", (now,))
            if conn.execute("SELECT COUNT(*) FROM auth_challenges").fetchone()[0] >= MAX_ACTIVE:
                raise ValueError("Challenge store is full.")
            conn.execute("INSERT INTO auth_challenges VALUES (?, ?, ?, ?, ?)",
                         (sha256(challenge).hexdigest(), binding, rp_id, purpose, now + TTL_SECONDS))
        return challenge

    def consume(self, challenge: bytes, *, session: str, rp_id: str, purpose: str) -> bool:
        binding = self._binding(session, rp_id, purpose)
        if type(challenge) is not bytes or len(challenge) != 32:
            return False
        with self.db.transaction() as conn:
            result = conn.execute(
                "DELETE FROM auth_challenges WHERE fingerprint = ? AND session_binding = ? "
                "AND rp_id = ? AND purpose = ? AND expires > ?",
                (sha256(challenge).hexdigest(), binding, rp_id, purpose, time.time()),
            )
            return result.rowcount == 1
