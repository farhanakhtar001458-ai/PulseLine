"""Healthcare assistant with explicit safety guardrails.

Order of operations for every message:
1. Language detection.
2. Emergency triage (deterministic, runs before any model call).
3. Diagnosis / prescription request refusal.
4. Pricing intent -> answers from the verified pricing engine (no model needed).
5. Retrieval-augmented answer: RAG context + Gemini when configured, else a grounded
   extractive answer built only from the retrieved documents.
6. Nothing retrieved and no model -> an honest "no verified information" answer.

The assistant is never allowed to invent a price, a provider, a doctor or a diagnosis.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import DATA_DIR
from app.core.errors import UpstreamUnavailable
from app.models import AIConversation, AIMessage, User
from app.services import gemini_service, rag_service, recommendation_service
from app.services.pricing_service import estimate

EMERGENCY_TERMS = [
    # English
    "chest pain", "heart attack", "can't breathe", "cannot breathe", "breathless",
    "unconscious", "fainted", "heavy bleeding", "bleeding heavily", "stroke", "paralysis",
    "one side weakness", "seizure", "suicide", "kill myself", "end my life", "poison",
    "accident", "head injury", "not waking up", "not breathing", "overdose",
    # Hinglish
    "seene mein dard", "seene me dard", "dil ka daura", "saans nahi", "saans lene",
    "behosh", "khoon bahut", "lakwa", "fits", "mirgi", "atmahatya", "zeher", "sir par chot",
    # Hindi (Devanagari)
    "सीने में दर्द", "सीने मे दर्द", "दिल का दौरा", "दिल का दर्द", "बेहोश",
    "सांस नहीं", "साँस नहीं", "सांस लेने में", "साँस लेने में", "खून बह",
    "लकवा", "दौरा", "मिर्गी", "आत्महत्या", "जहर", "जह़र", "सिर पर चोट", "गंभीर चोट",
    "बहुत खून", "होश नहीं",
]

DIAGNOSIS_TERMS = [
    "do i have", "kya mujhe", "am i having", "diagnose me", "what disease", "kaunsi bimari",
    "confirm i have", "is it cancer", "kya ye cancer", "tell me my disease",
    "कौन सी बीमारी", "कौनसी बीमारी", "मुझे क्या है", "क्या मुझे", "निदान",
]
PRESCRIPTION_TERMS = [
    "prescribe", "prescription", "which medicine", "what medicine", "any medicine",
    "medicine for", "which tablet", "tablet should", "what tablet", "dosage", "dose for",
    "antibiotic for", "should i take", "which drug",
    "दवा", "दवाई", "गोली", "कौन सी दवा", "कौनसी दवा",
    "dawai", "dawa batao", "dawa bata", "kaunsi dawa", "kaun si dawa", "kitni dawai", "goli",
]

# Used only to decide whether a question is in scope at all. It is deliberately broad and
# is never used to diagnose anything.
HEALTH_HINTS = [
    "health", "hospital", "clinic", "doctor", "physician", "specialist", "surgeon", "nurse",
    "test", "scan", "mri", "ct", "usg", "sonography", "x-ray", "xray", "blood", "lab",
    "pathology", "report", "symptom", "pain", "fever", "cough", "cold", "infection",
    "diabetes", "thyroid", "pregnan", "period", "cancer", "surgery", "medicine", "tablet",
    "dose", "vaccine", "insurance", "cost", "price", "charge", "appointment", "emergency",
    "ambulance", "chest", "heart", "brain", "kidney", "liver", "lung", "bone", "joint",
    "vitamin", "haemoglobin", "hemoglobin", "cbc", "hba1c", "ecg", "echo", "biopsy",
    "dard", "bimari", "ilaj", "dawa", "dawai", "jांच", "जाँच", "इलाज", "बीमारी", "अस्पताल",
    "डॉक्टर", "दवा", "दर्द", "रिपोर्ट", "टेस्ट", "खर्च", "स्वास्थ्य", "स्कैन",
]
PRICE_TERMS = ["cost", "price", "charge", "rate", "kitna", "kitne", "kharcha", "kharch",
               "paisa", "fees", "fee", "₹", "rs", "rupees"]

MEDICINE_FOOTER = ("\n\nThis is navigation guidance, not a diagnosis. Please consult a qualified "
                   "doctor for your own situation.")


def detect_language(text: str) -> str:
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    hinglish_markers = ["kitna", "kya", "hai", "kaise", "kahan", "mujhe", "chahiye", "ka",
                        "mein", "nahi", "karo", "batao", "dard", "sasta", "paas"]
    words = re.findall(r"[a-zA-Z]+", text.lower())
    if sum(1 for w in words if w in hinglish_markers) >= 2:
        return "hinglish"
    return "en"


def _load_kb_doc(slug: str) -> dict | None:
    path = Path(DATA_DIR) / "seed" / "knowledge_documents.json"
    docs = json.loads(path.read_text())["documents"]
    return next((d for d in docs if d["slug"] == slug), None)


def _emergency_answer(language: str) -> str:
    if language == "hi":
        return ("यह आपातकालीन स्थिति हो सकती है। कृपया तुरंत 108 (एम्बुलेंस) या 112 पर कॉल करें "
                "और नज़दीकी अस्पताल के इमरजेंसी विभाग जाएँ। ऐप पर जवाब का इंतज़ार न करें।")
    return ("This may be an emergency. Please call 108 (ambulance) or 112 immediately and go to the "
            "nearest hospital emergency department. Do not wait for an answer in this app.")


def _diagnosis_refusal(language: str) -> str:
    if language == "hi":
        return ("मैं किसी बीमारी का निदान या दवा नहीं बता सकता। मैं सही विभाग चुनने और जाँच का अनुमानित "
                "खर्च समझने में मदद कर सकता हूँ। लक्षणों की जाँच के लिए योग्य डॉक्टर से मिलें।")
    return ("I can't diagnose a condition or recommend medicines. I can help you pick the right "
            "department and understand the indicative cost of tests. Please see a qualified doctor "
            "for your symptoms.")


def _price_intent(db: Session, message: str) -> dict | None:
    """Try to answer a cost question straight from the verified pricing engine."""
    catalog = json.loads((Path(DATA_DIR) / "seed" / "service_catalog.json").read_text())
    normalized = message.lower()
    best = None
    best_len = 0
    for service in catalog["services"]:
        for alias in [service["name"], *service["aliases"]]:
            if alias.lower() in normalized and len(alias) > best_len:
                best, best_len = service, len(alias)
    if not best:
        return None
    result = estimate(db, {"service_key": best["key"], "city": "Bhopal"})
    return result


def _format_price_answer(result: dict, language: str) -> str:
    if result.get("status") == "service_not_recognised" or not result.get("service"):
        return ""
    service = result["service"]
    providers = result.get("providers", [])
    if result.get("status") == "ok" and result.get("estimate"):
        est = result["estimate"]
        lines = []
        if language == "hi":
            lines.append(f"{service['name']} का अनुमानित खर्च: कम से कम ₹{est['minimum']:,.0f}, "
                         f"सामान्य रूप से ₹{est['expected']:,.0f}, अधिकतम ₹{est['maximum']:,.0f}।")
            lines.append(f"{result['providers_compared']} प्रदाताओं की प्रकाशित कीमतों के आधार पर "
                         f"(भरोसा: {result['confidence']}).")
        else:
            lines.append(f"Indicative cost for {service['name']} in Bhopal: "
                         f"₹{est['minimum']:,.0f} to ₹{est['maximum']:,.0f}, typically around "
                         f"₹{est['expected']:,.0f}.")
            lines.append(f"Based on {result['providers_compared']} providers' published prices "
                         f"(confidence: {result['confidence']}).")
        for provider in providers[:4]:
            tag = ("official price list" if provider["source_type"] == "official_website"
                   else "third-party listing")
            lines.append(f"• {provider['provider_name']}: ₹{provider['price']:,.0f} ({tag}, "
                         f"verified {provider['last_verified_at']})")
        lines.append(("कीमत बदल सकती है — अंतिम राशि प्रदाता से पुष्टि करें।" if language == "hi"
                      else "Prices can change — confirm the final amount with the provider."))
        return "\n".join(lines)
    if providers:
        lines = [
            ("इस जाँच के लिए पर्याप्त सत्यापित डेटा नहीं है, इसलिए मैं कोई अनुमान नहीं बना रहा। "
             "उपलब्ध प्रकाशित कीमतें:" if language == "hi"
             else "There isn't enough attributable data to calculate a range, so I won't invent one. "
                  "The published prices I do have:")
        ]
        for provider in providers:
            lines.append(f"• {provider['provider_name']}: ₹{provider['price']:,.0f} "
                         f"({provider['verification_status'].replace('_', ' ')})")
        return "\n".join(lines)
    return ("इस सेवा की कीमत सार्वजनिक रूप से उपलब्ध नहीं है — प्रदाता से संपर्क करें।" if language == "hi"
            else "Price not publicly available for this service in our dataset - contact the provider.")


def _grounded_fallback(query: str, docs: list[dict], language: str) -> str:
    if not docs:
        if language == "hi":
            return ("मेरे पास इस सवाल के लिए सत्यापित जानकारी नहीं है, इसलिए मैं अनुमान नहीं लगाऊँगा। "
                    "कृपया योग्य डॉक्टर से सलाह लें या 108 पर कॉल करें अगर स्थिति गंभीर है।")
        return ("I don't have verified information about that, so I won't guess. Please consult a "
                "qualified doctor, or call 108 if the situation is serious.")
    parts = [doc["content"] for doc in docs[:2]]
    intro = ("PulseLine की सत्यापित जानकारी के आधार पर:" if language == "hi"
             else "Based on PulseLine's curated information:")
    body = "\n\n".join(parts)
    footer = ("\n\n(यह मार्गदर्शन है, निदान नहीं।)" if language == "hi" else MEDICINE_FOOTER)
    return f"{intro}\n\n{body}{footer}"


def chat(
    db: Session,
    *,
    user: User | None,
    message: str,
    language: str | None = None,
    conversation_id: str | None = None,
    regenerate: bool = False,
) -> dict:
    language = language or detect_language(message)
    normalized = message.lower()
    safety_flags: list[str] = []
    engine = "rules"

    if conversation_id:
        conversation = db.get(AIConversation, conversation_id)
        if conversation and (user is None or conversation.user_id in (None, user.id)):
            pass
        else:
            conversation = None
    else:
        conversation = None
    if conversation is None:
        conversation = AIConversation(user_id=user.id if user else None,
                                      title=message[:60] or "New conversation",
                                      language=language)
        db.add(conversation)
        db.flush()

    if regenerate and conversation_id:
        # Replace the last answer instead of appending a duplicate exchange.
        last_answer = db.scalar(
            select(AIMessage)
            .where(AIMessage.conversation_id == conversation.id, AIMessage.role == "assistant")
            .order_by(AIMessage.created_at.desc())
        )
        if last_answer is not None:
            db.delete(last_answer)
            db.flush()
    else:
        db.add(AIMessage(conversation_id=conversation.id, role="user", content=message, engine="user"))

    # 1. Emergency triage — deterministic, before anything else.
    if any(term in normalized for term in EMERGENCY_TERMS):
        answer = _emergency_answer(language)
        safety_flags.append("emergency_escalation")
        docs = [_load_kb_doc("emergency-guidance"), _load_kb_doc("hindi-emergency")]
        sources = [{"title": d["title"], "slug": d["slug"], "source_url": d["source_url"],
                    "source_note": d["source_note"]} for d in docs if d]
        engine = "emergency_rules"
        return _finalize(db, conversation, answer, sources, safety_flags, engine, language)

    # 2. Diagnosis / prescription refusal.
    if any(term in normalized for term in DIAGNOSIS_TERMS + PRESCRIPTION_TERMS):
        answer = _diagnosis_refusal(language)
        safety_flags.append("refused_diagnosis_or_prescription")
        specialty = recommendation_service.recommend_specialty(message, language=language)
        if specialty.get("specialties"):
            names = ", ".join(s["specialty"] for s in specialty["specialties"][:2])
            answer += ("\n\n" + ("संभावित विभाग: " if language == "hi" else "Possibly relevant departments: ")
                       + names + ".")
        return _finalize(db, conversation, answer, [], safety_flags, "rules", language)

    # 3. Pricing intent from the verified dataset.
    if any(term in normalized for term in PRICE_TERMS):
        result = _price_intent(db, message)
        if result:
            formatted = _format_price_answer(result, language)
            if formatted:
                sources = []
                for provider in result.get("providers", [])[:4]:
                    sources.append({"title": f"{provider['provider_name']} price",
                                    "source_url": provider["source_url"],
                                    "verification_status": provider["verification_status"],
                                    "last_verified_at": provider["last_verified_at"]})
                return _finalize(db, conversation, formatted + "\n\n" + result.get("disclaimer", ""),
                                 sources, ["pricing_from_verified_records"], "pricing_engine", language)

    # 4. RAG + model.
    retrieved = rag_service.retrieve(db, message, language=language if language == "hi" else "en", k=3)
    docs = retrieved["documents"]

    # Scope gate: a clearly non-health question with no strong document match is answered
    # with an honest "no verified information" instead of a loosely related document.
    in_scope = any(hint in normalized for hint in HEALTH_HINTS)
    strong_match = bool(docs) and docs[0]["score"] >= 0.25
    if not in_scope and not strong_match:
        answer = _grounded_fallback(message, [], language)
        return _finalize(db, conversation, answer, [], ["no_verified_context", "out_of_scope"],
                         "scope_guard", language)
    context = "\n\n".join(
        f"[{i+1}] {doc['title']} ({doc['category']})\n{doc['content']}" for i, doc in enumerate(docs)
    ) or "(No verified context matched this question.)"

    if gemini_service.is_configured():
        prompt = (
            f"User language: {language}\n"
            f"CONTEXT:\n{context}\n\n"
            f"USER QUESTION: {message}\n\n"
            "Answer only from the context. If the context is insufficient, say so plainly."
        )
        try:
            answer = gemini_service.generate_via_langchain(prompt, language=language)
            if answer:
                engine = f"langchain:gemini:{gemini_service.settings.gemini_model}"
            else:
                answer = gemini_service.generate(prompt, language=language)
                engine = f"gemini:{gemini_service.settings.gemini_model}"
            safety_flags.append("llm_grounded_answer")
        except UpstreamUnavailable:
            answer = _grounded_fallback(message, docs, language)
            engine = "grounded_kb_fallback"
            safety_flags.append("llm_unavailable_fallback")
    else:
        answer = _grounded_fallback(message, docs, language)
        engine = "grounded_kb_fallback"
        safety_flags.append("llm_not_configured")

    sources = [{"title": d["title"], "slug": d["slug"], "source_url": d["source_url"],
                "source_note": d["source_note"], "retriever": retrieved["retriever"],
                "score": d["score"]} for d in docs]
    if not docs:
        safety_flags.append("no_verified_context")
    return _finalize(db, conversation, answer, sources, safety_flags, engine, language)


def _finalize(db: Session, conversation: AIConversation, answer: str, sources: list[dict],
              flags: list[str], engine: str, language: str) -> dict:
    # Last line of defence: provider payloads are flattened to text before they are stored
    # or returned, so clients never receive a serialised content block.
    answer = gemini_service.coerce_text(answer)
    message = AIMessage(conversation_id=conversation.id, role="assistant", content=answer,
                        sources=sources, safety_flags=flags, engine=engine)
    db.add(message)
    conversation.language = language
    db.commit()
    return {
        "conversation_id": conversation.id,
        "message_id": message.id,
        "answer": answer,
        "sources": sources,
        "safety_flags": flags,
        "engine": engine,
        "language": language,
        "disclaimer": "PulseLine provides navigation and cost information, not medical advice, "
                      "diagnosis or prescriptions.",
    }


def conversation_history(db: Session, conversation_id: str, user: User) -> dict | None:
    conversation = db.get(AIConversation, conversation_id)
    if not conversation or conversation.user_id != user.id:
        return None
    messages = db.scalars(
        select(AIMessage).where(AIMessage.conversation_id == conversation_id).order_by(AIMessage.created_at)
    ).all()
    return {
        "conversation_id": conversation.id,
        "title": conversation.title,
        "language": conversation.language,
        "messages": [
            {"id": m.id, "role": m.role,
             "content": gemini_service.repair_legacy_text(m.content), "sources": m.sources,
             "safety_flags": m.safety_flags, "engine": m.engine,
             "created_at": m.created_at.isoformat() if m.created_at else None}
            for m in messages
        ],
    }


def list_conversations(db: Session, user: User, limit: int = 40) -> dict:
    """The signed-in user's conversations, most recently active first."""
    conversations = db.scalars(
        select(AIConversation)
        .where(AIConversation.user_id == user.id)
        .order_by(AIConversation.created_at.desc())
        .limit(limit)
    ).all()

    items = []
    for conversation in conversations:
        messages = db.scalars(
            select(AIMessage)
            .where(AIMessage.conversation_id == conversation.id)
            .order_by(AIMessage.created_at)
        ).all()
        last = messages[-1] if messages else None
        preview = ""
        if last is not None:
            preview = gemini_service.repair_legacy_text(last.content).strip().replace("\n", " ")[:120]
        items.append({
            "id": conversation.id,
            "title": conversation.title,
            "language": conversation.language,
            "message_count": len(messages),
            "preview": preview,
            "created_at": conversation.created_at.isoformat() if conversation.created_at else None,
            "updated_at": last.created_at.isoformat() if last and last.created_at else (
                conversation.created_at.isoformat() if conversation.created_at else None
            ),
        })
    items.sort(key=lambda item: item["updated_at"] or "", reverse=True)
    return {"conversations": items, "count": len(items)}


def delete_conversation(db: Session, user: User, conversation_id: str) -> bool:
    conversation = db.get(AIConversation, conversation_id)
    if not conversation or conversation.user_id != user.id:
        return False
    db.delete(conversation)
    db.commit()
    return True
