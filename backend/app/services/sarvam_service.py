from __future__ import annotations

import base64
import binascii
from typing import Any

import httpx

from app.config import get_settings
from app.core.errors import UpstreamError, UpstreamUnavailable

settings = get_settings()

STT_URL = "https://api.sarvam.ai/speech-to-text"
TTS_URL = "https://api.sarvam.ai/text-to-speech"

# Sarvam returns 403 (not 401) for a missing or invalid subscription key.
AUTH_ERROR_HINT = (
    "Sarvam rejected the API key (HTTP 403). Check SARVAM_API_KEY in the Render "
    "environment; keys are managed at indus.sarvam.ai."
)

# saaras:v4 uses "or-IN" for Odia, while Bulbul uses "od-IN".
STT_LANGUAGE_CODES = {
    "hi": "hi-IN", "en": "en-IN", "bn": "bn-IN", "mr": "mr-IN", "ta": "ta-IN",
    "te": "te-IN", "gu": "gu-IN", "kn": "kn-IN", "ml": "ml-IN", "pa": "pa-IN",
    "od": "or-IN", "or": "or-IN", "hinglish": "hi-IN",
}
TTS_LANGUAGE_CODES = {
    "hi": "hi-IN", "en": "en-IN", "bn": "bn-IN", "mr": "mr-IN", "ta": "ta-IN",
    "te": "te-IN", "gu": "gu-IN", "kn": "kn-IN", "ml": "ml-IN", "pa": "pa-IN",
    "od": "od-IN", "or": "od-IN", "hinglish": "hi-IN",
}
# Kept for backwards compatibility with imports elsewhere.
LANGUAGE_CODES = TTS_LANGUAGE_CODES

# bulbul:v4-flash accepts persona IDs only; "meera" is a bulbul:v3 name and returns 400.
DEFAULT_V4_SPEAKER = "simran_en_customer"
V4_SPEAKERS = {
    "hi": "simran_hi_conversation",
    "en": "simran_en_customer",
    "hinglish": "simran_enhi_customer",
}
DEFAULT_V3_SPEAKER = "meera"

SUPPORTED_AUDIO_MIME = {
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/wave": ".wav",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/mp4": ".m4a",
    "audio/m4a": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/aac": ".aac",
    "audio/flac": ".flac",
    "audio/ogg": ".ogg",
    "audio/opus": ".opus",
    "audio/webm": ".webm",
    "video/webm": ".webm",
    "audio/aiff": ".aiff",
    "audio/amr": ".amr",
    "audio/x-ms-wma": ".wma",
    "application/octet-stream": "",
}
EXTENSION_MIME = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".ogg": "audio/ogg",
    ".opus": "audio/opus",
    ".webm": "audio/webm",
    ".aiff": "audio/aiff",
    ".amr": "audio/amr",
    ".wma": "audio/x-ms-wma",
}

_client: httpx.Client | None = None


def _http() -> httpx.Client:
    """Reuse one connection pool instead of creating a client per request."""
    global _client
    if _client is None:
        _client = httpx.Client(
            timeout=httpx.Timeout(60.0, connect=10.0, write=60.0, pool=10.0),
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
        )
    return _client


def close() -> None:
    global _client
    if _client is not None:
        _client.close()
        _client = None


def is_configured() -> bool:
    return bool(settings.sarvam_api_key)


def missing_environment() -> list[str]:
    """Names (never values) of unset variables required for server-side voice."""
    return [] if settings.sarvam_api_key else ["SARVAM_API_KEY"]


def _headers() -> dict[str, str]:
    return {"api-subscription-key": settings.sarvam_api_key or ""}


def speaker_for_model(language: str | None = None, model: str | None = None) -> str:
    """Pick a speaker that belongs to the configured TTS model and language.

    Sarvam rejects a v3 speaker such as "meera" on bulbul:v4-flash with HTTP 400.
    SARVAM_TTS_SPEAKER can override this, but it must be valid for the model.
    """
    if settings.sarvam_tts_speaker:
        return settings.sarvam_tts_speaker
    selected = (model or settings.sarvam_tts_model or "").lower()
    if "v4" in selected:
        return V4_SPEAKERS.get((language or "en").lower(), DEFAULT_V4_SPEAKER)
    return DEFAULT_V3_SPEAKER


def _error_payload(response: httpx.Response) -> tuple[str | None, str]:
    """Extract Sarvam's error code/message without ever including the API key."""
    code: str | None = None
    message = ""
    try:
        payload: Any = response.json()
    except ValueError:
        payload = None
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            code = error.get("code") or code
            message = error.get("message") or message
        code = payload.get("code") or code
        message = payload.get("message") or message
        if not message and isinstance(payload.get("detail"), str):
            message = payload["detail"]
    if not message:
        message = (response.text or "").strip()
    return (str(code) if code else None), message[:300]


def _raise_provider_error(operation: str, response: httpx.Response) -> None:
    code, message = _error_payload(response)
    if response.status_code == 403:
        hint = AUTH_ERROR_HINT
    elif response.status_code == 402:
        hint = "The Sarvam account has insufficient credits."
    elif response.status_code == 429:
        hint = "Sarvam rate limit reached; retry after a short pause."
    elif response.status_code == 400:
        hint = "Sarvam rejected the request parameters or audio format."
    elif response.status_code >= 500:
        hint = "Sarvam had a server-side failure; retry later."
    else:
        hint = ""
    detail = f"Sarvam {operation} failed with HTTP {response.status_code}"
    if code:
        detail += f" ({code})"
    if message:
        detail += f": {message}"
    detail += f". {hint}".rstrip()
    raise UpstreamError(
        detail,
        details={
            "provider": "sarvam",
            "operation": operation,
            "upstream_status": response.status_code,
            "upstream_code": code,
        },
    )


def resolve_mime(filename: str, content_type: str | None) -> tuple[str, str]:
    """Return (filename, mime) for the multipart upload.

    Sarvam validates the file part's content type, so "application/octet-stream"
    is only a last resort. Mobile clients send "audio/m4a"; map it to audio/mp4.
    """
    name = (filename or "audio.webm").strip() or "audio.webm"
    declared = (content_type or "").split(";")[0].strip().lower()
    if declared in {"audio/m4a", "audio/x-m4a", "audio/mp4"}:
        return name, "audio/mp4"
    if declared in SUPPORTED_AUDIO_MIME and declared != "application/octet-stream":
        return name, declared
    suffix = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return name, EXTENSION_MIME.get(suffix, "application/octet-stream")


def transcribe(
    audio: bytes,
    filename: str,
    *,
    language: str | None = None,
    content_type: str | None = None,
) -> dict:
    if not settings.sarvam_api_key:
        raise UpstreamUnavailable(
            "Sarvam speech-to-text is not configured on this server: SARVAM_API_KEY is "
            "missing. Use the text fallback or ask the administrator to set it."
        )
    name, mime = resolve_mime(filename, content_type)
    files = {"file": (name, audio, mime)}
    data: dict[str, str] = {"model": settings.sarvam_stt_model}
    if language:
        data["language_code"] = STT_LANGUAGE_CODES.get(language, language)
        if language == "hinglish":
            # Keep English words/brand names in Latin script instead of Devanagari.
            data["mode"] = "codemix"
    try:
        response = _http().post(STT_URL, headers=_headers(), files=files, data=data)
    except httpx.TimeoutException as exc:
        raise UpstreamUnavailable(
            "Sarvam speech-to-text timed out. Check the network and try a shorter clip."
        ) from exc
    except httpx.RequestError as exc:
        raise UpstreamUnavailable(
            f"Could not reach Sarvam speech-to-text ({type(exc).__name__})."
        ) from exc
    if response.status_code >= 400:
        _raise_provider_error("speech-to-text", response)
    try:
        payload = response.json()
    except ValueError as exc:
        raise UpstreamError("Sarvam speech-to-text returned a non-JSON response.") from exc
    transcript = str(payload.get("transcript") or "").strip()
    if not transcript:
        raise UpstreamError(
            "Sarvam speech-to-text returned no transcript. Record a clearer, longer clip "
            "(up to 30 seconds) or use the text input."
        )
    return {
        "transcript": transcript,
        "language_code": payload.get("language_code") or data.get("language_code"),
        "model": settings.sarvam_stt_model,
        "request_id": payload.get("request_id"),
        "mime_type": mime,
    }


def synthesize(
    text: str,
    *,
    language: str = "hi",
    speaker: str | None = None,
    mime_type: str = "audio/wav",
) -> dict:
    if not settings.sarvam_api_key:
        raise UpstreamUnavailable(
            "Sarvam text-to-speech is not configured on this server: SARVAM_API_KEY is "
            "missing. The web client falls back to the browser's speech synthesiser."
        )
    cleaned = (text or "").strip()
    if not cleaned:
        raise UpstreamError("Cannot synthesize empty text.")
    selected_speaker = speaker or speaker_for_model(language)
    language_code = TTS_LANGUAGE_CODES.get(language, language)
    payload = {
        "text": cleaned[:2500],
        # Current REST API field. The old "target_language_code" name is ignored,
        # which made Sarvam reject the request because language_code is required.
        "language_code": language_code,
        "speaker": selected_speaker,
        "model": settings.sarvam_tts_model,
        "speech_sample_rate": 22050,
        "enable_preprocessing": True,
        "output_audio_codec": "wav",
    }
    try:
        response = _http().post(TTS_URL, headers=_headers(), json=payload)
    except httpx.TimeoutException as exc:
        raise UpstreamUnavailable(
            "Sarvam text-to-speech timed out. Try a shorter reply or use the browser voice."
        ) from exc
    except httpx.RequestError as exc:
        raise UpstreamUnavailable(
            f"Could not reach Sarvam text-to-speech ({type(exc).__name__})."
        ) from exc
    if response.status_code >= 400:
        _raise_provider_error("text-to-speech", response)
    try:
        data = response.json()
    except ValueError as exc:
        raise UpstreamError("Sarvam text-to-speech returned a non-JSON response.") from exc
    audios = data.get("audios") or []
    if not audios:
        raise UpstreamError("Sarvam text-to-speech returned no audio.")
    try:
        audio_bytes = base64.b64decode(audios[0])
    except (binascii.Error, ValueError) as exc:
        raise UpstreamError("Sarvam text-to-speech returned invalid base64 audio.") from exc
    if not audio_bytes:
        raise UpstreamError("Sarvam text-to-speech returned an empty audio file.")
    return {
        "audio_base64": base64.b64encode(audio_bytes).decode("ascii"),
        "mime_type": mime_type,
        "model": settings.sarvam_tts_model,
        "speaker": selected_speaker,
        "language_code": language_code,
        "request_id": data.get("request_id"),
        "audio_bytes": len(audio_bytes),
    }


def health() -> dict:
    missing = missing_environment()
    return {
        "configured": not missing,
        "status": "not_configured" if missing else "configured",
        "stt_model": settings.sarvam_stt_model,
        "tts_model": settings.sarvam_tts_model,
        "tts_speaker": speaker_for_model(),
        "missing_env": missing,
        "endpoints": {"stt": STT_URL, "tts": TTS_URL},
        "limits": {"stt_max_seconds": 30, "tts_max_characters": 2500, "upload_max_bytes": 8 * 1024 * 1024},
        "detail": (
            "Set SARVAM_API_KEY to enable Saaras STT and Bulbul TTS."
            if missing
            else "Sarvam key present. Live verification requires a real STT/TTS request."
        ),
    }
