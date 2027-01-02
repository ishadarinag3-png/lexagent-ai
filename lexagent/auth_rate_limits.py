"""Transactional rolling-window limits shared by processes on one SQLite volume."""
import time

from lexagent.db import Database

POLICIES = {"login": 10, "owner": 30, "service": 120}
WINDOW_SECONDS = 60
# Bound storage under address churn. Deny new events if a namespace fills.
MAX_EVENTS_PER_POLICY = 16_384


class AuthRateLimits:
    def __init__(self, db: Database):
        self.db = db
        with db.transaction() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS auth_rate_events (
                    policy TEXT NOT NULL, subject TEXT NOT NULL, expires REAL NOT NULL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS auth_rate_by_subject ON auth_rate_events(policy, subject)")
            conn.execute("CREATE INDEX IF NOT EXISTS auth_rate_by_expiry ON auth_rate_events(expires)")

    def allow(self, policy: str, subject: str, *, successful_login: bool = False) -> bool:
        """Check and record one event. A successful, unblocked login clears its bucket."""
        limit = POLICIES[policy]
        if successful_login and policy != "login":
            raise ValueError("Only a successful login can clear a rate limit.")
        with self.db.transaction() as conn:
            now = time.time()
            conn.execute("DELETE FROM auth_rate_events WHERE expires <= ?", (now,))
            count = conn.execute(
                "SELECT COUNT(*) FROM auth_rate_events WHERE policy = ? AND subject = ?", (policy, subject)
            ).fetchone()[0]
            if count >= limit:
                return False
            if successful_login:
                conn.execute("DELETE FROM auth_rate_events WHERE policy = ? AND subject = ?", (policy, subject))
                return True
            total = conn.execute("SELECT COUNT(*) FROM auth_rate_events WHERE policy = ?", (policy,)).fetchone()[0]
            if total >= MAX_EVENTS_PER_POLICY:
                return False
            conn.execute("INSERT INTO auth_rate_events VALUES (?, ?, ?)", (policy, subject, now + WINDOW_SECONDS))
            return True
