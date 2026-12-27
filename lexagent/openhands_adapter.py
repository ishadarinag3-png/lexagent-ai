"""OpenHands Cloud REST contract. No real credentials or network transport in Phase 2."""

import json
import re
from decimal import Decimal, InvalidOperation

import httpx

V5 = "ishadarinag3-png/crimimal-law-updation-v5-antigravity"
BRANCH = "commercial-launch"
COMMAND = "bun test tests/unit"
PROMPT = (
    "Read only package.json at the specified revision. Return only scripts.test as plain text. "
    "Do not execute commands, change files, contact services or access other data."
)


class CloudError(Exception):
    """Only local reason codes may cross the HTTP boundary."""


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch("[A-Za-z0-9_-]{1,100}", value):
        raise CloudError("invalid_id")
    return value


def amount(value):
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        raise CloudError("unknown_cost") from None
    if not result.is_finite() or result < 0:
        raise CloudError("unknown_cost")
    return result


class OfflineCloud:
    def __init__(self, transport: httpx.MockTransport):
        if type(transport) is not httpx.MockTransport:
            raise ValueError("Only mocked HTTP is authorized")
        self._transport = transport

    async def _request(self, path, *, method="GET", **kwargs):
        async with httpx.AsyncClient(
            base_url="https://app.all-hands.dev/api/",
            transport=self._transport,
            trust_env=False,
            follow_redirects=False,
            timeout=10,
            headers={"Authorization": "Bearer offline-fixture"},
        ) as client:
            try:
                response = await client.request(method, path, **kwargs)
                if response.status_code in (401, 403):
                    raise CloudError("auth_denied")
                if response.status_code == 402:
                    raise CloudError("insufficient_credits")
                if not response.is_success or len(response.content) > 512000:
                    raise CloudError("unconfirmed")
                return response.json() if response.content else None
            except (httpx.HTTPError, ValueError):
                raise CloudError("unconfirmed") from None

    async def credits(self):
        return amount((await self._request("billing/credits"))["credits"])

    async def submit(self, repository, revision):
        if repository != V5 or not re.fullmatch("[a-f0-9]{40}", revision):
            raise CloudError("scope_mismatch")
        data = await self._request(
            "v1/app-conversations",
            method="POST",
            json={
                "selected_repository": V5,
                "selected_branch": BRANCH,
                "git_provider": "github",
                "public": False,
                "initial_message": {
                    "role": "user",
                    "run": True,
                    "content": [
                        {"type": "text", "text": f"{PROMPT} Revision: {revision}."}
                    ],
                },
            },
        )
        return identifier(data["id"])

    async def status(self, remote_id, *, startup=False):
        path = "v1/app-conversations" + ("/start-tasks" if startup else "")
        rows = await self._request(path, params={"ids": identifier(remote_id)})
        if not isinstance(rows, list) or len(rows) != 1 or rows[0]["id"] != remote_id:
            raise CloudError("identity_mismatch")
        return rows[0]

    async def pause(self, sandbox):
        await self._request(f"v1/sandboxes/{identifier(sandbox)}/pause", method="POST")

    async def inspect(self, conversation, revision):
        cid = identifier(conversation)
        git = f"v1/app-conversations/{cid}/git/"
        changes = await self._request(git + "changes", params={"ref": revision})
        if not isinstance(changes, list):
            raise CloudError("invalid_changes")
        # Never follow agent-supplied paths, or return file contents and raw messages.
        if changes:
            return {"changed_files": len(changes), "clean": False}
        diff = await self._request(
            git + "diff", params={"path": "package.json", "ref": revision}
        )
        if (
            not isinstance(diff["original"], str)
            or diff["original"] != diff["modified"]
        ):
            return {"clean": False}
        if json.loads(diff["original"])["scripts"]["test"] != COMMAND:
            raise CloudError("manifest_mismatch")
        events = await self._request(
            f"v1/conversation/{cid}/events/search",
            params={"kind__eq": "MessageEvent", "limit": 100},
        )
        if events.get("next_page_id") or not isinstance(events["items"], list):
            raise CloudError("incomplete_events")
        messages = [
            e["llm_message"]
            for e in events["items"]
            if e["kind"] == "MessageEvent" and e["source"] == "agent"
        ]
        if len(messages) != 1 or messages[0]["role"] != "assistant":
            raise CloudError("ambiguous_result")
        content = messages[0]["content"]
        if (
            len(content) != 1
            or content[0]["type"] != "text"
            or content[0]["text"] != COMMAND
        ):
            raise CloudError("unexpected_result")
        return {"clean": True, "changed_files": 0, "test_command": COMMAND}
