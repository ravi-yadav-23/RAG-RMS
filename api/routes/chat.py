"""
api/routes/chat.py — Chat endpoint

The RAG pipeline (retrieve → rerank → LLM) is CPU-bound and blocks the
event loop. We wrap it in asyncio.to_thread() so FastAPI can serve other
requests while it runs.
"""

import asyncio
import sys
from pathlib import Path
from fastapi import APIRouter, HTTPException, Request

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import config
from api.models import ChatRequest, ChatResponse, ClearSessionResponse
from api.session import session_store
from api.limiter import limiter
from rag.llm import ask

router = APIRouter(prefix="/api", tags=["Chat"])


@router.post("/chat", response_model=ChatResponse)
@limiter.limit(config.CHAT_RATE_LIMIT)
async def chat(request: Request, body: ChatRequest):
    """
    Main chat endpoint with 10 questions/24hr rate limiting.

    Student sends a message → RAG pipeline runs (in a thread pool) → answer returned.
    Conversation history is maintained per session_id (in-memory, scoped to server lifetime).

    The pipeline is run via `asyncio.to_thread` so it doesn't block the
    event loop while the cross-encoder / Gemini API calls are in progress.
    """
    if not body.message.strip():
        raise HTTPException(status_code=400, detail="Message cannot be empty.")

    history = session_store.get_history(body.session_id)

    # Run blocking RAG pipeline in a thread pool — non-blocking to the event loop
    result = await asyncio.to_thread(
        ask,
        body.message.strip(),
        history,
    )

    # Store this turn in session memory
    session_store.add_turn(
        session_id=body.session_id,
        user_message=body.message.strip(),
        assistant_message=result["answer"],
    )

    return ChatResponse(
        session_id=body.session_id,
        answer=result["answer"],
        confidence=result["confidence"],
        escalate=result["escalate"],
        escalate_soft=result.get("escalate_soft", False),
        sources=result.get("sources", []),
    )


@router.delete("/session/{session_id}", response_model=ClearSessionResponse)
async def clear_session(session_id: str):
    """Clear conversation memory for a session (start fresh)."""
    cleared = session_store.clear(session_id)
    return ClearSessionResponse(session_id=session_id, cleared=cleared)
