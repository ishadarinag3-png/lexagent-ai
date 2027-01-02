"""SQLite credential storage for future owner passkeys. No API routes.

Callers must establish fresh owner authority for enrollment and recovery.
Store public credential data only. Challenge verification belongs to WebAuthn.
"""
from dataclasses import dataclass

from lexagent.db import Database, utc_now_iso


@dataclass(frozen=True)
class Passkey:
    credential_id: bytes
    public_key: bytes
    sign_count: int


class PasskeyStore:
    def __init__(self, db: Database, *, owner: str, rp_id: str):
        self.db = db
        self.owner = owner
        self.rp_id = rp_id
        with db.transaction() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS owner_passkeys (
                    owner TEXT NOT NULL, rp_id TEXT NOT NULL, credential_id BLOB NOT NULL,
                    public_key BLOB NOT NULL, sign_count INTEGER NOT NULL CHECK(sign_count >= 0),
                    enrolled_at TEXT NOT NULL, revoked_at TEXT,
                    PRIMARY KEY(rp_id, credential_id)
                )
            """)

    def enroll_verified(self, credential: Passkey) -> None:
        """Persist an already verified registration. Revoked IDs cannot be reused."""
        if not credential.credential_id or not credential.public_key:
            raise ValueError("Credential ID and public key required.")
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO owner_passkeys VALUES (?, ?, ?, ?, ?, ?, NULL)",
                (self.owner, self.rp_id, credential.credential_id, credential.public_key,
                 credential.sign_count, utc_now_iso()),
            )
            self.db.append_event_in_transaction(
                conn, "cybersecurity", "passkey_enrolled", "Stored verified passkey public credential."
            )

    def get_active(self, credential_id: bytes) -> Passkey | None:
        row = self.db.query_one(
            "SELECT public_key, sign_count FROM owner_passkeys WHERE owner = ? AND rp_id = ? "
            "AND credential_id = ? AND revoked_at IS NULL", (self.owner, self.rp_id, credential_id)
        )
        return Passkey(credential_id, row["public_key"], row["sign_count"]) if row else None

    def record_verified_assertion(self, credential: Passkey, new_count: int) -> bool:
        """Commit a verified assertion after one-use challenge validation.

        Zero counters are allowed by WebAuthn. Concurrent positive counters
        and revocations are checked against the credential at commit time.
        """
        if new_count <= credential.sign_count and (new_count != 0 or credential.sign_count != 0):
            return False
        with self.db.transaction() as conn:
            result = conn.execute(
                "UPDATE owner_passkeys SET sign_count = ? WHERE owner = ? AND rp_id = ? "
                "AND credential_id = ? AND public_key = ? AND sign_count = ? AND revoked_at IS NULL",
                (new_count, self.owner, self.rp_id, credential.credential_id,
                 credential.public_key, credential.sign_count),
            )
            return result.rowcount == 1

    def revoke_after_recovery(self, credential_id: bytes) -> bool:
        """Revoke one credential after owner recovery and preserve other devices."""
        with self.db.transaction() as conn:
            result = conn.execute(
                "UPDATE owner_passkeys SET revoked_at = ? WHERE owner = ? AND rp_id = ? "
                "AND credential_id = ? AND revoked_at IS NULL",
                (utc_now_iso(), self.owner, self.rp_id, credential_id),
            )
            if result.rowcount != 1:
                return False
            self.db.append_event_in_transaction(
                conn, "cybersecurity", "passkey_revoked", "Revoked a passkey after owner recovery."
            )
            return True
