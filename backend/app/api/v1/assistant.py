from __future__ import annotations

import json
import re
import time

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, get_optional_user
from app.core.errors import NotFound
from app.models import Feedback, User
from app.schemas.api import AssistantFeedbackIn, ChatRequest, ChatResponse
from app.services import assistant_service, gemini_service, recommendation_service

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.post("/chat", response_model=ChatResponse)
def chat(payload: ChatRequest, db: Session = Depends(get_db),
         user: User | None = Depends(get_optional_user)):
    result = assistant_service.chat(
        db, user=user, message=payload.message, language=payload.language,
        conversation_id=payload.conversation_id, regenerate=payload.regenerate,
        voice_mode=payload.voice_mode,
    )
    return ChatResponse(**result)


@router.get("/conversations")
def conversations(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Chat history for the signed-in user, most recently active first."""
    return assistant_service.list_conversations(db, user)


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: str, db: Session = Depends(get_db),
                        user: User = Depends(get_current_user)):
    if not assistant_service.delete_conversation(db, user, conversation_id):
        raise NotFound("Conversation not found")
    return None


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _chunks(text: str, size: int = 32):
    """Split on word boundaries but keep the original whitespace/newlines intact."""
    buffer = ""
    for token in re.findall(r"\S+\s*", text):
        if buffer and len(buffer) + len(token) > size:
            yield buffer
            buffer = token
        else:
            buffer += token
    if buffer:
        yield buffer


@router.post("/chat/stream")
def chat_stream(payload: ChatRequest, db: Session = Depends(get_db),
                user: User | None = Depends(get_optional_user)):
    """Server-sent events for the same answer as /chat.

    The answer is produced by the existing pipeline (guardrails, pricing engine, retrieval,
    Gemini when configured) and then delivered as delta events. Additive: /chat is unchanged.
    """
    result = assistant_service.chat(
        db, user=user, message=payload.message, language=payload.language,
        conversation_id=payload.conversation_id, regenerate=payload.regenerate,
        voice_mode=payload.voice_mode,
    )

    def generate():
        yield _sse("meta", {
            "conversation_id": result["conversation_id"],
            "message_id": result["message_id"],
            "engine": result["engine"],
            "language": result["language"],
            "stream": "server_chunked",
        })
        for chunk in _chunks(result["answer"]):
            yield _sse("delta", {"text": chunk})
            time.sleep(0.01)
        yield _sse("done", {
            "conversation_id": result["conversation_id"],
            "answer": result["answer"],
            "sources": result["sources"],
            "cards": result.get("cards", []),
            "safety_flags": result["safety_flags"],
            "engine": result["engine"],
            "language": result["language"],
            "disclaimer": result["disclaimer"],
            "message_id": result["message_id"],
        })

    return StreamingResponse(generate(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache, no-transform",
        "X-Accel-Buffering": "no",
        "Connection": "keep-alive",
    })


@router.get("/conversations/{conversation_id}")
def conversation(conversation_id: str, db: Session = Depends(get_db),
                 user: User | None = Depends(get_optional_user)):
    if not user:
        from app.core.errors import Unauthorized
        raise Unauthorized("Sign in to view saved conversations")
    data = assistant_service.conversation_history(db, conversation_id, user)
    if not data:
        raise NotFound("Conversation not found")
    return data


@router.post("/feedback", status_code=201)
def feedback(payload: AssistantFeedbackIn, db: Session = Depends(get_db),
             user: User | None = Depends(get_optional_user)):
    record = Feedback(user_id=user.id if user else None, kind="ai_answer",
                      reference_id=payload.message_id, message=payload.message, rating=payload.rating)
    db.add(record)
    db.commit()
    return {"status": "recorded", "feedback_id": record.id,
            "note": "Flagged answers are reviewed by an administrator in the AI monitoring screen."}


@router.post("/specialty")
def specialty(message: str, db: Session = Depends(get_db)):
    return recommendation_service.recommend_specialty(message)


@router.get("/status")
def status():
    return {
        "llm": gemini_service.health(),
        "retrieval": ("unified hybrid retrieval over hospital, medical-rate, provider, "
                      "provider-price and knowledge records; pgvector-compatible with lexical "
                      "fallback when no embedding key is configured"),
        "guardrails": [
            "emergency escalation to 108/112 before any model call",
            "refusal of diagnosis and prescription requests",
            "verified local facts only from pricing records/curated context",
            "general health education is allowed but explicitly labelled",
            "conversation history is used for follow-up questions",
            "prices never generated by the model — they come from the pricing engine",
        ],
    }
