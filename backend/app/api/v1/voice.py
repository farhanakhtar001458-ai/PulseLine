from __future__ import annotations

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import JSONResponse

from app.core.errors import AppError
from app.schemas.api import SynthesizeRequest
from app.services import sarvam_service

router = APIRouter(prefix="/voice", tags=["voice"])

MAX_AUDIO_BYTES = 8 * 1024 * 1024


@router.get("/status")
def status():
    return sarvam_service.health()


@router.post("/transcribe")
async def transcribe(file: UploadFile = File(...), language: str | None = Query(default=None)):
    data = await file.read()
    if len(data) > MAX_AUDIO_BYTES:
        raise AppError("Audio file is too large (max 8 MB)")
    if not data:
        raise AppError("Empty audio payload")
    result = sarvam_service.transcribe(data, file.filename or "audio.webm", language=language)
    return {**result, "note": "Transcription produced by Sarvam Saaras. Text fallback is always available."}


@router.post("/synthesize")
def synthesize(payload: SynthesizeRequest):
    return sarvam_service.synthesize(payload.text, language=payload.language)


@router.get("/unavailable")
def unavailable():
    """Explains the fallback path so the client never silently degrades."""
    return JSONResponse(status_code=200, content={
        "sarvam": sarvam_service.health(),
        "fallback": ("The web client uses the browser's built-in speech recognition and speech synthesis "
                     "when the server-side Sarvam key is absent, and always shows a text input."),
    })
