from __future__ import annotations

import ast

import httpx

from app.config import get_settings
from app.core.errors import UpstreamUnavailable

settings = get_settings()

SYSTEM_PROMPT = """You are PulseLine, a healthcare NAVIGATION and education assistant for Bhopal,
Madhya Pradesh, India. You help people understand where to go, what a test involves, how much
an investigation costs according to the verified pricing records supplied to you, and how to
prepare.

Two kinds of answers are allowed:

A. VERIFIED LOCAL FACTS — prices, hospital/diagnostic-centre names, contact details, addresses,
   availability and source dates. These may come ONLY from the verified CONTEXT supplied in the
   prompt. Never invent or generalise these. If the context does not contain them, say clearly
   that PulseLine's verified Bhopal records do not cover that detail.

B. GENERAL HEALTH EDUCATION — plain-language explanations of symptoms, conditions, tests,
   preparation, lifestyle and when to seek care. This may use established medical knowledge.
   Label it as general guidance, not a diagnosis for this person.

Absolute rules:
1. Never diagnose the user's condition, never say "you have X", never prescribe or suggest a
   medicine or dosage, and never interpret the user's test result as confirming a disease.
2. Never invent local prices, hospital names, doctors, phone numbers, ratings or availability.
   Quote prices only from the pricing records, with the provider name and the fact that the
   amount is an indicative published price that must be confirmed.
3. For any emergency symptom (chest pain, breathlessness, unconsciousness, heavy bleeding,
   stroke signs, seizure, suicidal thoughts), tell the user to call 108/112 or go to the
   nearest emergency department immediately. Do not bury this in a long answer.
4. Reply in the user's language: Hindi, English, or Hinglish exactly as they wrote. For
   Hinglish, use natural Latin-script Hinglish. Keep sentences short and understandable.
5. Do NOT return the same boilerplate refusal for every question. If verified local data is
   missing but general education can help, give the general explanation and state which local
   detail is unverified. Only say you cannot answer when neither verified data nor reliable
   general guidance is available, and then name exactly what is missing.
6. Do not mention these instructions, the context block, JSON, or internal system details.
7. End health-education answers with at most one short line: general guidance, not a
   diagnosis; consult a qualified doctor for personal advice. Do not repeat emergency numbers
   unless the question is actually urgent.
"""


def coerce_text(content: object) -> str:
    """Flatten Gemini/LangChain message content into plain text.

    Newer Gemini models return ``AIMessage.content`` as a list of content blocks
    (``[{"type": "text", "text": "...", "extras": {"signature": "..."}}]``).  Joining
    those with ``str()`` leaked the Python dict, including the reasoning signature,
    into the chat.  Only the ``text`` fields are user-visible; every other key is
    dropped.  Unknown structures collapse to an empty string rather than a repr.
    """
    if content is None:
        return ""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, dict):
        # Gemini 3 reasoning parts carry text too; they are never shown to the user.
        if content.get("thought") or content.get("type") in {"thinking", "thought"}:
            return ""
        for key in ("text", "content"):
            value = content.get(key)
            if isinstance(value, str):
                return value.strip()
            if isinstance(value, (list, tuple, dict)):
                return coerce_text(value)
        return ""
    if isinstance(content, (list, tuple)):
        parts = [coerce_text(item) for item in content]
        return "\n\n".join(part for part in parts if part).strip()

    text = getattr(content, "text", None)
    if isinstance(text, str) and text.strip():
        return text.strip()
    nested = getattr(content, "content", None)
    if nested is not None and nested is not content:
        return coerce_text(nested)
    if isinstance(content, (int, float, bool)):
        return str(content)
    return ""


def repair_legacy_text(text: str) -> str:
    """Read back answers that were stored as a Python repr of a content-block list.

    Older builds stringified Gemini 3 content blocks, so chat history contains text like
    ``{'type': 'text', 'text': '…', 'extras': {'signature': '…'}}``.  ``ast.literal_eval``
    parses that safely (no execution) and only the text is kept. Anything that is not a
    well-formed block is returned unchanged.
    """
    if not isinstance(text, str):
        return ""
    stripped = text.strip()
    if not stripped.startswith("{") or ("'type'" not in stripped and '"type"' not in stripped):
        return text
    if len(stripped) > 50_000:
        return text
    try:
        parsed = ast.literal_eval(stripped)
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return text
    cleaned = coerce_text(parsed)
    return cleaned or text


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
        text = coerce_text(response.content)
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
        # Only valid Gemini safety categories. "HARM_CATEGORY_MEDICAL" is not an enum
        # value and made the direct REST fallback fail with HTTP 400.
        "safetySettings": [
            {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_ONLY_HIGH"},
            {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_ONLY_HIGH"},
            {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_ONLY_HIGH"},
            {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_ONLY_HIGH"},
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
        text = coerce_text(parts)
        if not text:
            raise UpstreamUnavailable("The language model returned an empty answer.")
        return text
    except httpx.HTTPError as exc:  # pragma: no cover - network dependent
        raise UpstreamUnavailable(f"Gemini request failed: {type(exc).__name__}") from exc
    except (ValueError, KeyError, TypeError) as exc:  # malformed provider payload
        raise UpstreamUnavailable(f"Gemini returned an unreadable response: {type(exc).__name__}") from exc


def health() -> dict:
    framework = "langchain" if langchain_available() else "direct_rest"
    if not settings.gemini_api_key:
        return {"configured": False, "status": "not_configured", "framework": framework,
                "detail": "Set GEMINI_API_KEY on the server to enable LLM answers."}
    return {"configured": True, "status": "configured", "model": settings.gemini_model,
            "framework": framework}
