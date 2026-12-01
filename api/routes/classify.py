"""
api/routes/classify.py — RMS Pre-Filing Assistant Endpoint

POST /api/rms/preflight
  → Accepts student subject + description
  → Calls Gemini (one call) to answer + classify
  → Returns answer, confidence, and suggested RMS category

GET /api/rms/taxonomy
  → Returns full data.json taxonomy for frontend dropdown population

This is Stage 2. It does NOT touch Stage 1 chat routes, RAG, or ChromaDB.
"""

import asyncio
import logging
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, Query
from pydantic import BaseModel, Field

from rag.classifier import classify_and_answer, get_full_taxonomy
from rag.notice_matcher import match_notices, AI_MIN_SCORE
from api.notices import get_live_notices
from api.limiter import limiter
from api.models import AutoResolveRequest, AutoResolveResponse, AutoResolveRecord
from api.analytics import (
    log_deflection_event,
    save_auto_resolved_record,
    get_auto_resolved_records,
    get_auto_resolved_by_id,
)
import config

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/rms", tags=["RMS Pre-Filing Assistant"])


# ─────────────────────────────────────────────────────────────────────────────
# Request / Response models
# ─────────────────────────────────────────────────────────────────────────────

class PreflightRequest(BaseModel):
    subject: str = Field(..., min_length=3, max_length=200, description="Student's RMS subject/heading")
    description: str = Field(..., min_length=10, max_length=2000, description="Student's problem description")

    model_config = {"json_schema_extra": {"example": {
        "subject": "My duty leave is not updated after attending LPU Fest",
        "description": "I attended the mandatory LPU Fest event on 28th August from 10am to 4pm. My class was going on at the same time but my DL is still not updated. My attendance is at 72%.",
    }}}


class CategorySuggestion(BaseModel):
    category_type: str
    master_category: str
    category: str
    sub_category: str
    dealing_official: str
    official_code: str
    reasoning: str


class PreflightResponse(BaseModel):
    answer: str
    confidence: str          # "high" | "medium" | "low"
    category: CategorySuggestion
    deflected: bool = False  # True when student clicks Satisfied (set by frontend)
    notice: Optional[dict] = None  # Live campus notice the AI judged directly relevant (if any)

    model_config = {"json_schema_extra": {"example": {
        "answer": "Duty leaves are typically updated within 3-5 working days after the event coordinator submits attendance logs.",
        "confidence": "medium",
        "category": {
            "category_type": "Academic and Administrative Issues",
            "master_category": "PEP (Centre for Professional Enhancement)",
            "category": "PEP Classes",
            "sub_category": "PEP Classes-Duty Leaves",
            "dealing_official": "Khushbu Sharma",
            "official_code": "30538",
            "reasoning": "Student is asking about duty leave after a PEP event.",
        },
        "deflected": False,
    }}}


class DeflectionRequest(BaseModel):
    subject: str = Field(default="", description="Subject of the student query")
    category: str = Field(default="", description="Mapped category")
    confidence: str = Field(default="high", description="Confidence level")
    deflected: bool = Field(..., description="True if student marked satisfied/resolved, False if RMS ticket filed")


class DeflectionResponse(BaseModel):
    status: str
    deflected: bool


# ─────────────────────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/preflight", response_model=PreflightResponse)
@limiter.limit("200/hour")
async def rms_preflight(request: Request, body: PreflightRequest):
    """
    Stage 2 pre-filing assistant.
    Student submits subject + description → AI answers + classifies RMS category.
    One Gemini call does both tasks simultaneously.
    """
    logger.info(
        "[PREFLIGHT] subject=%.60s description_len=%d",
        body.subject,
        len(body.description),
    )

    # Candidate notices: looser threshold than the typing banner, because the AI
    # makes the final relevance call. Safety reports get no candidates.
    candidates = match_notices(
        f"{body.subject} {body.description}",
        get_live_notices(),
        min_score=AI_MIN_SCORE,
        limit=2,
    )

    try:
        # Run the CPU-bound Gemini call in a thread (same pattern as Stage 1 chat)
        result = await asyncio.to_thread(
            classify_and_answer,
            body.subject,
            body.description,
            candidates,
        )
    except Exception as e:
        logger.error("[PREFLIGHT] Unexpected error: %s", e)
        raise HTTPException(status_code=500, detail=f"Classification failed: {e}")

    cat = result.get("category", {})
    used_notice = next((n for n in candidates if n.get("id") == result.get("notice_id")), None)
    logger.info(
        "[PREFLIGHT] notice candidates=%s | AI used=%s",
        [n.get("id") for n in candidates],
        used_notice.get("id") if used_notice else None,
    )

    return PreflightResponse(
        answer=result.get("answer", "Unable to process your query. Please fill in the form below."),
        confidence=result.get("confidence", "low"),
        category=CategorySuggestion(
            category_type=cat.get("category_type", "Academic and Administrative Issues"),
            master_category=cat.get("master_category", ""),
            category=cat.get("category", ""),
            sub_category=cat.get("sub_category", ""),
            dealing_official=cat.get("dealing_official", ""),
            official_code=cat.get("official_code", ""),
            reasoning=cat.get("reasoning", ""),
        ),
        deflected=False,
        notice=used_notice,
    )


@router.post("/deflection", response_model=DeflectionResponse)
async def record_deflection(body: DeflectionRequest):
    """
    Records student resolution outcome to telemetry:
    - deflected=true when student clicks 'Yes, My Issue is Resolved'
    - deflected=false when student proceeds to submit the official RMS ticket
    """
    from api.analytics import log_deflection_event
    log_deflection_event(
        subject=body.subject,
        category=body.category,
        confidence=body.confidence,
        deflected=body.deflected,
    )
    return DeflectionResponse(status="recorded", deflected=body.deflected)


@router.get("/taxonomy")
async def get_taxonomy():
    """
    Returns the full data.json taxonomy so the frontend can populate dropdowns
    and validate AI-suggested categories against the real list.
    """
    taxonomy = get_full_taxonomy()
    return {
        "status": "ok",
        "message_types": taxonomy.get("message_types", []),
        "category_types": taxonomy.get("category_types", []),
        "location_data": taxonomy.get("location_data", {}),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Auto-Resolved AI Audit Trail (Proof for DSR / Division of Student Relationship)
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/auto-resolve", response_model=AutoResolveResponse)
async def auto_resolve_issue(body: AutoResolveRequest):
    """
    Called when a student clicks 'Yes, My Issue is Resolved'.
    Persists the full query, exact AI answer, citations, student reg ID, and timestamp
    into an immutable audit record. Returns the generated Resolution ID (e.g. AR-2026-XXXXXXXX)
    which the student or DSR can quote as proof of policy guidance.
    """
    try:
        record_dict = save_auto_resolved_record(
            student_id=body.student_id or "22BCS1014",
            student_name=body.student_name or "Ravi Dahiya",
            subject=body.subject,
            description=body.description or "",
            ai_answer=body.ai_answer,
            confidence=body.confidence or "high",
            category_path=body.category_path or "",
            sources=body.sources or [],
        )
        return AutoResolveResponse(
            status="recorded",
            resolution_id=record_dict["resolution_id"],
            record=AutoResolveRecord(**record_dict),
        )
    except Exception as e:
        logger.error("[AUTO_RESOLVE] Failed to store resolution record: %s", e)
        raise HTTPException(status_code=500, detail="Failed to save resolution audit record.")


@router.get("/auto-resolved")
async def list_auto_resolved(student_id: Optional[str] = Query(None)):
    """
    Retrieve auto-resolved records for display in the dedicated 'Auto Resolved' tab.
    Separated from official RMS History to prevent mixing automated guidance with human tickets.
    """
    records = get_auto_resolved_records(student_id=student_id)
    return {
        "status": "ok",
        "total": len(records),
        "records": records,
    }


@router.get("/auto-resolved/{resolution_id}")
async def get_auto_resolved_single(resolution_id: str):
    """
    Lookup a specific auto-resolution record by ID for DSR verification counter validation.
    """
    record = get_auto_resolved_by_id(resolution_id)
    if not record:
        raise HTTPException(status_code=404, detail="Auto-resolution record not found.")
    return {
        "status": "ok",
        "record": record,
    }

