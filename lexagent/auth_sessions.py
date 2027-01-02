"""Server-managed persistent owner authentication sessions with rotation, sliding renewal, CSRF & revocation.

Security invariants:
- Never stores the raw Owner Bearer Token OR the raw session cookie value (only SHA-256 `token_hash`).
- Session cookies use HttpOnly, Secure (on HTTPS), SameSite=Lax, Path=/, with 180-day absolute lifetime (15,552,000s)
  and no short inactivity timeout when `remember_device=True` (browser-session cookie / 24h server expiry when False).
- Every cookie-authenticated mutating request requires constant-time `X-CSRF-Token` verification + same-origin check.
- Automatic token rotation (>7 days since last rotation) with optional 60s race-window grace on passive GETs;
  explicit manual rotation/revocation invalidates the old token immediately.
- Cloud Run deployments store revocable keyed-digest device records in isolated LexAgent Firestore (`durable_owner_sessions.py`);
  local SQLite `owner_sessions` are deliberately NOT mirrored by `firestore_sync.py`.
"""

from __future__ import annotations

import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

from lexagent.db import Database, new_id
from lexagent.security import hash_token

SESSION_COOKIE_NAME = "lex_session"
CSRF_COOKIE_NAME = "lex_csrf"
PERSISTENT_TTL_DAYS = 180
IDLE_TIMEOUT_HOURS = 72  # applies only to non-trusted (remember_device=False) sessions
EPHEMERAL_TTL_HOURS = 24
RENEW_AFTER_HOURS = 24
ROTATE_AFTER_DAYS = 7
ROTATION_GRACE_SECONDS = 60


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _parse_iso(val: str) -> Optional[datetime]:
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def parse_device_label(user_agent: str) -> str:
    """Return a privacy-minimal human-readable device label without storing raw UA strings."""
    ua = (user_agent or "").lower()
    if "iphone" in ua:
        os_name = "iPhone"
    elif "ipad" in ua:
        os_name = "iPad"
    elif "android" in ua:
        os_name = "Android"
    elif "macintosh" in ua or "mac os" in ua:
        os_name = "Mac"
    elif "windows" in ua:
        os_name = "Windows"
    elif "linux" in ua:
        os_name = "Linux"
    else:
        return "Browser / Device"

    if "edg/" in ua:
        br = "Edge"
    elif "crios/" in ua or "chrome/" in ua:
        br = "Chrome"
    elif "fxios/" in ua or "firefox/" in ua:
        br = "Firefox"
    elif "safari/" in ua:
        br = "Safari"
    else:
        br = "App"
    return f"{os_name} {br}"


def public_session_view(row: Dict[str, Any], *, current_id: str = "") -> Dict[str, Any]:
    """Strip sensitive fields (`token_hash`, `prev_token_hash`, `csrf_token`) before returning to UI."""
    return {
        "id": row["id"],
        "device_label": row.get("device_label", "Unknown Device"),
        "remember_device": bool(row.get("remember_device", 1)),
        "status": row.get("status", "active"),
        "created_at": row.get("created_at", ""),
        "last_seen_at": row.get("last_seen_at", ""),
        "last_rotated_at": row.get("last_rotated_at", ""),
        "expires_at": row.get("expires_at", ""),
        "revoked_at": row.get("revoked_at"),
        "revoked_reason": row.get("revoked_reason", ""),
        "is_current": bool(current_id and row["id"] == current_id),
    }


def create_session(
    db: Database,
    *,
    owner_email: str,
    remember_device: bool = True,
    user_agent: str = "",
    device_label: str = "",
) -> Tuple[str, Dict[str, Any]]:
    now = _utcnow()
    ttl = timedelta(days=PERSISTENT_TTL_DAYS) if remember_device else timedelta(hours=EPHEMERAL_TTL_HOURS)
    exp = now + ttl
    sid = new_id("ses")
    raw_token = f"lxs_{secrets.token_urlsafe(36)}"
    csrf = secrets.token_urlsafe(24)
    label = (device_label.strip()[:60] or parse_device_label(user_agent))
    db.execute(
        "INSERT INTO owner_sessions ("
        "id, token_hash, prev_token_hash, prev_token_expires_at, csrf_token, owner_email, "
        "device_label, remember_device, status, created_at, last_seen_at, last_rotated_at, expires_at"
        ") VALUES (?, ?, '', '', ?, ?, ?, ?, 'active', ?, ?, ?, ?)",
        (
            sid,
            hash_token(raw_token),
            csrf,
            owner_email,
            label,
            1 if remember_device else 0,
            _iso(now),
            _iso(now),
            _iso(now),
            _iso(exp),
        ),
    )
    row = db.query_one("SELECT * FROM owner_sessions WHERE id = ?", (sid,))
    assert row is not None
    return raw_token, row


def resolve_session(db: Database, raw_token: Optional[str]) -> Optional[Dict[str, Any]]:
    """Lookup an active, non-expired session by SHA-256 hash (supporting 60s rotation grace)."""
    if not raw_token or len(raw_token.strip()) < 20:
        return None
    th = hash_token(raw_token.strip())
    now = _utcnow()
    row = db.query_one("SELECT * FROM owner_sessions WHERE token_hash = ?", (th,))
    used_prev = False
    if row is None:
        row = db.query_one("SELECT * FROM owner_sessions WHERE prev_token_hash = ? AND prev_token_hash != ''", (th,))
        if row is not None:
            grace_exp = _parse_iso(str(row.get("prev_token_expires_at") or ""))
            if not grace_exp or grace_exp <= now:
                return None
            used_prev = True
    if row is None or row.get("status") != "active":
        return None
    exp = _parse_iso(str(row.get("expires_at") or ""))
    if not exp or exp <= now:
        return None
    remember = bool(row.get("remember_device", 1))
    ttl = timedelta(days=PERSISTENT_TTL_DAYS) if remember else timedelta(hours=EPHEMERAL_TTL_HOURS)
    created = _parse_iso(str(row.get("created_at") or ""))
    if created and now - created >= ttl:
        return None  # absolute lifetime cap; sliding renewal cannot extend past 180 days
    last_seen0 = _parse_iso(str(row.get("last_seen_at") or ""))
    if not remember and last_seen0 and now - last_seen0 > timedelta(hours=IDLE_TIMEOUT_HOURS):
        return None  # idle timeout applies only to non-trusted sessions

    last_seen = _parse_iso(str(row.get("last_seen_at") or "")) or now
    last_rot = _parse_iso(str(row.get("last_rotated_at") or "")) or now
    needs_renewal = (now - last_seen) >= timedelta(hours=RENEW_AFTER_HOURS)
    needs_rotation = (not used_prev) and ((now - last_rot) >= timedelta(days=ROTATE_AFTER_DAYS))
    out = dict(row)
    out["_used_prev"] = used_prev
    out["_needs_renewal"] = needs_renewal and not used_prev
    out["_needs_rotation"] = needs_rotation
    return out


def renew_session(db: Database, session_id: str, *, raw_token: str = "") -> Optional[Dict[str, Any]]:
    row = db.query_one("SELECT * FROM owner_sessions WHERE id = ? AND status = 'active'", (session_id,))
    if not row:
        return None
    if raw_token and (not hmac.compare_digest(row["token_hash"], hash_token(raw_token)) or resolve_session(db, raw_token) is None):
        return None
    now = _utcnow()
    ttl = timedelta(days=PERSISTENT_TTL_DAYS) if bool(row.get("remember_device", 1)) else timedelta(hours=EPHEMERAL_TTL_HOURS)
    exp = now + ttl
    # Absolute cap: rotation never extends beyond created_at + TTL.
    try:
        created = datetime.fromisoformat(str(row.get("created_at", "")).replace("Z", "+00:00"))
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        exp = min(exp, created + ttl)
    except (ValueError, TypeError):
        pass
    if exp <= now:
        return None
    created = _parse_iso(str(row.get("created_at") or ""))
    if created:
        exp = min(exp, created + ttl)
    db.execute(
        "UPDATE owner_sessions SET last_seen_at = ?, expires_at = ? WHERE id = ?",
        (_iso(now), _iso(exp), session_id),
    )
    return db.query_one("SELECT * FROM owner_sessions WHERE id = ?", (session_id,))


def rotate_session(db: Database, session_id: str, *, allow_grace: bool = False, raw_token: str = "") -> Optional[Tuple[str, Dict[str, Any]]]:
    """Rotate opaque session token & CSRF token in place. Explicit rotation revokes old token immediately."""
    row = db.query_one("SELECT * FROM owner_sessions WHERE id = ? AND status = 'active'", (session_id,))
    if not row:
        return None
    if raw_token and (not hmac.compare_digest(row["token_hash"], hash_token(raw_token)) or resolve_session(db, raw_token) is None):
        return None
    now = _utcnow()
    ttl = timedelta(days=PERSISTENT_TTL_DAYS) if bool(row.get("remember_device", 1)) else timedelta(hours=EPHEMERAL_TTL_HOURS)
    created = _parse_iso(row.get("created_at", ""))
    if not created or created + ttl <= now:
        return None
    exp = min(now + ttl, created + ttl)
    new_raw = f"lxs_{secrets.token_urlsafe(36)}"
    new_csrf = secrets.token_urlsafe(24)
    prev_hash = row["token_hash"] if allow_grace else ""
    prev_exp = _iso(now + timedelta(seconds=ROTATION_GRACE_SECONDS)) if allow_grace else ""
    db.execute(
        "UPDATE owner_sessions SET token_hash = ?, prev_token_hash = ?, prev_token_expires_at = ?, "
        "csrf_token = ?, last_seen_at = ?, last_rotated_at = ?, expires_at = ? WHERE id = ?",
        (hash_token(new_raw), prev_hash, prev_exp, new_csrf, _iso(now), _iso(now), _iso(exp), session_id),
    )
    updated = db.query_one("SELECT * FROM owner_sessions WHERE id = ?", (session_id,))
    assert updated is not None
    return new_raw, updated


def revoke_session(db: Database, session_id: str, *, reason: str = "owner_revoked") -> bool:
    now = _iso(_utcnow())
    cur = db.query_one("SELECT id FROM owner_sessions WHERE id = ?", (session_id,))
    if not cur:
        return False
    db.execute(
        "UPDATE owner_sessions SET status = 'revoked', prev_token_hash = '', prev_token_expires_at = '', "
        "revoked_at = ?, revoked_reason = ? WHERE id = ?",
        (now, reason[:120], session_id),
    )
    return True


def revoke_all_sessions(db: Database, *, reason: str = "logout_all_devices") -> int:
    now = _iso(_utcnow())
    active = db.query_all("SELECT id FROM owner_sessions WHERE status = 'active'")
    db.execute(
        "UPDATE owner_sessions SET status = 'revoked', prev_token_hash = '', prev_token_expires_at = '', "
        "revoked_at = ?, revoked_reason = ? WHERE status = 'active'",
        (now, reason[:120]),
    )
    return len(active)


def list_sessions(db: Database, *, current_session_id: str = "", include_revoked: bool = True, limit: int = 30) -> List[Dict[str, Any]]:
    if include_revoked:
        rows = db.query_all("SELECT * FROM owner_sessions ORDER BY created_at DESC LIMIT ?", (limit,))
    else:
        rows = db.query_all("SELECT * FROM owner_sessions WHERE status = 'active' ORDER BY last_seen_at DESC LIMIT ?", (limit,))
    return [public_session_view(r, current_id=current_session_id) for r in rows]


def verify_csrf(session_row: Dict[str, Any], header_token: Optional[str], *, origin: Optional[str], referer: Optional[str], host: Optional[str], scheme: str = "https") -> bool:
    """Validate X-CSRF-Token in constant time + enforce same-origin when Origin/Referer is present."""
    if session_row.get("_used_prev"):
        return False
    expected = str(session_row.get("csrf_token") or "")
    if not expected or not header_token:
        return False
    if not header_token.isascii() or not hmac.compare_digest(header_token.strip(), expected):
        return False
    if not host or scheme not in ("https", "http"):
        return False

    def authority(value: str, *, bare: bool):
        if not value.isascii() or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError
        parsed = urlsplit(value)
        if (parsed.scheme != scheme or not parsed.hostname or parsed.username is not None
                or parsed.netloc.endswith(":") or "\\" in value or "#" in value
                or (bare and value.lower() != f"{scheme}://{parsed.netloc.lower()}")):
            raise ValueError
        port = parsed.port
        return parsed.hostname, port if port is not None else (443 if scheme == "https" else 80)

    try:
        expected_origin = authority(f"{scheme}://{host}", bare=True)
        if origin is not None and authority(origin, bare=True) != expected_origin:
            return False
        if referer is not None and authority(referer, bare=False) != expected_origin:
            return False
    except ValueError:
        return False
    return True


def session_is_fresh(row: Dict[str, Any], now: Optional[datetime] = None) -> bool:
    """Only a genuine bearer-authenticated login is step-up, never cookie rotation."""
    created = _parse_iso(str(row.get("created_at") or ""))
    now = now or _utcnow()
    return bool(created and not row.get("_used_prev") and timedelta(0) <= now - created <= timedelta(minutes=15))
