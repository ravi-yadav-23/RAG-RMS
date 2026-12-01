import asyncio
import json
import logging
import sys
import time
import uuid
from pathlib import Path
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import config
from api.models import ChatRequest, ChatResponse, ClearSessionResponse
from api.session import session_store
from api.limiter import limiter
from api.analytics import log_query_event
from rag.llm import ask
from api.notices import get_live_notices

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["Chat"])


@router.post("/chat", response_model=ChatResponse)
@limiter.limit(config.CHAT_RATE_LIMIT)
async def chat(request: Request, body: ChatRequest):
    """
    Main chat endpoint with rate limiting.

    Student sends a message → RAG pipeline runs (in a thread pool) → answer returned.
    Conversation history is maintained per session_id (in-memory, scoped to server lifetime).

    The pipeline is run via `asyncio.to_thread` so it doesn't block the
    event loop while the cross-encoder / Gemini API calls are in progress.
    """
    t0 = time.perf_counter()
    req_id = str(uuid.uuid4())[:8]
    message_clean = body.message.strip()
    if not message_clean:
        raise HTTPException(status_code=400, detail="Message cannot be empty.")

    logger.info("[%s] Incoming chat query for session '%s': %s", req_id, body.session_id, message_clean)

    history = session_store.get_history(body.session_id)

    # Run blocking RAG pipeline in a thread pool — non-blocking to the event loop
    result = await asyncio.to_thread(
        ask,
        message_clean,
        history,
        None,
        get_live_notices(),
    )

    # Store this turn in session memory
    session_store.add_turn(
        session_id=body.session_id,
        user_message=message_clean,
        assistant_message=result["answer"],
    )

    duration_ms = (time.perf_counter() - t0) * 1000
    log_query_event(
        session_id=body.session_id,
        query=message_clean,
        confidence=result["confidence"],
        escalate=result["escalate"],
        sources=result.get("sources", []),
        response_time_ms=duration_ms,
        retrieved_snippets=result.get("retrieved_snippets", []),
    )

    logger.info("[%s] Completed query in %.1fms. Confidence: %s | Sources: %d", req_id, duration_ms, result["confidence"], len(result.get("sources", [])))

    return ChatResponse(
        session_id=body.session_id,
        answer=result["answer"],
        confidence=result["confidence"],
        escalate=result["escalate"],
        escalate_soft=result.get("escalate_soft", False),
        sources=result.get("sources", []),
    )


@router.post("/chat/stream")
@limiter.limit(config.CHAT_RATE_LIMIT)
async def chat_stream(request: Request, body: ChatRequest):
    """
    Server-Sent Events (SSE) streaming chat endpoint.
    Emits chunk events as tokens are generated, followed by a metadata event.
    """
    t0 = time.perf_counter()
    req_id = str(uuid.uuid4())[:8]
    message_clean = body.message.strip()
    if not message_clean:
        raise HTTPException(status_code=400, detail="Message cannot be empty.")

    logger.info("[%s-STREAM] Stream request for session '%s': %s", req_id, body.session_id, message_clean)
    history = session_store.get_history(body.session_id)

    async def event_generator():
        # Execute RAG in thread
        result = await asyncio.to_thread(ask, message_clean, history, None, get_live_notices())

        # Store in session
        session_store.add_turn(
            session_id=body.session_id,
            user_message=message_clean,
            assistant_message=result["answer"],
        )

        duration_ms = (time.perf_counter() - t0) * 1000
        log_query_event(
            session_id=body.session_id,
            query=message_clean,
            confidence=result["confidence"],
            escalate=result["escalate"],
            sources=result.get("sources", []),
            response_time_ms=duration_ms,
            retrieved_snippets=result.get("retrieved_snippets", []),
        )

        # Stream the answer in word chunks for immediate client-side rendering
        words = result["answer"].split(" ")
        for i, word in enumerate(words):
            token = word + (" " if i < len(words) - 1 else "")
            payload = json.dumps({"token": token})
            yield f"data: {payload}\n\n"
            await asyncio.sleep(0.015)  # smooth natural typing stream

        # Final metadata event
        final_meta = json.dumps({
            "done": True,
            "session_id": body.session_id,
            "confidence": result["confidence"],
            "escalate": result["escalate"],
            "escalate_soft": result.get("escalate_soft", False),
            "sources": result.get("sources", []),
        })
        yield f"data: {final_meta}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")



@router.delete("/session/{session_id}", response_model=ClearSessionResponse)
async def clear_session(session_id: str):
    """Clear conversation memory for a session (start fresh)."""
    cleared = session_store.clear(session_id)
    return ClearSessionResponse(session_id=session_id, cleared=cleared)

