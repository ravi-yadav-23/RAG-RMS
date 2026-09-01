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

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from rag.classifier import classify_and_answer, get_full_taxonomy
from api.limiter import limiter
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


# ─────────────────────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/preflight", response_model=PreflightResponse)
@limiter.limit("30/hour")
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

    try:
        # Run the CPU-bound Gemini call in a thread (same pattern as Stage 1 chat)
        result = await asyncio.to_thread(
            classify_and_answer,
            body.subject,
            body.description,
        )
    except Exception as e:
        logger.error("[PREFLIGHT] Unexpected error: %s", e)
        raise HTTPException(status_code=500, detail=f"Classification failed: {e}")

    cat = result.get("category", {})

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
    )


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
