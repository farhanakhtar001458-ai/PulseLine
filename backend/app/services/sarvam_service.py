from __future__ import annotations

import base64

import httpx

from app.config import get_settings
from app.core.errors import UpstreamUnavailable

settings = get_settings()

STT_URL = "https://api.sarvam.ai/speech-to-text"
TTS_URL = "https://api.sarvam.ai/text-to-speech"

LANGUAGE_CODES = {
    "hi": "hi-IN", "en": "en-IN", "bn": "bn-IN", "mr": "mr-IN", "ta": "ta-IN",
    "te": "te-IN", "gu": "gu-IN", "kn": "kn-IN", "ml": "ml-IN", "pa": "pa-IN",
    "od": "od-IN", "hinglish": "hi-IN",
}


def is_configured() -> bool:
    return bool(settings.sarvam_api_key)


def _headers() -> dict:
    return {"api-subscription-key": settings.sarvam_api_key or ""}


def transcribe(audio: bytes, filename: str, *, language: str | None = None) -> dict:
    if not settings.sarvam_api_key:
        raise UpstreamUnavailable(
            "Sarvam AI is not configured on this server. Use the text fallback or ask the "
            "administrator to set SARVAM_API_KEY."
        )
    files = {"file": (filename or "audio.webm", audio, "application/octet-stream")}
    data = {"model": settings.sarvam_stt_model}
    if language:
        data["language_code"] = LANGUAGE_CODES.get(language, language)
    try:
        resp = httpx.post(STT_URL, headers=_headers(), files=files, data=data, timeout=60)
        resp.raise_for_status()
        payload = resp.json()
        return {
            "transcript": payload.get("transcript", ""),
            "language_code": payload.get("language_code") or data.get("language_code"),
            "model": settings.sarvam_stt_model,
            "request_id": payload.get("request_id"),
        }
    except httpx.HTTPError as exc:  # pragma: no cover
        raise UpstreamUnavailable(f"Sarvam speech-to-text failed: {type(exc).__name__}") from exc


def synthesize(text: str, *, language: str = "hi", speaker: str = "meera") -> dict:
    if not settings.sarvam_api_key:
        raise UpstreamUnavailable(
            "Sarvam AI is not configured on this server, so server-side speech synthesis is "
            "unavailable. The web client falls back to the browser's speech synthesiser."
        )
    payload = {
        "text": text[:2000],
        "target_language_code": LANGUAGE_CODES.get(language, language),
        "speaker": speaker,
        "model": settings.sarvam_tts_model,
        "speech_sample_rate": 22050,
        "enable_preprocessing": True,
    }
    try:
        resp = httpx.post(TTS_URL, headers=_headers(), json=payload, timeout=60)
        resp.raise_for_status()
        data = resp.json()
        audios = data.get("audios") or []
        if not audios:
            raise UpstreamUnavailable("Sarvam returned no audio.")
        audio_bytes = base64.b64decode(audios[0])
        return {
            "audio_base64": base64.b64encode(audio_bytes).decode("ascii"),
            "mime_type": "audio/wav",
            "model": settings.sarvam_tts_model,
            "language_code": payload["target_language_code"],
        }
    except httpx.HTTPError as exc:  # pragma: no cover
        raise UpstreamUnavailable(f"Sarvam text-to-speech failed: {type(exc).__name__}") from exc


def health() -> dict:
    if not settings.sarvam_api_key:
        return {"configured": False, "status": "not_configured",
                "detail": "Set SARVAM_API_KEY to enable Saaras STT and Bulbul TTS."}
    return {"configured": True, "status": "configured", "stt_model": settings.sarvam_stt_model,
            "tts_model": settings.sarvam_tts_model}
