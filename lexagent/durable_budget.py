"""Shared fail-closed Firestore reservation primitive; no automatic provisioning.

A single conditional commit writes both the counter and immutable attempt receipt.
No instruction, credential or client data is stored. Missing counters, contention,
ambiguous responses and duplicate receipt IDs deny authorization. An ambiguous
commit is never retried; its reserved capacity remains charged until reconciliation.
"""
from datetime import datetime, timezone
from uuid import uuid4
import httpx


class DurableBudget:
    def __init__(self, sync, settings):
        self.sync, self.settings = sync, settings

    def reserve(self, tokens: int, *, receipt_id: str | None = None) -> bool:
        if self.settings.free_tier_only is not True or type(tokens) is not int or tokens < 0:
            return False
        rid = receipt_id or uuid4().hex
        if len(rid) != 32 or any(ch not in "0123456789abcdef" for ch in rid):
            return False
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        try:
            fs = self.sync
            # A dedicated authority document, not the asynchronously copied ledger.
            name = fs._doc_path("budget_authority", date)
            url = f"{fs.base_url}/{fs.collection_name('budget_authority')}/{date}"
            response = fs._client.get(url, headers=fs._headers())
            response.raise_for_status()
            doc = response.json()
            fields = doc["fields"]
            # Only owner-provisioned, reconciled, explicitly enabled counters.
            if fields["enabled"]["booleanValue"] is not True or fields["date"]["stringValue"] != date:
                return False
            if fields["free_tier_verified"]["booleanValue"] is not True:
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
                "status": {"stringValue": "reserved_no_replay"},
            }
            writes = [
                {"update": {"name": name, "fields": updated},
                 "currentDocument": {"updateTime": stamp}},
                {"update": {"name": fs._doc_path("budget_attempts", rid), "fields": receipt},
                 "currentDocument": {"exists": False}},
            ]
            result = fs._client.post(f"{fs.base_url}:commit", headers=fs._headers(),
                                     json={"writes": writes})
            result.raise_for_status()
            body = result.json()
            return bool(body.get("commitTime")) and len(body.get("writeResults", [])) == 2
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, RuntimeError):
            return False
