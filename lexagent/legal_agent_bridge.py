"""Connects the Legal Intelligence Verification Engine to LexAgent's Chief & specialist agents.

Every delegation step emits genuine persisted `agent_messages` handoffs and
hash-chained `execution_events` audit entries. Stage 2 (judgment-verifier)
is strictly blind to Stage 1's output (`AuditInput`).
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from lexagent.db import Database, new_id, utc_now_iso
from lexagent.legal_verifier import IndependentLegalVerifier


def _record_handoff(
    db: Database,
    *,
    task_id: str,
    from_agent: str,
    to_agent: str,
    msg_type: str,
    payload: Dict[str, Any],
    provenance: str = "legal_agent_bridge",
) -> str:
    mid = new_id("msg")
    db.execute(
        "INSERT INTO agent_messages (id, task_id, from_agent, to_agent, msg_type, payload_json, provenance, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (mid, task_id, from_agent, to_agent, msg_type, json.dumps(payload, default=str)[:8000], provenance, utc_now_iso()),
    )
    return mid


async def run_coordinated_claim_verification(
    db: Database,
    verifier: IndependentLegalVerifier,
    *,
    claim_text: str,
    category: str = "statutory_statement",
    jurisdiction: str = "India",
    as_of_date: str = "2027-01-01",
    punjabi_text: str = "",
    repo: str = "",
    file_path: str = "",
    chapter_id: str = "",
    section_id: str = "",
    task_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Run Chief -> Statutory/Gemini -> Blind Judgment-Verifier -> Independent Auditor workflow."""
    tid = task_id or new_id("ltsk")
    handoff_ids: List[str] = []

    # 1. Chief delegates Stage 1 (initial legal verification) to statutory-research
    handoff_ids.append(
        _record_handoff(
            db,
            task_id=tid,
            from_agent="chief-supervisor",
            to_agent="statutory-research",
            msg_type="delegate",
            payload={"stage": 1, "action": "initial_legal_verification", "category": category, "jurisdiction": jurisdiction},
        )
    )
    # 2. Chief delegates Stage 2 BLIND audit to judgment-verifier (ZERO Stage-1 data passed!)
    handoff_ids.append(
        _record_handoff(
            db,
            task_id=tid,
            from_agent="chief-supervisor",
            to_agent="judgment-verifier",
            msg_type="review_request",
            payload={"stage": 2, "action": "blind_primary_source_audit", "blind_to_proposer": True},
        )
    )

    result = await verifier.verify_claim_async(
        claim_text,
        category=category,
        jurisdiction=jurisdiction,
        as_of_date=as_of_date,
        punjabi_text=punjabi_text,
        repo=repo,
        file_path=file_path,
        chapter_id=chapter_id,
        section_id=section_id,
    )

    # 3. Record Stage 1 report & Stage 2 blind audit report
    handoff_ids.append(
        _record_handoff(
            db,
            task_id=tid,
            from_agent="statutory-research",
            to_agent="independent-auditor",
            msg_type="report",
            payload={
                "stage": 1,
                "inference_type": result["stage1"].get("inference_type"),
                "verdict": result["stage1"].get("verdict"),
                "model": result["stage1"].get("model", ""),
                "response_id": result["stage1"].get("response_id", ""),
            },
        )
    )
    handoff_ids.append(
        _record_handoff(
            db,
            task_id=tid,
            from_agent="judgment-verifier",
            to_agent="independent-auditor",
            msg_type="review_result",
            payload={
                "stage": 2,
                "blind_to_proposer": True,
                "verdict": result["stage2"].get("verdict"),
                "evidence_count": result["stage2"].get("evidence_count", 0),
                "proviso_alerts": len(result["stage2"].get("proviso_alerts") or []),
                "contrary_authority": len(result["stage2"].get("contrary_authority") or []),
            },
        )
    )
    # 4. Stage 3 Independent Auditor reports final adjudicated decision to Chief
    handoff_ids.append(
        _record_handoff(
            db,
            task_id=tid,
            from_agent="independent-auditor",
            to_agent="chief-supervisor",
            msg_type="handoff",
            payload={
                "stage": 3,
                "claim_id": result["claim_id"],
                "adjudication_triggered": result["stage3"].get("triggered", False),
                "outcome": result["status"],
                "reason": result["stage3"].get("reason", ""),
            },
        )
    )
    db.append_event(
        "chief-supervisor",
        "coordinated_legal_verification",
        f"Claim {result['claim_id']} -> {result['status']} ({result['inference_type']})",
        {"task_id": tid, "handoffs": len(handoff_ids), "agents": ["chief-supervisor", "statutory-research", "judgment-verifier", "independent-auditor"]},
    )
    return {
        **result,
        "task_id": tid,
        "active_agents": ["chief-supervisor", "statutory-research", "judgment-verifier", "independent-auditor"],
        "handoff_message_ids": handoff_ids,
    }
