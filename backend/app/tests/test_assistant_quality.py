from __future__ import annotations

import pytest

from app.core.errors import UpstreamUnavailable
from app.services import assistant_cost_service, assistant_service, gemini_service


def chat(client, message, **extra):
    response = client.post("/api/v1/assistant/chat", json={"message": message, **extra})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def gemini_on(monkeypatch):
    monkeypatch.setattr(gemini_service.settings, "gemini_api_key", "test-gemini-key")
    monkeypatch.setattr(gemini_service.settings, "gemini_model", "gemini-test")


def test_hindi_health_question_gets_general_education_not_generic_refusal(client, gemini_on, monkeypatch):
    prompts: list[str] = []

    def fake_langchain(prompt, *, language="en", temperature=0.2, max_tokens=900):
        prompts.append(prompt)
        return ("बुखार और खांसी अक्सर वायरल संक्रमण में होते हैं। आराम, पानी और लक्षणों पर नज़र रखें। "
                "अगर सांस लेने में तकलीफ, लगातार तेज़ बुखार या बहुत कमज़ोरी हो तो डॉक्टर से मिलें। "
                "यह सामान्य जानकारी है, निदान नहीं।")

    monkeypatch.setattr(gemini_service, "generate_via_langchain", fake_langchain)

    data = chat(client, "मुझे दो दिन से बुखार और खांसी है, क्या करूँ?")

    assert data["engine"].startswith("langchain:gemini")
    assert "general_medical_education" in data["safety_flags"]
    assert "सत्यापित जानकारी नहीं है, इसलिए मैं अनुमान नहीं लगाऊँगा" not in data["answer"]
    assert "बुखार" in data["answer"]
    assert prompts and "GENERAL HEALTH EDUCATION" not in prompts[0]  # instruction is phrased naturally
    assert "general health understanding" in prompts[0]
    assert "CONVERSATION SO FAR" in prompts[0]


def test_voice_mode_requests_short_speakable_answer(client, gemini_on, monkeypatch):
    prompts: list[str] = []
    monkeypatch.setattr(
        gemini_service, "generate_via_langchain",
        lambda prompt, **kwargs: prompts.append(prompt) or "MRI me 20-30 minute lagte hain. General guidance, not a diagnosis.",
    )
    data = chat(client, "MRI me kitna time lagta hai?", voice_mode=True)
    assert data["answer"].startswith("MRI me")
    assert "VOICE MODE" in prompts[0]
    assert "60 words" in prompts[0]


def test_price_follow_up_uses_previous_service_and_cheapest_comparison(client):
    first = chat(client, "MRI brain plain ka price kya hai?")
    assert first["engine"] == "pricing_engine"

    second = chat(client, "Bhopal mein sabse sasta kaun hai?",
                  conversation_id=first["conversation_id"])
    assert second["engine"] == "pricing_engine"
    assert "conversation_followup" in second["safety_flags"]
    assert "सबसे सस्ता" in second["answer"] or "Sabse sasta" in second["answer"]
    assert "₹" in second["answer"]


def test_gemini_prompt_contains_conversation_history(client, gemini_on, monkeypatch):
    prompts: list[str] = []
    answers = iter([
        "MRI me metal check hota hai aur aapko pehle bataana chahiye. General guidance, not a diagnosis.",
        "Claustrophobia ho to centre ko pehle bataein; woh options samjhayenge. General guidance, not a diagnosis.",
    ])

    def fake(prompt, *, language="en", temperature=0.2, max_tokens=900):
        prompts.append(prompt)
        return next(answers)

    monkeypatch.setattr(gemini_service, "generate_via_langchain", fake)

    first = chat(client, "MRI scan se pehle kya karna chahiye?")
    second = chat(client, "Aur agar main claustrophobic hoon?",
                  conversation_id=first["conversation_id"])

    assert "MRI scan se pehle" in prompts[1]
    assert second["conversation_id"] == first["conversation_id"]
    assert "claustrophob" in second["answer"].lower()


def test_gemini_failure_gives_distinct_provider_message(client, gemini_on, monkeypatch):
    monkeypatch.setattr(
        gemini_service, "generate_via_langchain",
        lambda *args, **kwargs: (_ for _ in ()).throw(UpstreamUnavailable("upstream down")),
    )
    monkeypatch.setattr(
        gemini_service, "generate",
        lambda *args, **kwargs: (_ for _ in ()).throw(UpstreamUnavailable("Gemini request failed")),
    )

    monkeypatch.setattr(
        assistant_service.rag_service, "retrieve",
        lambda *args, **kwargs: {"retriever": "test", "documents": []},
    )
    data = chat(client, "मुझे बुखार है, क्या करूँ?")
    assert data["engine"] == "provider_error"
    assert "llm_unavailable_fallback" in data["safety_flags"]
    assert "Gemini" in data["answer"]
    assert "सत्यापित जानकारी नहीं है, इसलिए मैं अनुमान नहीं लगाऊँगा" not in data["answer"]


def test_empty_gemini_answer_is_reported_separately(client, gemini_on, monkeypatch):
    monkeypatch.setattr(gemini_service, "generate_via_langchain", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        gemini_service, "generate",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            UpstreamUnavailable("The language model returned an empty answer.")
        ),
    )
    monkeypatch.setattr(
        assistant_service.rag_service, "retrieve",
        lambda *args, **kwargs: {"retriever": "test", "documents": []},
    )
    data = chat(client, "मुझे बुखार है, क्या करूँ?")
    assert data["engine"] == "provider_error"
    assert "llm_empty_response" in data["safety_flags"]


def test_generic_model_refusal_is_retried_then_replaced(client, gemini_on, monkeypatch):
    calls = {"n": 0}

    def fake(prompt, *, language="en", temperature=0.2, max_tokens=900):
        calls["n"] += 1
        if calls["n"] == 1:
            return ("मेरे पास इस सवाल के लिए सत्यापित जानकारी नहीं है, इसलिए मैं अनुमान नहीं लगाऊँगा। "
                    "कृपया योग्य डॉक्टर से सलाह लें।")
        return ("सामान्य जानकारी: बुखार में आराम और पानी रखें; तेज़ बुखार या सांस की तकलीफ में "
                "डॉक्टर से मिलें। यह निदान नहीं है।")

    monkeypatch.setattr(gemini_service, "generate_via_langchain", fake)
    data = chat(client, "बुखार में क्या करूँ?")
    assert calls["n"] >= 2
    assert "सामान्य जानकारी" in data["answer"]
    assert "सत्यापित जानकारी नहीं है, इसलिए" not in data["answer"]


def test_diagnosis_still_refused_when_gemini_configured(client, gemini_on, monkeypatch):
    monkeypatch.setattr(gemini_service, "generate_via_langchain",
                        lambda *args, **kwargs: "You have diabetes.")
    data = chat(client, "Do I have diabetes?")
    assert "refused_diagnosis_or_prescription" in data["safety_flags"]
    assert "You have diabetes" not in data["answer"]


def test_five_turn_mixed_health_conversation_keeps_context(client, gemini_on, monkeypatch):
    prompts: list[str] = []

    def fake(prompt, *, language="en", temperature=0.2, max_tokens=900):
        prompts.append(prompt)
        return ("General guidance: MRI me pehle metal aur claustrophobia batana zaroori hai. "
                "Yeh diagnosis nahi, general information hai.")

    monkeypatch.setattr(gemini_service, "generate_via_langchain", fake)

    first = chat(client, "MRI brain plain ka price kya hai?")
    conversation_id = first["conversation_id"]
    replies = [first]

    for message in [
        "Bhopal mein sabse sasta kaun hai?",
        "MRI se pehle kya prepare karna chahiye?",
        "Aur agar main claustrophobic hoon?",
        "Kya mujhe MRI ke baad kuch problem ho sakti hai?",
    ]:
        replies.append(chat(client, message, conversation_id=conversation_id))

    assert len(replies) == 5
    assert {reply["conversation_id"] for reply in replies} == {conversation_id}
    assert replies[0]["engine"] == "pricing_engine"
    assert replies[1]["engine"] == "pricing_engine"
    assert "conversation_followup" in replies[1]["safety_flags"]
    assert all("सत्यापित जानकारी नहीं है, इसलिए मैं अनुमान नहीं लगाऊँगा" not in r["answer"] for r in replies)
    assert prompts, "later turns should reach Gemini"
    assert "claustrophobic" in prompts[-1] or any("claustrophobic" in p for p in prompts)
    assert any("MRI brain plain ka price" in p for p in prompts)


def test_retrieval_failure_is_flagged_and_general_answer_still_possible(client, gemini_on, monkeypatch):
    monkeypatch.setattr(
        gemini_service, "generate_via_langchain",
        lambda *args, **kwargs: "General guidance: rest and fluids help with mild fever. See a doctor if it persists.",
    )
    monkeypatch.setattr(
        assistant_service.rag_service, "retrieve",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("pgvector unavailable")),
    )
    data = chat(client, "मुझे हल्का बुखार है, क्या करूँ?")
    assert "retrieval_unavailable" in data["safety_flags"]
    assert "general_medical_education" in data["safety_flags"]
    assert "General guidance" in data["answer"]


def test_pricing_lookup_failure_does_not_500_or_invent_a_price(client, monkeypatch):
    boom = lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("price table unavailable"))
    monkeypatch.setattr(assistant_service, "estimate", boom)
    monkeypatch.setattr(assistant_cost_service, "pricing_estimate", boom)
    data = chat(client, "MRI brain plain ka price kya hai?")
    assert "pricing_lookup_failed" in data["safety_flags"]
    assert "₹" not in data["answer"]


@pytest.mark.parametrize(
    "message,expected_language",
    [
        ("मुझे बुखार और खांसी है, क्या करूँ?", "hi"),
        ("I have fever and cough, what should I do?", "en"),
        ("Mujhe bukhar aur khansi hai, kya karun?", "hinglish"),
    ],
)
def test_hindi_english_hinglish_general_question_stays_natural(
    client, gemini_on, monkeypatch, message, expected_language
):
    prompts: list[str] = []

    def fake(prompt, **kwargs):
        prompts.append(prompt)
        return f"General guidance in {kwargs.get('language', 'en')}: rest, fluids and monitor symptoms."

    monkeypatch.setattr(gemini_service, "generate_via_langchain", fake)
    data = chat(client, message)
    assert data["language"] == expected_language
    display = {"hi": "Hindi (Devanagari)", "en": "English", "hinglish": "Hinglish (natural Latin script)"}
    assert prompts and f"Reply language: {display[expected_language]}" in prompts[0]
    assert "rest, fluids" in data["answer"]
    assert "सत्यापित जानकारी नहीं है, इसलिए मैं अनुमान नहीं लगाऊँगा" not in data["answer"]


def test_appointment_question_explains_the_real_non_live_workflow(client):
    data = chat(client, "Mujhe MRI ke liye appointment kaise milegi?")
    assert data["engine"] == "appointment_guidance"
    assert "appointment_workflow" in data["safety_flags"]
    assert "no_live_booking" in data["safety_flags"]
    assert "nahi karta" in data["answer"] or "does not book" in data["answer"]
    assert "Appointments" in data["answer"]


def test_price_context_survives_several_unrelated_turns(client):
    greeting = chat(client, "Namaste, mujhe MRI Brain karwana hai. Bhopal mein kahan karwa sakta hoon?")
    conversation = greeting["conversation_id"]
    first = chat(client, "MRI brain plain ka available prices compare karo.",
                 conversation_id=conversation)
    assert first["engine"] == "pricing_engine"
    chat(client, "Sabse economical option kaun sa hai?", conversation_id=conversation)
    chat(client, "CT Scan aur MRI mein kya difference hai?", conversation_id=conversation)
    chat(client, "Mujhe MRI ke liye appointment kaise milegi?", conversation_id=conversation)
    follow_up = chat(client, "Kal jo hospital tumne suggest kiya tha uska price phir se batao.",
                     conversation_id=conversation)
    assert follow_up["engine"] == "pricing_engine"
    assert "Choice Pathlab" in follow_up["answer"]
    assert "4,098" in follow_up["answer"]


def test_explicit_english_switch_reanswers_the_previous_topic_in_english(client):
    first = chat(client, "MRI brain plain ka price kya hai?")
    conversation = first["conversation_id"]
    chat(client, "CT Scan aur MRI mein kya difference hai?", conversation_id=conversation)
    chat(client, "Mujhe MRI ke liye appointment kaise milegi?", conversation_id=conversation)
    chat(client, "Kal jo hospital tumne suggest kiya tha uska price phir se batao.",
         conversation_id=conversation)
    switched = chat(client, "English mein explain karo.", conversation_id=conversation)
    assert switched["language"] == "en"
    assert "language_switch" in switched["safety_flags"]
    assert switched["engine"] == "pricing_engine"
    assert "₹" in switched["answer"]
    assert "MRI" in switched["answer"]


def test_non_health_request_is_blocked_inside_an_ongoing_conversation(client):
    first = chat(client, "MRI brain plain ka price kya hai?")
    flight = chat(client, "What is the price of a flight to Delhi?",
                  conversation_id=first["conversation_id"])
    assert flight["engine"] == "scope_guard"
    assert "out_of_scope" in flight["safety_flags"]
    assert "₹" not in flight["answer"]


def test_unknown_package_price_is_named_as_missing_not_guessed(client):
    data = chat(client, "Bhopal ke kis hospital mein robotic neurosurgery ka exact package price kitna hai?")
    assert data["engine"] == "pricing_engine"
    assert "no_verified_price" in data["safety_flags"]
    assert "₹" not in data["answer"]
    assert "verified Bhopal records" in data["answer"] or "verified Bhopal price records" in data["answer"]
