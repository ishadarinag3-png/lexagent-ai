"""Shared fail-closed Firestore reservation primitive; no automatic provisioning.

A single conditional commit writes both the counter and immutable attempt receipt.
No instruction, credential or client data is stored. Missing counters, contention,
ambiguous responses and duplicate receipt IDs deny authorization. An ambiguous
commit is never retried; its reserved capacity remains charged until reconciliation.
"""
from datetime import datetime, timezone
from uuid import uuid4
import httpx


def _authority_ok(fields, settings):
    """Boolean alone is self-asserted: require owner-attributed, provider-named,
    versioned authority verified within 24h, else fail closed."""
    try:
        if fields["enabled"]["booleanValue"] is not True: return False
        if fields["free_tier_verified"]["booleanValue"] is not True: return False
        if fields["verified_by"]["stringValue"] != settings.owner_email: return False
        if not fields["provider"]["stringValue"].strip(): return False
        if int(fields["authority_version"]["integerValue"]) < 1: return False
        when = datetime.fromisoformat(fields["verified_at"]["stringValue"].replace("Z","+00:00"))
        if when.tzinfo is None: when = when.replace(tzinfo=timezone.utc)
        age = datetime.now(timezone.utc) - when
        return age.total_seconds() >= -300 and age.total_seconds() <= 86400
    except Exception:
        return False

class DurableBudget:
    def __init__(self, sync, settings):
        self.sync, self.settings = sync, settings

    def snapshot(self):
        """Read current authoritative reserved usage, not a lagging SQLite ledger."""
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        try:
            fs = self.sync
            r = fs._client.get(f"{fs.base_url}/{fs.collection_name('budget_authority')}/{date}",
                               headers=fs._headers())
            r.raise_for_status()
            fields = r.json()["fields"]
            if (self.settings.free_tier_only is not True
                    or not _authority_ok(fields, self.settings)
                    or fields["date"]["stringValue"] != date
                    or int(fields["request_cap"]["integerValue"]) != self.settings.daily_request_cap
                    or int(fields["token_cap"]["integerValue"]) != self.settings.daily_token_cap):
                return None
            calls, tokens = int(fields["calls"]["integerValue"]), int(fields["tokens"]["integerValue"])
            if min(calls, tokens) < 0:
                return None
            actual = int(fields.get("actual_tokens", {}).get("integerValue", "0"))
            return {"date_utc": date, "calls": calls, "total_tokens": tokens,
                    "reserved_tokens": tokens, "actual_tokens": actual,
                    "reserved_vs_actual_variance": tokens - actual,
                    "accounting": "reserved_not_provider_billing"}
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, RuntimeError):
            return None

    def reserve(self, tokens: int, *, receipt_id: str | None = None, guard_writes=()) -> bool:
        if self.settings.free_tier_only is not True or type(tokens) is not int or tokens < 0:
            return False
        rid = receipt_id or uuid4().hex
        if len(rid) != 32 or any(ch not in "0123456789abcdef" for ch in rid):
            return False
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        try:
            fs = self.sync
            # Idempotent duplicate reconciliation: same receipt+payload already
            # reserved (e.g. ambiguous commit) returns success without re-charge.
            prior = fs._client.get(
                f"{fs.base_url}/{fs.collection_name('budget_attempts')}/{rid}",
                headers=fs._headers())
            if prior.status_code == 200 and "status" in prior.json().get("fields", {}):
                f = prior.json()["fields"]
                return (f["date"]["stringValue"] == date
                        and int(f["tokens"]["integerValue"]) == tokens)
            if prior.status_code not in (200, 404):
                return False
            # A dedicated authority document, not the asynchronously copied ledger.
            name = fs._doc_path("budget_authority", date)
            url = f"{fs.base_url}/{fs.collection_name('budget_authority')}/{date}"
            response = fs._client.get(url, headers=fs._headers())
            response.raise_for_status()
            doc = response.json()
            fields = doc["fields"]
            # Only owner-provisioned, reconciled, explicitly enabled counters.
            if not _authority_ok(fields, self.settings) or fields["date"]["stringValue"] != date:
                return False
            calls = int(fields["calls"]["integerValue"])
            used = int(fields["tokens"]["integerValue"])
            if (int(fields["request_cap"]["integerValue"]) != self.settings.daily_request_cap
                    or int(fields["token_cap"]["integerValue"]) != self.settings.daily_token_cap):
                return False
            if min(calls, used) < 0:
                return False
            if calls + 1 > self.settings.daily_request_cap or used + tokens > self.settings.daily_token_cap:
                return False
            stamp = doc["updateTime"]
            if not isinstance(stamp, str) or not stamp:
                return False
            updated = {**fields, "calls": {"integerValue": str(calls + 1)},
                       "tokens": {"integerValue": str(used + tokens)}}
            receipt = {
                "date": {"stringValue": date}, "tokens": {"integerValue": str(tokens)},
                "actual_tokens": {"integerValue": "-1"},
                "status": {"stringValue": "reserved_no_replay"},
            }
            writes = [
                {"update": {"name": name, "fields": updated},
                 "currentDocument": {"updateTime": stamp}},
                {"update": {"name": fs._doc_path("budget_attempts", rid), "fields": receipt},
                 "currentDocument": {"exists": False}},
            ]
            result = fs._client.post(f"{fs.base_url}:commit", headers=fs._headers(),
                                     json={"writes": [*writes, *guard_writes]})
            result.raise_for_status()
            body = result.json()
            return bool(body.get("commitTime")) and len(body.get("writeResults", [])) == 2 + len(guard_writes)
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, RuntimeError):
            return False


    def reconcile_actual(self, receipt_id, actual_tokens):
        """Record reserved-vs-actual once; reservation counter is never refunded."""
        if type(actual_tokens) is not int or actual_tokens < 0:
            return False
        rid = receipt_id or ""
        if len(rid) != 32 or any(ch not in "0123456789abcdef" for ch in rid):
            return False
        try:
            fs = self.sync
            url = f"{fs.base_url}/{fs.collection_name('budget_attempts')}/{rid}"
            doc = fs._client.get(url, headers=fs._headers())
            doc.raise_for_status()
            body = doc.json(); fields = body["fields"]
            prior = int(fields.get("actual_tokens", {}).get("integerValue", "-1"))
            if prior >= 0:
                return prior == actual_tokens  # idempotent; conflicting actual denied
            updated = {**fields, "actual_tokens": {"integerValue": str(actual_tokens)},
                       "status": {"stringValue": "reconciled"}}
            result = fs._client.post(f"{fs.base_url}:commit", headers=fs._headers(), json={"writes": [
                {"update": {"name": fs._doc_path("budget_attempts", rid), "fields": updated},
                 "currentDocument": {"updateTime": body["updateTime"]}}]})
            result.raise_for_status()
            out = result.json()
            return bool(out.get("commitTime")) and len(out.get("writeResults", [])) == 1
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, RuntimeError):
            return False
