"""Authenticated Legal Verification Centre API routes mounted onto FastAPI."""

from __future__ import annotations

import asyncio
from typing import Any, Callable, Dict, Optional

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from lexagent.config import Settings
from lexagent.legal_rag import TRANSITION_MAP, HybridLegalRAG, ensure_legal_engine_schema, lookup_transition
from lexagent.legal_sources import probe_registry_source, source_registry_view
from lexagent.legal_verifier import (
    CorrectionStore,
    IndependentLegalVerifier,
    LegalMissionRunner,
    dashboard_snapshot,
)


class LegalSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    collection: str = Field(default="authoritative_source")
    evidence_only: bool = Field(default=True)
    jurisdiction: Optional[str] = Field(default=None, max_length=40)
    as_of_date: Optional[str] = Field(default=None, max_length=20)
    limit: int = Field(default=8, ge=1, le=50)


class LegalClaimVerifyRequest(BaseModel):
    claim_text: str = Field(min_length=10, max_length=2000)
    category: str = Field(default="statutory_statement", max_length=40)
    jurisdiction: str = Field(default="India", max_length=40)
    as_of_date: str = Field(default="2027-01-01", max_length=20)
    punjabi_text: str = Field(default="", max_length=2000)
    repo: str = Field(default="", max_length=120)
    file_path: str = Field(default="", max_length=200)
    chapter_id: str = Field(default="", max_length=60)
    section_id: str = Field(default="", max_length=60)


class LegalMissionCreateRequest(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    claims: list[Dict[str, Any]] = Field(min_length=1, max_length=200)
    scope: Dict[str, Any] = Field(default_factory=dict)


def install_legal_engine_routes(
    app: FastAPI,
    rt: Dict[str, Any],
    settings: Settings,
    require_owner: Callable[..., Any],
    require_owner_read: Callable[..., Any],
) -> None:
    """Mount read-only and owner-gated Legal Intelligence routes (no auto-publish)."""
    ensure_legal_engine_schema(rt["db"])
    rag = HybridLegalRAG(rt["db"])
    verifier = IndependentLegalVerifier(rag, rt["db"])
    corrections = CorrectionStore(rt["db"])
    missions = LegalMissionRunner(rt["db"], verifier)

    @app.get("/api/legal-engine/sources")
    def api_le_sources(_role: str = Depends(require_owner_read)) -> Dict[str, Any]:
        return {"sources": source_registry_view(), "count": len(source_registry_view())}

    @app.post("/api/legal-engine/sources/{code}/probe")
    async def api_le_probe(code: str, _owner: str = Depends(require_owner)) -> Dict[str, Any]:
        try:
            return await asyncio.to_thread(probe_registry_source, code, settings)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.get("/api/legal-engine/dashboard")
    def api_le_dashboard(_role: str = Depends(require_owner_read)) -> Dict[str, Any]:
        return dashboard_snapshot(rt["db"])

    @app.post("/api/legal-engine/search")
    def api_le_search(body: LegalSearchRequest, _role: str = Depends(require_owner_read)) -> Dict[str, Any]:
        try:
            hits = rag.search(
                body.query,
                collection=body.collection,
                evidence_only=body.evidence_only,
                jurisdiction=body.jurisdiction,
                as_of_date=body.as_of_date,
                limit=body.limit,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"hits": hits, "evidence_only": body.evidence_only, "count": len(hits)}

    @app.get("/api/legal-engine/transitions")
    def api_le_transitions(act: str = "", section: str = "", _role: str = Depends(require_owner_read)) -> Dict[str, Any]:
        if act and section:
            return {"matches": lookup_transition(act, section)}
        return {"transitions": list(TRANSITION_MAP), "bare_act_verified": False}

    @app.post("/api/legal-engine/claims/verify")
    def api_le_verify_claim(body: LegalClaimVerifyRequest, _owner: str = Depends(require_owner)) -> Dict[str, Any]:
        return verifier.verify_claim(
            body.claim_text,
            category=body.category,
            jurisdiction=body.jurisdiction,
            as_of_date=body.as_of_date,
            punjabi_text=body.punjabi_text,
            repo=body.repo,
            file_path=body.file_path,
            chapter_id=body.chapter_id,
            section_id=body.section_id,
        )

    @app.get("/api/legal-engine/corrections")
    def api_le_corrections(limit: int = 100, _role: str = Depends(require_owner_read)) -> Dict[str, Any]:
        return {"corrections": corrections.list_corrections(limit=min(200, max(1, limit)))}

    @app.get("/api/legal-engine/corrections/{correction_id}/diff")
    def api_le_correction_diff(correction_id: str, _role: str = Depends(require_owner_read)) -> Dict[str, Any]:
        try:
            return {"correction_id": correction_id, "diff": corrections.render_unified_diff(correction_id)}
        except KeyError:
            raise HTTPException(status_code=404, detail="Correction not found.")

    @app.post("/api/legal-engine/missions")
    def api_le_create_mission(body: LegalMissionCreateRequest, _owner: str = Depends(require_owner)) -> Dict[str, Any]:
        return missions.create_mission(body.title, body.claims, scope=body.scope)

    @app.post("/api/legal-engine/missions/{mission_id}/{action}")
    def api_le_mission_action(mission_id: str, action: str, _owner: str = Depends(require_owner)) -> Dict[str, Any]:
        if action == "run":
            try:
                return missions.run_steps(mission_id)
            except KeyError:
                raise HTTPException(status_code=404, detail="Mission not found.")
        try:
            return missions.set_status(mission_id, action)
        except KeyError:
            raise HTTPException(status_code=404, detail="Mission not found.")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
