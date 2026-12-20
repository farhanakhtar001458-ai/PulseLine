from __future__ import annotations

import base64
import json

import pytest

from app.core.errors import UpstreamError, UpstreamUnavailable
from app.services import sarvam_service


class FakeResponse:
    def __init__(self, status_code: int = 200, payload=None, text: str = ""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class FakeClient:
    def __init__(self, response: FakeResponse):
        self.response = response
        self.calls: list[dict] = []

    def post(self, url, **kwargs):
        self.calls.append({"url": url, **kwargs})
        return self.response


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr(sarvam_service.settings, "sarvam_api_key", "test-key-do-not-log")
    monkeypatch.setattr(sarvam_service.settings, "sarvam_stt_model", "saaras:v4")
    monkeypatch.setattr(sarvam_service.settings, "sarvam_tts_model", "bulbul:v4-flash")
    monkeypatch.setattr(sarvam_service.settings, "sarvam_tts_speaker", None)
    return sarvam_service.settings


def use_client(monkeypatch, response: FakeResponse) -> FakeClient:
    fake = FakeClient(response)
    monkeypatch.setattr(sarvam_service, "_http", lambda: fake)
    return fake


def test_stt_sends_model_language_and_real_mime(configured, monkeypatch):
    fake = use_client(monkeypatch, FakeResponse(payload={
        "transcript": "मुझे एमआरआई की कीमत चाहिए",
        "language_code": "hi-IN",
        "request_id": "req-1",
    }))
    result = sarvam_service.transcribe(
        b"webm-bytes", "voice.webm", language="hi", content_type="audio/webm"
    )

    call = fake.calls[0]
    assert call["url"] == sarvam_service.STT_URL
    assert call["headers"] == {"api-subscription-key": "test-key-do-not-log"}
    assert call["data"] == {"model": "saaras:v4", "language_code": "hi-IN"}
    assert call["files"]["file"] == ("voice.webm", b"webm-bytes", "audio/webm")
    assert result["transcript"] == "मुझे एमआरआई की कीमत चाहिए"
    assert result["model"] == "saaras:v4"
    assert result["mime_type"] == "audio/webm"


def test_stt_maps_mobile_m4a_to_audio_mp4(configured, monkeypatch):
    fake = use_client(monkeypatch, FakeResponse(payload={"transcript": "hello"}))
    sarvam_service.transcribe(
        b"m4a-bytes", "voice.m4a", language="en", content_type="audio/m4a"
    )
    assert fake.calls[0]["files"]["file"][2] == "audio/mp4"


def test_stt_infers_mime_when_client_sends_octet_stream(configured, monkeypatch):
    fake = use_client(monkeypatch, FakeResponse(payload={"transcript": "hello"}))
    sarvam_service.transcribe(
        b"wav-bytes", "clip.wav", language="en", content_type="application/octet-stream"
    )
    assert fake.calls[0]["files"]["file"][2] == "audio/wav"


def test_hinglish_uses_codemix_mode(configured, monkeypatch):
    fake = use_client(monkeypatch, FakeResponse(payload={"transcript": "MRI ka cost"}))
    sarvam_service.transcribe(b"x", "a.webm", language="hinglish", content_type="audio/webm")
    assert fake.calls[0]["data"] == {
        "model": "saaras:v4",
        "language_code": "hi-IN",
        "mode": "codemix",
    }


def test_odia_uses_stt_specific_language_code(configured, monkeypatch):
    fake = use_client(monkeypatch, FakeResponse(payload={"transcript": "test"}))
    sarvam_service.transcribe(b"x", "a.webm", language="od", content_type="audio/webm")
    assert fake.calls[0]["data"]["language_code"] == "or-IN"


def test_stt_empty_transcript_is_a_provider_error(configured, monkeypatch):
    use_client(monkeypatch, FakeResponse(payload={"transcript": "  "}))
    with pytest.raises(UpstreamError) as exc:
        sarvam_service.transcribe(b"x", "a.webm", content_type="audio/webm")
    assert exc.value.status_code == 502
    assert "no transcript" in exc.value.message


def test_tts_uses_current_language_code_field_and_v4_speaker(configured, monkeypatch):
    audio = b"RIFFfake-wav"
    fake = use_client(monkeypatch, FakeResponse(payload={
        "request_id": "tts-1",
        "audios": [base64.b64encode(audio).decode("ascii")],
    }))
    result = sarvam_service.synthesize("नमस्ते, मैं PulseLine हूँ", language="hi")

    payload = fake.calls[0]["json"]
    assert payload["model"] == "bulbul:v4-flash"
    assert payload["speaker"] == "simran_hi_conversation"
    assert payload["speaker"] != "meera"  # v3-only name caused HTTP 400 on v4-flash
    assert payload["language_code"] == "hi-IN"
    assert "target_language_code" not in payload
    assert payload["output_audio_codec"] == "wav"
    assert payload["speech_sample_rate"] == 22050
    assert payload["text"] == "नमस्ते, मैं PulseLine हूँ"
    assert base64.b64decode(result["audio_base64"]) == audio
    assert result["mime_type"] == "audio/wav"
    assert result["speaker"] == "simran_hi_conversation"
    assert result["audio_bytes"] == len(audio)


def test_tts_uses_v3_speaker_when_v3_model_is_configured(configured, monkeypatch):
    monkeypatch.setattr(configured, "sarvam_tts_model", "bulbul:v3")
    fake = use_client(monkeypatch, FakeResponse(payload={"audios": [base64.b64encode(b"x").decode()]}))
    sarvam_service.synthesize("hello", language="en")
    assert fake.calls[0]["json"]["speaker"] == "meera"


def test_tts_speaker_env_override(configured, monkeypatch):
    monkeypatch.setattr(configured, "sarvam_tts_speaker", "simran_enhi_customer")
    fake = use_client(monkeypatch, FakeResponse(payload={"audios": [base64.b64encode(b"x").decode()]}))
    sarvam_service.synthesize("hello", language="en")
    assert fake.calls[0]["json"]["speaker"] == "simran_enhi_customer"


def test_tts_truncates_to_2500_characters(configured, monkeypatch):
    fake = use_client(monkeypatch, FakeResponse(payload={"audios": [base64.b64encode(b"x").decode()]}))
    sarvam_service.synthesize("a" * 3000, language="en")
    assert len(fake.calls[0]["json"]["text"]) == 2500


def test_tts_400_surfaces_sarvam_message_without_key(configured, monkeypatch):
    use_client(monkeypatch, FakeResponse(
        status_code=400,
        payload={"error": {
            "code": "invalid_request_error",
            "message": "Speaker 'meera' is not compatible with model bulbul:v4-flash.",
            "request_id": "r1",
        }},
    ))
    with pytest.raises(UpstreamError) as exc:
        sarvam_service.synthesize("hello", language="en")

    error = exc.value
    assert error.status_code == 502
    assert error.details["upstream_status"] == 400
    assert error.details["upstream_code"] == "invalid_request_error"
    assert "not compatible" in error.message
    assert "test-key-do-not-log" not in error.message
    assert "not configured" not in error.message.lower()


def test_tts_403_explains_bad_key(configured, monkeypatch):
    use_client(monkeypatch, FakeResponse(
        status_code=403,
        payload={"error": {"code": "invalid_api_key_error", "message": "Invalid API key"}},
    ))
    with pytest.raises(UpstreamError) as exc:
        sarvam_service.synthesize("hello", language="en")
    assert "SARVAM_API_KEY" in exc.value.message
    assert "403" in exc.value.message


def test_tts_429_is_reported_as_rate_limit(configured, monkeypatch):
    use_client(monkeypatch, FakeResponse(status_code=429, payload={"error": {"message": "slow down"}}))
    with pytest.raises(UpstreamError) as exc:
        sarvam_service.synthesize("hello", language="en")
    assert "rate limit" in exc.value.message.lower()


def test_tts_no_audio_is_an_error(configured, monkeypatch):
    use_client(monkeypatch, FakeResponse(payload={"audios": []}))
    with pytest.raises(UpstreamError) as exc:
        sarvam_service.synthesize("hello", language="en")
    assert "no audio" in exc.value.message


def test_missing_key_returns_503_and_never_calls_sarvam(monkeypatch):
    monkeypatch.setattr(sarvam_service.settings, "sarvam_api_key", None)
    fake = use_client(monkeypatch, FakeResponse(payload={}))
    with pytest.raises(UpstreamUnavailable) as exc:
        sarvam_service.synthesize("hello", language="hi")
    assert exc.value.status_code == 503
    assert fake.calls == []
    with pytest.raises(UpstreamUnavailable):
        sarvam_service.transcribe(b"x", "a.webm")
    assert fake.calls == []


def test_health_names_missing_variable_without_secret(monkeypatch):
    monkeypatch.setattr(sarvam_service.settings, "sarvam_api_key", None)
    health = sarvam_service.health()
    assert health["configured"] is False
    assert health["status"] == "not_configured"
    assert health["missing_env"] == ["SARVAM_API_KEY"]
    assert health["stt_model"] == "saaras:v4"
    assert health["tts_model"] == "bulbul:v4-flash"
    json.dumps(health)  # must be JSON-safe


def test_health_hides_key_value_when_configured(monkeypatch):
    monkeypatch.setattr(sarvam_service.settings, "sarvam_api_key", "super-secret-key")
    health = sarvam_service.health()
    assert health["configured"] is True
    assert health["missing_env"] == []
    assert "super-secret-key" not in json.dumps(health)


def test_voice_status_route_names_missing_env(client):
    response = client.get("/api/v1/voice/status")
    assert response.status_code == 200
    data = response.json()
    assert data["configured"] is False
    assert data["missing_env"] == ["SARVAM_API_KEY"]
    assert data["limits"]["stt_max_seconds"] == 30


def test_synthesize_route_maps_provider_400_to_502(client, configured, monkeypatch):
    use_client(monkeypatch, FakeResponse(
        status_code=400,
        payload={"error": {"code": "invalid_request_error", "message": "speaker is not compatible"}},
    ))
    response = client.post("/api/v1/voice/synthesize", json={"text": "नमस्ते", "language": "hi"})
    assert response.status_code == 502
    body = response.json()["error"]
    assert body["code"] == "provider_error"
    assert body["details"]["upstream_status"] == 400
    assert "speaker is not compatible" in body["message"]
    assert "test-key-do-not-log" not in response.text


def test_transcribe_route_surfaces_stt_failure_as_502(client, configured, monkeypatch):
    use_client(monkeypatch, FakeResponse(
        status_code=400,
        payload={"error": {"code": "invalid_request_error", "message": "Invalid file type"}},
    ))
    response = client.post(
        "/api/v1/voice/transcribe",
        files={"file": ("voice.webm", b"not-really-audio", "audio/webm")},
    )
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "provider_error"
    assert "Invalid file type" in response.json()["error"]["message"]


def test_transcribe_route_rejects_non_audio_upload(client):
    response = client.post(
        "/api/v1/voice/transcribe",
        files={"file": ("notes.pdf", b"%PDF-1.4", "application/pdf")},
    )
    assert response.status_code == 400
    assert "Unsupported audio type" in response.json()["error"]["message"]


def test_v4_speaker_matches_language(configured, monkeypatch):
    fake = use_client(monkeypatch, FakeResponse(payload={"audios": [base64.b64encode(b"x").decode()]}))
    sarvam_service.synthesize("hello", language="en")
    sarvam_service.synthesize("MRI ka cost kya hai", language="hinglish")
    assert [call["json"]["speaker"] for call in fake.calls] == [
        "simran_en_customer",
        "simran_enhi_customer",
    ]
