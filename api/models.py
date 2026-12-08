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


# ── Auto-Resolved AI Audit Record ─────────────────────────────────────────────

class AutoResolveRecord(BaseModel):
    resolution_id: str = Field(description="Unique resolution audit identifier e.g. AR-2026-789123")
    timestamp:     str = Field(description="ISO timestamp when resolution occurred")
    student_id:    str = Field(default="22BCS1014", description="Student registration ID")
    student_name:  str = Field(default="Ravi Dahiya", description="Student full name")
    category_path: str = Field(default="", description="Master Category > Category > Sub Category")
    subject:       str = Field(description="Student's query subject")
    description:   str = Field(default="", description="Student's detailed problem description")
    ai_answer:     str = Field(description="Exact AI policy response text provided")
    confidence:    str = Field(default="high", description="high | medium | low")
    sources:       list[str] = Field(default_factory=list, description="Official policy documents cited")


class AutoResolveRequest(BaseModel):
    student_id:    Optional[str] = Field(default="22BCS1014", description="Student registration ID")
    student_name:  Optional[str] = Field(default="Ravi Dahiya", description="Student full name")
    category_path: Optional[str] = Field(default="", description="Category path")
    subject:       str = Field(..., min_length=1, max_length=300, description="Query subject")
    description:   Optional[str] = Field(default="", max_length=4000, description="Query description")
    ai_answer:     str = Field(..., min_length=1, description="Exact AI response text")
    confidence:    Optional[str] = Field(default="high", description="Confidence level")
    sources:       Optional[list[str]] = Field(default_factory=list, description="Citations list")


class AutoResolveResponse(BaseModel):
    status:        str
    resolution_id: str
    record:        AutoResolveRecord


# ── Admin Portal Models ───────────────────────────────────────────────────────

class AdminPingResponse(BaseModel):
    status:     str
    message:    str
    token:      Optional[str] = None
    expires_in: Optional[int] = None


class DocumentListItem(BaseModel):
    filename:      str
    category:      str
    size_bytes:    int
    last_modified: str
    in_vector_db:  bool
    chunk_count:   int


class DocumentMoveRequest(BaseModel):
    source_path:   str = Field(..., min_length=1, description="Relative path of file to move")
    target_folder: str = Field(default="", description="Relative path of target folder")


class DocumentRenameRequest(BaseModel):
    source_path:  str = Field(..., min_length=1, description="Relative path or name of file to rename")
    new_filename: str = Field(..., min_length=1, max_length=150, description="New filename including extension")



class FAQEntry(BaseModel):
    faq_id:     str   = Field(description="Auto-generated unique ID e.g. faq-academic-001")
    category:   str
    question:   str
    answer:     str
    created_at: str


class FAQCreateRequest(BaseModel):
    category: str  = Field(..., description="Category folder name e.g. 'academic', 'hostel', 'fees'")
    question: str  = Field(..., min_length=3,  max_length=500)
    answer:   str  = Field(..., min_length=5,  max_length=4000)


class FAQUpdateRequest(BaseModel):
    category: Optional[str] = Field(None, description="Category name if moving")
    question: str           = Field(..., min_length=3, max_length=500)
    answer:   str           = Field(..., min_length=5, max_length=4000)


class FAQBatchImportItem(BaseModel):
    category: str = Field(..., min_length=1, max_length=100)
    question: str = Field(..., min_length=3, max_length=500)
    answer:   str = Field(..., min_length=5, max_length=4000)


class FAQBatchImportRequest(BaseModel):
    entries: list[FAQBatchImportItem] = Field(..., min_length=1, max_length=200)


class CategoryCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=50, description="Category name")


class CategoryRenameRequest(BaseModel):
    new_name: str = Field(..., min_length=2, max_length=50, description="New category name")


# ── Campus Notice Board Models ───────────────────────────────────────────────

class NoticeItem(BaseModel):
    id:              str           = Field(description="Unique notice identifier")
    title:           str           = Field(..., min_length=3, max_length=200)
    category:        str           = Field(default="General")
    priority:        str           = Field(default="important", description="urgent | important | info")
    content:         str           = Field(..., min_length=5, max_length=5000)
    target_audience: str           = Field(default="All Students")
    intercept_rms:   bool          = Field(default=True, description="True if this is an active issue to avoid RMS filing")
    rms_category:    Optional[str] = Field(default="")
    date_posted:     str           = Field(description="Date string or ISO timestamp")
    active:          bool          = Field(default=True)
    expires_at:      Optional[str] = Field(default="")


def _validate_expiry(v: Optional[str]) -> Optional[str]:
    """Reject expiry strings the notice store can't parse (they would never expire)."""
    if v is None or not str(v).strip():
        return v
    from api.notices import parse_expiry  # local import avoids a circular import
    if parse_expiry(v) is None:
        raise ValueError("expires_at must be YYYY-MM-DD or an ISO-8601 datetime.")
    return v


class NoticeCreateRequest(BaseModel):
    title:             str           = Field(..., min_length=3, max_length=200)
    category:          Optional[str] = Field(default="General")
    priority:          Optional[str] = Field(default="important", description="urgent | important | info")
    summary:           Optional[str] = Field(default="", max_length=300)
    content:           str           = Field(..., min_length=5, max_length=5000)
    target_audience:   Optional[str] = Field(default="All Students")
    affected_audience: Optional[str] = Field(default=None)
    intercept_rms:     Optional[bool]= Field(default=True)
    rms_category:      Optional[str] = Field(default="")
    keywords:          Optional[list[str]] = Field(default=None, max_length=20,
                                                   description="Phrases students would type, e.g. ['duty leave', 'DL']")
    active:            Optional[bool]= Field(default=None)
    is_active:         Optional[bool]= Field(default=None)
    expires_at:        Optional[str] = Field(default="")

    @field_validator("expires_at")
    @classmethod
    def _check_expiry(cls, v):
        return _validate_expiry(v)


class NoticeUpdateRequest(BaseModel):
    title:             Optional[str] = Field(None, min_length=3, max_length=200)
    category:          Optional[str] = Field(None)
    priority:          Optional[str] = Field(None)
    summary:           Optional[str] = Field(None, max_length=300)
    content:           Optional[str] = Field(None, min_length=5, max_length=5000)
    target_audience:   Optional[str] = Field(None)
    affected_audience: Optional[str] = Field(None)
    intercept_rms:     Optional[bool]= Field(None)
    rms_category:      Optional[str] = Field(None)
    keywords:          Optional[list[str]] = Field(None, max_length=20)
    active:            Optional[bool]= Field(None)
    is_active:         Optional[bool]= Field(None)
    expires_at:        Optional[str] = Field(None)

    @field_validator("expires_at")
    @classmethod
    def _check_expiry(cls, v):
        return _validate_expiry(v)


class NoticeMatchRequest(BaseModel):
    subject:     str = Field(default="", max_length=300)
    description: str = Field(default="", max_length=4000)


class NoticeEventRequest(BaseModel):
    """Anonymous notice engagement event from the student page."""
    event:  Literal["shown", "resolved", "dismissed", "filed_anyway"]
    source: Literal["banner", "answer", "department"] = "banner"


class AiTestQueryRequest(BaseModel):
    """Admin AI test console: run a sample student request through the RMS check."""
    subject:     str = Field(..., min_length=3, max_length=200)
    description: str = Field(default="", max_length=2000)


class NoticeTestMatchRequest(BaseModel):
    """Admin: how would a sample student message match this (possibly unsaved) notice?"""
    query:    str = Field(..., min_length=3, max_length=2000)
    title:    str = Field(default="", max_length=300)
    summary:  str = Field(default="", max_length=600)
    content:  str = Field(default="", max_length=6000)
    keywords: Optional[list[str]] = Field(default=None, max_length=20)
    notice_id: Optional[str] = Field(default=None, max_length=80)


