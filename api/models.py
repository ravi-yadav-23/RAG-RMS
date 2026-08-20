"""
api/models.py — Pydantic request/response models for all API endpoints.
"""

from pydantic import BaseModel, Field, field_validator
from typing import Optional, Literal
import re


# ── Chat ──────────────────────────────────────────────────────────────────────

class ChatRequest(BaseModel):
    session_id: str = Field(
        ...,
        min_length=1,
        max_length=128,
        description="Unique session identifier (generate on frontend)",
    )
    message: str = Field(..., min_length=1, max_length=2000, description="Student's question")

    @field_validator("session_id")
    @classmethod
    def session_id_must_be_safe(cls, v: str) -> str:
        """Only allow alphanumeric, underscore, and hyphen characters."""
        if not re.fullmatch(r"[A-Za-z0-9_\-]+", v):
            raise ValueError(
                "session_id may only contain letters, digits, underscores, and hyphens."
            )
        return v

    model_config = {"json_schema_extra": {"example": {
        "session_id": "student_abc123",
        "message": "What is the minimum attendance required to appear in exams?",
    }}}


class ChatResponse(BaseModel):
    session_id:    str
    answer:        str
    confidence:    Literal["high", "medium", "low"]
    escalate:      bool  = Field(description="True if AI suggests RMS escalation (low OR medium confidence)")
    escalate_soft: bool  = Field(default=False, description="True only for medium confidence — answer was given but student should verify")
    sources:       list[str] = Field(default_factory=list, description="Document citations extracted from the answer")

    model_config = {"json_schema_extra": {"example": {
        "session_id":    "student_abc123",
        "answer":        "Students must maintain at least 75% attendance...\n\n**Sources:**\n• Attendance Policy 2026, Section 4.2",
        "confidence":    "high",
        "escalate":      False,
        "escalate_soft": False,
        "sources":       ["Attendance Policy 2026, Section 4.2"],
    }}}


# ── Ingestion ─────────────────────────────────────────────────────────────────

class IngestRequest(BaseModel):
    folder: Optional[str] = Field(None, description="Folder path to ingest (relative or absolute)")
    file:   Optional[str] = Field(None, description="Single file path to ingest")
    reset:  bool          = Field(False, description="If true, clears the entire vector DB first")


class IngestResponse(BaseModel):
    status:       str
    files_ingested: int
    files_skipped:  int
    files_errored:  int
    total_chunks:   int
    details:        list[dict]


# ── Session ───────────────────────────────────────────────────────────────────

class ClearSessionResponse(BaseModel):
    session_id: str
    cleared: bool


# ── Stats / Health ────────────────────────────────────────────────────────────

class HealthResponse(BaseModel):
    status:          str
    db_chunk_count:  int
    db_categories:   list[str]
    db_doc_count:    int


class StatsResponse(BaseModel):
    total_chunks: int
    categories:   list[str]
    documents:    list[str]
