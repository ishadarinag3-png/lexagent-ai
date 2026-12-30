"""Canonical revocable owner device credentials, independent of the SQLite mirror.

The isolated runtime Firestore collection contains only keyed digests and bounded
device metadata, never the bearer token, cookie value, CSRF token, or instructions.
A single capped document gives logout-all and concurrent updates CAS semantics.
No provisioning, SQL migration, or automatic fallback is performed.
"""
from datetime import timedelta
import hashlib
import hmac
import re
import secrets

from lexagent.auth_sessions import (
    PERSISTENT_TTL_DAYS, EPHEMERAL_TTL_HOURS, IDLE_TIMEOUT_HOURS,
    RENEW_AFTER_HOURS, ROTATE_AFTER_DAYS, ROTATION_GRACE_SECONDS,
    _parse_iso, _utcnow, parse_device_label, public_session_view,
)
from lexagent.durable_execution import DurableExecution, ExecutionDenied

TABLE = "owner_device_authority"
KEY = "v1"
MAX_DEVICES = 30


class DurableOwnerSessions:
    def __init__(self, sync, settings, clock=_utcnow):
        self.store = DurableExecution(sync, settings)
        self.clock = clock
        secret = settings.resolve_owner_token()
        if not secret:
            raise ExecutionDenied("Owner session authority unavailable.")
        self.key = secret.encode("utf-8")
        self.generation = self._digest("generation", "v1")

    def _digest(self, domain, value):
        return hmac.new(self.key, ("lexagent-owner:" + domain + ":" + value).encode(), hashlib.sha256).hexdigest()

    def _empty(self):
        return {"version": 1, "generation": self.generation, "devices": []}

    def _read(self):
        state, stamp = self.store._read(TABLE, KEY, optional=True)
        if state is None:
            return self._empty(), stamp
        if (state.get("version") != 1 or not isinstance(state.get("generation"), str)
                or not isinstance(state.get("devices"), list) or len(state["devices"]) > MAX_DEVICES):
            raise ExecutionDenied("Invalid owner session authority.")
        if not hmac.compare_digest(state["generation"], self.generation):
            return self._empty(), stamp
        ids = set()
        for row in state["devices"]:
            if (not isinstance(row, dict) or not isinstance(row.get("id"), str)
                    or not re.fullmatch(r"ses_[a-f0-9]{32}", row["id"]) or row["id"] in ids
                    or row.get("status") not in {"active", "revoked"}
                    or type(row.get("remember_device")) is not bool
                    or not isinstance(row.get("token_hash"), str)
                    or not re.fullmatch(r"[a-f0-9]{64}", row["token_hash"])
                    or not isinstance(row.get("prev_token_hash"), str)
                    or (row["prev_token_hash"] and not re.fullmatch(r"[a-f0-9]{64}", row["prev_token_hash"]))
                    or not isinstance(row.get("device_label"), str) or len(row["device_label"]) > 60):
                raise ExecutionDenied("Invalid owner session record.")
            ids.add(row["id"])
        return state, stamp

    def _commit(self, state, stamp):
        self.store._commit([self.store._write(TABLE, KEY, state, stamp)])

    def _valid(self, row, now):
        if row.get("status") != "active":
            return False
        created, seen, rotated, expires = (_parse_iso(row.get(k, "")) for k in
                                          ("created_at", "last_seen_at", "last_rotated_at", "expires_at"))
        if not all((created, seen, rotated, expires)):
            return False
        ttl = timedelta(days=PERSISTENT_TTL_DAYS) if row["remember_device"] else timedelta(hours=EPHEMERAL_TTL_HOURS)
        idle_ok = True if row["remember_device"] else (now - seen <= timedelta(hours=IDLE_TIMEOUT_HOURS))
        return (created <= seen <= now and created <= rotated <= now and
                now < min(expires, created + ttl) and idle_ok)

    def _find(self, state, raw, now):
        if not isinstance(raw, str) or not re.fullmatch(r"lxs_[A-Za-z0-9_-]{48}", raw):
            return None, False
        digest = self._digest("cookie", raw)
        for row in state["devices"]:
            if not self._valid(row, now):
                continue
            if hmac.compare_digest(row["token_hash"], digest):
                return row, False
            prev_exp = _parse_iso(row.get("prev_token_expires_at", ""))
            if row["prev_token_hash"] and prev_exp and now < prev_exp and hmac.compare_digest(row["prev_token_hash"], digest):
                return row, True
        return None, False

    def _view(self, row, raw, *, previous=False):
        now = self.clock()
        return {**row, "csrf_token": self._digest("csrf", raw),
                "_used_prev": previous,
                "_needs_renewal": not previous and now - _parse_iso(row["last_seen_at"]) >= timedelta(hours=RENEW_AFTER_HOURS),
                "_needs_rotation": not previous and now - _parse_iso(row["last_rotated_at"]) >= timedelta(days=ROTATE_AFTER_DAYS)}

    def create_session(self, *, owner_email, remember_device=True, user_agent="", device_label="", replace_token=""):
        state, stamp = self._read()
        now = self.clock()
        old, previous = self._find(state, replace_token, now)
        # Fresh bearer login replaces this browser's existing device, not all devices.
        if old is not None and not previous:
            old.update(status="revoked", revoked_at=now.isoformat(), revoked_reason="fresh_login",
                       prev_token_hash="", prev_token_expires_at="")
        active = [r for r in state["devices"] if self._valid(r, now)]
        if len(active) >= MAX_DEVICES:
            raise ExecutionDenied("Owner device limit reached; revoke a device first.")
        # Keep recent revoked metadata where space permits, never evict active sessions.
        inactive = [r for r in state["devices"] if r not in active]
        state["devices"] = active + inactive[-(MAX_DEVICES-len(active)-1):] if MAX_DEVICES-len(active)-1 else active
        raw = "lxs_" + secrets.token_urlsafe(36)
        ttl = timedelta(days=PERSISTENT_TTL_DAYS) if remember_device else timedelta(hours=EPHEMERAL_TTL_HOURS)
        row = {"id": "ses_" + secrets.token_hex(16), "token_hash": self._digest("cookie", raw),
               "prev_token_hash": "", "prev_token_expires_at": "",
               "remember_device": bool(remember_device), "device_label": parse_device_label(user_agent),
               "status": "active", "created_at": now.isoformat(), "last_seen_at": now.isoformat(),
               "last_rotated_at": now.isoformat(), "expires_at": (now + ttl).isoformat(),
               "revoked_at": None, "revoked_reason": ""}
        state["devices"].append(row)
        self._commit(state, stamp)
        return raw, self._view(row, raw)

    def resolve_session(self, raw_token):
        if not isinstance(raw_token, str) or not re.fullmatch(r"lxs_[A-Za-z0-9_-]{48}", raw_token):
            return None
        state, _ = self._read()
        row, previous = self._find(state, raw_token, self.clock())
        return self._view(row, raw_token, previous=previous) if row else None

    def _current(self, state, session_id, raw, now):
        row, previous = self._find(state, raw, now)
        return row if row and row["id"] == session_id and not previous else None

    def renew_session(self, session_id, *, raw_token=""):
        state, stamp = self._read()
        now = self.clock()
        row = self._current(state, session_id, raw_token, now)
        if not row:
            return None
        row["last_seen_at"] = now.isoformat()
        self._commit(state, stamp)
        return self._view(row, raw_token)

    def rotate_session(self, session_id, *, allow_grace=False, raw_token=""):
        state, stamp = self._read()
        now = self.clock()
        row = self._current(state, session_id, raw_token, now)
        if not row:
            return None
        raw = "lxs_" + secrets.token_urlsafe(36)
        row.update(prev_token_hash=row["token_hash"] if allow_grace else "",
                   prev_token_expires_at=(now + timedelta(seconds=ROTATION_GRACE_SECONDS)).isoformat() if allow_grace else "",
                   token_hash=self._digest("cookie", raw), last_seen_at=now.isoformat(),
                   last_rotated_at=now.isoformat())
        self._commit(state, stamp)
        return raw, self._view(row, raw)

    def revoke_session(self, session_id, *, reason="owner_revoked"):
        state, stamp = self._read()
        row = next((r for r in state["devices"] if r["id"] == session_id), None)
        if not row:
            return False
        row.update(status="revoked", revoked_at=self.clock().isoformat(), revoked_reason=reason,
                   prev_token_hash="", prev_token_expires_at="")
        self._commit(state, stamp)
        return True

    def revoke_all_sessions(self, *, reason="logout_all_devices"):
        state, stamp = self._read()
        count = 0
        for row in state["devices"]:
            if row["status"] == "active":
                row.update(status="revoked", revoked_at=self.clock().isoformat(), revoked_reason=reason,
                           prev_token_hash="", prev_token_expires_at="")
                count += 1
        if count:
            self._commit(state, stamp)
        return count

    def list_sessions(self, *, current_session_id="", include_revoked=True, limit=30):
        state, _ = self._read()
        rows = [r for r in state["devices"] if include_revoked or self._valid(r, self.clock())]
        return [public_session_view(r, current_id=current_session_id)
                for r in sorted(rows, key=lambda r: r["created_at"], reverse=True)[:limit]]
