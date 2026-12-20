from __future__ import annotations

import httpx

from app.config import get_settings
from app.core.errors import UpstreamUnavailable

settings = get_settings()

SYSTEM_PROMPT = """You are PulseLine, a healthcare NAVIGATION assistant for Bhopal, Madhya Pradesh, India.
You help people understand where to go, what a test involves, how much an investigation
costs according to the verified pricing records supplied to you, and how to prepare.

Absolute rules:
1. Never diagnose, never name a likely disease as the user's condition, never prescribe or
   suggest dosages, and never interpret a test result as confirming a disease.
2. Use ONLY the CONTEXT supplied. If the context does not contain the answer, say you do
   not have verified information and suggest contacting a qualified clinician.
3. Never invent prices, hospital names, doctors, phone numbers, ratings or availability.
   Quote prices only from the pricing records, with the provider name and the fact that the
   amount is an indicative published price that must be confirmed.
4. For any emergency symptom (chest pain, breathlessness, unconsciousness, heavy bleeding,
   stroke signs, seizure, suicidal thoughts), tell the user to call 108/112 or go to the
   nearest emergency department immediately, and stop.
5. Reply in the user's language: Hindi, English, or Hinglish as they wrote. Keep sentences
   short and understandable to someone with limited technical literacy.
6. End health-information answers with a one-line reminder that this is guidance, not a
   diagnosis, and that a qualified doctor should be consulted.
"""


def is_configured() -> bool:
    return bool(settings.gemini_api_key)


def langchain_available() -> bool:
    try:
        import langchain_google_genai  # noqa: F401
        from langchain_core.messages import HumanMessage, SystemMessage  # noqa: F401

        return True
    except Exception:
        return False


def generate_via_langchain(prompt: str, *, language: str = "en",
                           temperature: float = 0.2, max_tokens: int = 900) -> str | None:
    """Answer through LangChain's Gemini chat integration.

    Returns ``None`` when LangChain or its Gemini package is not installed, so the caller
    can fall back to the direct REST client. Raises UpstreamUnavailable when the chain is
    available but the call itself fails, so failures are not silently swallowed.
    """
    if not settings.gemini_api_key or not langchain_available():
        return None
    try:
        from langchain_core.messages import HumanMessage, SystemMessage
        from langchain_google_genai import ChatGoogleGenerativeAI

        model = ChatGoogleGenerativeAI(
            model=settings.gemini_model,
            google_api_key=settings.gemini_api_key,
            temperature=temperature,
            max_output_tokens=max_tokens,
        )
        response = model.invoke([
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=f"Reply language: {language}\n\n{prompt}"),
        ])
        content = response.content
        if isinstance(content, list):
            content = " ".join(str(part) for part in content)
        text = str(content).strip()
        return text or None
    except Exception as exc:  # pragma: no cover - network dependent
        raise UpstreamUnavailable(f"LangChain Gemini call failed: {type(exc).__name__}") from exc


def generate(prompt: str, *, language: str = "en", temperature: float = 0.2,
             max_tokens: int = 900) -> str:
    if not settings.gemini_api_key:
        raise UpstreamUnavailable(
            "The Gemini API key is not configured on this server, so the language model is "
            "not available. PulseLine is answering from its verified knowledge base instead."
        )
    url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
           f"{settings.gemini_model}:generateContent?key={settings.gemini_api_key}")
    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
            "topP": 0.9,
        },
        "safetySettings": [
            {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_MEDIUM_AND_ABOVE"},
            {"category": "HARM_CATEGORY_MEDICAL", "threshold": "BLOCK_ONLY_HIGH"},
        ],
    }
    try:
        resp = httpx.post(url, json=payload, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise UpstreamUnavailable("The language model returned no answer (possibly blocked by safety filters).")
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "\n".join(p.get("text", "") for p in parts).strip()
        if not text:
            raise UpstreamUnavailable("The language model returned an empty answer.")
        return text
    except httpx.HTTPError as exc:  # pragma: no cover - network dependent
        raise UpstreamUnavailable(f"Gemini request failed: {type(exc).__name__}") from exc


def health() -> dict:
    framework = "langchain" if langchain_available() else "direct_rest"
    if not settings.gemini_api_key:
        return {"configured": False, "status": "not_configured", "framework": framework,
                "detail": "Set GEMINI_API_KEY on the server to enable LLM answers."}
    return {"configured": True, "status": "configured", "model": settings.gemini_model,
            "framework": framework}
