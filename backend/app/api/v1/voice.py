from __future__ import annotations

from fastapi import APIRouter, File, Query, UploadFile
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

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
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(64 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_AUDIO_BYTES:
            raise AppError("Audio file is too large (max 8 MB)")
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise AppError("Empty audio payload")
    declared = (file.content_type or "").split(";")[0].strip().lower()
    if declared and not declared.startswith("audio/") and declared not in sarvam_service.SUPPORTED_AUDIO_MIME:
        raise AppError(
            f"Unsupported audio type '{declared}'. Send WAV, MP3, M4A/MP4, AAC, FLAC, "
            "OGG/Opus, AIFF, AMR, WMA or WebM."
        )
    # The Sarvam client is synchronous; never block the event loop for a 30 s upload.
    result = await run_in_threadpool(
        sarvam_service.transcribe,
        data,
        file.filename or "audio.webm",
        language=language,
        content_type=file.content_type,
    )
    return {**result, "note": "Transcription produced by Sarvam Saaras. Text fallback is always available."}


@router.post("/synthesize")
def synthesize(payload: SynthesizeRequest):
    return sarvam_service.synthesize(payload.text, language=payload.language)


@router.get("/unavailable")
def unavailable():
    """Explains the fallback path so the client never silently degrades."""
    return JSONResponse(status_code=200, content={
        "sarvam": sarvam_service.health(),
        "fallback": ("When the server-side Sarvam key is absent, voice endpoints return 503 and no "
                     "substitute speech provider is used. Text chat remains available."),
    })
