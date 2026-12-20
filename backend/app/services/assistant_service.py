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
    # services / navigation
    "health", "hospital", "clinic", "doctor", "physician", "specialist", "surgeon", "nurse",
    "test", "scan", "mri", "ct", "usg", "sonography", "x-ray", "xray", "blood", "lab",
    "pathology", "report", "symptom", "vaccine", "insurance", "cost", "price", "charge",
    "appointment", "emergency", "ambulance", "admit", "discharge", "second opinion",
    # symptoms and body
    "pain", "fever", "cough", "cold", "infection", "vomit", "nausea", "headache", "dizzy",
    "weakness", "fatigue", "rash", "itch", "swelling", "bleed", "breath", "diarrhea",
    "constipation", "burn", "injury", "fracture", "pregnan", "period", "menstru", "pcod",
    "diabetes", "sugar", "thyroid", "bp", "blood pressure", "cholesterol", "cancer",
    "surgery", "medicine", "tablet", "dose", "therapy", "diet", "sleep", "stress",
    "chest", "heart", "brain", "kidney", "liver", "lung", "bone", "joint", "stomach",
    "abdomen", "skin", "eye", "ear", "nose", "throat", "urine", "teeth", "dental",
    "vitamin", "haemoglobin", "hemoglobin", "cbc", "hba1c", "ecg", "echo", "biopsy",
    # Hinglish
    "dard", "bimari", "ilaj", "dawa", "dawai", "bukhar", "khansi", "sardi",
    "ulti", "chakkar", "kamzori", "thakan", "sujan", "khoon", "saans", "pet",
    "kamar", "ghutna", "gala", "aankh", "daant", "peshab", "sugar", "bp", "जांच",
    # Hindi (common roots / spellings)
    "जाँच", "जांच", "इलाज", "बीमारी", "बीमार", "अस्पताल", "डॉक्टर", "दवा", "दवाई",
    "दर्द", "रिपोर्ट", "टेस्ट", "खर्च", "स्वास्थ्य", "स्कैन", "बुखार", "खांसी", "खाँसी",
    "सर्दी", "उल्टी", "चक्कर", "कमजोरी", "थकान", "सूजन", "खून", "सांस", "साँस", "पेट",
    "सिर", "कमर", "घुटना", "गला", "आंख", "आँख", "दांत", "पेशाब", "शुगर", "थायराइड",
    "कैंसर", "ऑपरेशन", "सर्जरी", "टीका", "बीपी", "हीमोग्लोबिन", "रक्त", "जांच",
]

PRICE_TERMS = ["cost", "price", "charge", "rate", "kitna", "kitne", "kharcha", "kharch",
               "paisa", "fees", "fee", "₹", "rs", "rupees"]

FOLLOWUP_CUES = [
    "bhopal", "sasta", "sabse", "compare", "comparison", "kaun", "kahan", "aur", "usme",
    "uska", "iske", "iska", "yeh", "woh", "price", "cost", "kharcha", "rate", "kitna",
    "kitne", "mein", "wala", "wali", "dusra", "doosra", "option", "alternative",
    "बताओ", "कौन", "सस्ता", "सस्ती", "भोपाल", "में", "और", "इसका", "उसका", "कितना",
]
LOCAL_FACT_TERMS = [
    "bhopal", "hospital", "clinic", "diagnostic", "centre", "center", "doctor", "specialist",
    "price", "cost", "charge", "fee", "kharcha", "kitna", "address", "phone", "available",
    "availability", "appointment", "भोपाल", "अस्पताल", "डॉक्टर", "कीमत", "खर्च", "पता",
    "उपलब्ध", "अपॉइंटमेंट",
]
NON_HEALTH_TERMS = [
    "flight", "air ticket", "train ticket", "hotel booking", "book me a", "movie ticket",
    "cricket score", "share market", "mutual fund", "stock market", "write code",
    "python program", "recipe", "download song", "whatsapp", "instagram",
]
COMPARISON_TERMS = [
    "sasta", "sabse sasta", "cheapest", "lowest", "compare", "comparison", "kaun sasta",
    "कौन सस्ता", "सबसे सस्ता", "कम कीमत", "compare",
]

MEDICINE_FOOTER = ("\n\nThis is navigation guidance, not a diagnosis. Please consult a qualified "
                   "doctor for your own situation.")


def has_health_hint(text: str) -> bool:
    """Word-boundary match for short English abbreviations, substring for phrases."""
    lowered = (text or "").lower()
    for hint in HEALTH_HINTS:
        if len(hint) <= 3 and re.fullmatch(r"[a-z-]+", hint):
            if re.search(rf"\b{re.escape(hint)}\b", lowered):
                return True
        elif hint in lowered:
            return True
    return False


def detect_language(text: str) -> str:
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    hinglish_markers = [
        "kitna", "kya", "hai", "hain", "kaise", "kahan", "mujhe", "chahiye", "ka", "ki",
        "ke", "mein", "nahi", "karo", "batao", "bata", "dard", "sasta", "sabse",
        "kaun", "paas", "hoga", "hogi", "kare", "karu", "karun", "wala", "wali", "bhopal",
    ]
    words = re.findall(r"[a-zA-Z]+", text.lower())
    if any(w in hinglish_markers for w in words):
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


def _match_service(message: str) -> dict | None:
    catalog = json.loads((Path(DATA_DIR) / "seed" / "service_catalog.json").read_text())
    normalized = message.lower()
    best = None
    best_len = 0
    for service in catalog["services"]:
        for alias in [service["name"], *service["aliases"]]:
            if alias.lower() in normalized and len(alias) > best_len:
                best, best_len = service, len(alias)
    return best


def _price_intent(db: Session, message: str) -> dict | None:
    """Try to answer a cost question straight from the verified pricing engine."""
    best = _match_service(message)
    if not best:
        return None
    return estimate(db, {"service_key": best["key"], "city": "Bhopal"})


def _recent_history(db: Session, conversation_id: str, limit: int = 8) -> list[dict]:
    rows = db.scalars(
        select(AIMessage)
        .where(AIMessage.conversation_id == conversation_id)
        .order_by(AIMessage.created_at.desc())
        .limit(limit)
    ).all()
    return [{"role": row.role, "content": row.content} for row in reversed(rows)]


def _history_text(history: list[dict], limit: int = 6) -> str:
    if not history:
        return "(This is the first turn.)"
    lines = []
    for item in history[-limit:]:
        role = "User" if item["role"] == "user" else "PulseLine"
        content = re.sub(r"\s+", " ", item["content"]).strip()[:500]
        lines.append(f"{role}: {content}")
    return "\n".join(lines)


def _is_price_followup(message: str, history: list[dict]) -> bool:
    """A short refinement such as "Bhopal mein?" inherits the previous price topic."""
    if not history:
        return False
    normalized = message.lower()
    clinical_terms = [
        "fever", "bukhar", "dard", "pain", "cough", "khansi", "symptom", "infection",
        "dengue", "malaria", "typhoid", "diabetes", "sugar", "bp", "pregnan", "cancer",
        "बुखार", "दर्द", "खांसी", "संक्रमण", "डेंगू", "मलेरिया", "टाइफाइड", "शुगर", "कैंसर",
    ]
    if any(term in normalized for term in clinical_terms):
        return False
    previous_user = [m["content"] for m in history if m["role"] == "user"][-3:]
    had_price_context = any(any(term in text.lower() for term in PRICE_TERMS) for text in previous_user)
    if not had_price_context:
        return False
    word_count = len(re.findall(r"\S+", message))
    strong_cues = [
        "sasta", "sabse", "compare", "comparison", "kaun", "kitna", "kitne", "price", "cost",
        "kharcha", "rate", "bhopal", "सस्ता", "सबसे", "कौन", "कितना", "कीमत", "खर्च", "भोपाल",
    ]
    if word_count <= 3:
        return any(cue in normalized for cue in FOLLOWUP_CUES)
    return any(cue in normalized for cue in strong_cues)


def _price_query(message: str, history: list[dict]) -> str:
    if _match_service(message):
        return message
    previous = [m["content"] for m in history if m["role"] == "user"][-3:]
    return " ".join([message, *reversed(previous)])


def _format_price_answer(result: dict, language: str, *, comparison: bool = False) -> str:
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
        elif language == "hinglish":
            lines.append(f"{service['name']} ka Bhopal me indicative kharcha: kam se kam "
                         f"₹{est['minimum']:,.0f}, normally ₹{est['expected']:,.0f}, zyada se zyada "
                         f"₹{est['maximum']:,.0f}.")
            lines.append(f"Yeh {result['providers_compared']} providers ki published prices par "
                         f"based hai (confidence: {result['confidence']}).")
        else:
            lines.append(f"Indicative cost for {service['name']} in Bhopal: "
                         f"₹{est['minimum']:,.0f} to ₹{est['maximum']:,.0f}, typically around "
                         f"₹{est['expected']:,.0f}.")
            lines.append(f"Based on {result['providers_compared']} providers' published prices "
                         f"(confidence: {result['confidence']}).")
        if comparison and providers:
            cheapest = min(providers, key=lambda item: item["price"])
            if language == "hi":
                lines.append(f"सबसे सस्ता विकल्प: {cheapest['provider_name']} — "
                             f"₹{cheapest['price']:,.0f}.")
            elif language == "hinglish":
                lines.append(f"Sabse sasta option: {cheapest['provider_name']} — "
                             f"₹{cheapest['price']:,.0f}.")
            else:
                lines.append(f"Cheapest option: {cheapest['provider_name']} — "
                             f"₹{cheapest['price']:,.0f}.")
        for provider in providers[:4]:
            tag = ("official price list" if provider["source_type"] == "official_website"
                   else "third-party listing")
            lines.append(f"• {provider['provider_name']}: ₹{provider['price']:,.0f} ({tag}, "
                         f"verified {provider['last_verified_at']})")
        lines.append(("कीमत बदल सकती है — अंतिम राशि प्रदाता से पुष्टि करें।" if language == "hi"
                      else "Prices can change — confirm the final amount with the provider."))
        return "\n".join(lines)
    if providers:
        if language == "hi":
            lines = ["इस जाँच के लिए पर्याप्त सत्यापित डेटा नहीं है, इसलिए मैं कोई अनुमान नहीं "
                     "बना रहा। उपलब्ध प्रकाशित कीमतें:"]
        elif language == "hinglish":
            lines = ["Is test ke liye enough verified data nahi hai, isliye main range nahi bana "
                     "raha. Jo published prices hain:"]
        else:
            lines = ["There isn't enough attributable data to calculate a range, so I won't invent "
                     "one. The published prices I do have:"]
        for provider in providers:
            lines.append(f"• {provider['provider_name']}: ₹{provider['price']:,.0f} "
                         f"({provider['verification_status'].replace('_', ' ')})")
        return "\n".join(lines)
    if language == "hi":
        return "इस सेवा की कीमत सार्वजनिक रूप से उपलब्ध नहीं है — प्रदाता से संपर्क करें।"
    if language == "hinglish":
        return ("Is service ki price hamare verified records me publicly available nahi hai — "
                "provider se confirm karein.")
    return "Price not publicly available for this service in our dataset - contact the provider."


LANGUAGE_NAMES = {"hi": "Hindi (Devanagari)", "en": "English",
                  "hinglish": "Hinglish (natural Latin script)"}


def _missing_local_answer(language: str) -> str:
    if language == "hi":
        return ("मेरे सत्यापित भोपाल रिकॉर्ड में इस सवाल का खास जवाब नहीं मिला। मैं स्थानीय कीमत, "
                "डॉक्टर की उपलब्धता या आपके लिए निदान का अनुमान नहीं लगाऊँगा। लक्षण गंभीर हों तो "
                "योग्य डॉक्टर से मिलें या 108 पर कॉल करें।")
    if language == "hinglish":
        return ("Mere verified Bhopal records me is sawaal ka specific jawab nahi mila. Main local "
                "price, doctor availability ya aapke liye diagnosis ka anuman nahi lagaunga. "
                "Symptoms serious hain to qualified doctor se milein ya 108 par call karein.")
    return ("I couldn't find a specific answer in PulseLine's verified Bhopal records. I won't guess "
            "a local price, doctor availability or a diagnosis for you. If your symptoms are "
            "serious, please see a qualified doctor or call 108.")


def _provider_failure_answer(language: str, kind: str) -> str:
    if kind == "empty":
        hi = ("AI सेवा ने इस बार खाली जवाब दिया, इसलिए मैं कोई बात बना कर नहीं बताऊँगा। कृपया सवाल "
              "दोबारा भेजें या सीधे टेक्स्ट में पूछें।")
        en = ("The AI service returned an empty answer this time, so I won't make something up. "
              "Please try the question again.")
        hing = ("AI service ne is baar khaali jawab diya, isliye main kuch bana kar nahi bataunga. "
                "Sawaal dobara try karein.")
    else:
        hi = ("AI उत्तर सेवा (Gemini) से अभी जवाब नहीं आ पाया। यह आपके सवाल की गलती नहीं है — कृपया "
              "थोड़ी देर बाद दोबारा कोशिश करें। आपात स्थिति में 108/112 पर कॉल करें।")
        en = ("The AI answer service (Gemini) could not respond just now. This is not a problem "
              "with your question — please try again in a moment. In an emergency call 108/112.")
        hing = ("AI answer service (Gemini) se abhi jawab nahi aa paaya. Aapke sawaal ki galti nahi "
                "hai — thodi der baad dobara try karein. Emergency me 108/112 par call karein.")
    return {"hi": hi, "hinglish": hing}.get(language, en)


def _trim_for_voice(text: str, *, max_chars: int = 520) -> str:
    """Keep a speakable extract; never let a long knowledge-base page become a monologue."""
    sentences = re.split(r"(?<=[.!?।])\s+", text.strip())
    kept: list[str] = []
    for sentence in sentences:
        if not sentence:
            continue
        candidate = " ".join([*kept, sentence])
        if len(candidate) > max_chars and kept:
            break
        kept.append(sentence)
        if len(kept) >= 3:
            break
    trimmed = " ".join(kept) or text[:max_chars]
    return trimmed.rstrip()


def _grounded_fallback(query: str, docs: list[dict], language: str,
                       *, voice_mode: bool = False) -> str:
    if not docs:
        return _missing_local_answer(language)
    parts = [doc["content"] for doc in docs[:2]]
    intro = ("PulseLine की सत्यापित जानकारी के आधार पर:" if language == "hi"
             else "Based on PulseLine's curated information:")
    body = "\n\n".join(parts)
    if voice_mode:
        body = _trim_for_voice(body)
    footer = ("\n\n(यह मार्गदर्शन है, निदान नहीं।)" if language == "hi" else MEDICINE_FOOTER)
    return f"{intro}\n\n{body}{footer}"


def _looks_like_generic_refusal(answer: str) -> bool:
    text = (answer or "").strip().lower()
    if len(text) > 260:
        return False
    markers = [
        "सत्यापित जानकारी नहीं", "अनुमान नहीं लगाऊँगा", "मेरे पास इस सवाल के लिए",
        "don't have verified information", "do not have verified information",
        "i won't guess", "no verified information",
    ]
    return any(marker in text for marker in markers)


def _specialty_hint(message: str, language: str) -> str:
    specialty = recommendation_service.recommend_specialty(message, language=language)
    names = [item["specialty"] for item in specialty.get("specialties", [])[:2]]
    if not names:
        return _missing_local_answer(language)
    joined = ", ".join(names)
    if language == "hi":
        return (f"इस सवाल का स्थानीय सत्यापित जवाब मेरे रिकॉर्ड में नहीं है, लेकिन आप "
                f"{joined} विभाग से शुरुआत कर सकते हैं। यह निदान नहीं, सही विभाग चुनने में मदद है।")
    if language == "hinglish":
        return (f"Is sawaal ka local verified jawab mere records me nahi hai, lekin aap {joined} "
                f"department se shuru kar sakte hain. Yeh diagnosis nahi, sahi department chunne "
                f"me madad hai.")
    return (f"I don't have a verified local answer for that, but {joined} would be a reasonable "
            f"department to start with. This is navigation help, not a diagnosis.")


def _build_prompt(message: str, language: str, context: str, history: list[dict],
                  *, voice_mode: bool = False, retry: bool = False) -> str:
    history_block = _history_text(history)
    voice_rule = (
        "VOICE MODE: the answer will be spoken aloud. Use 2-4 short sentences (about 60 words), "
        "no markdown, no bullet lists, no headings. If a price range is needed, say it in one "
        "sentence.\n"
        if voice_mode else ""
    )
    retry_rule = (
        "Your previous reply was a generic refusal. Do not repeat it. If any reliable general "
        "health education applies, answer that part now and separately name the local detail that "
        "is not verified.\n"
        if retry else ""
    )
    return (
        f"Reply language: {LANGUAGE_NAMES.get(language, language)}\n\n"
        f"CONVERSATION SO FAR:\n{history_block}\n\n"
        f"VERIFIED LOCAL CONTEXT (prices, providers, curated documents):\n{context}\n\n"
        f"CURRENT USER QUESTION: {message}\n\n"
        "HOW TO ANSWER:\n"
        "- If the question asks for a Bhopal price, hospital, doctor, phone number or availability, "
        "use only the verified context above. If it is not there, say that PulseLine's verified "
        "local records do not cover it; never invent it.\n"
        "- If the question asks for general health understanding (what a condition/test is, "
        "preparation, symptoms, lifestyle, when to seek care), you MAY answer with established "
        "general medical education, clearly labelled as general guidance, not a diagnosis.\n"
        "- You may combine the two: give general education, then explicitly say which local "
        "detail is unverified (for example a current price or doctor availability).\n"
        "- Do not prescribe medicines or dosages and do not tell the user what disease they have.\n"
        "- Do not return a generic 'no verified information' refusal when general education can "
        "help. Only refuse when neither verified data nor reliable general guidance is available, "
        "and then name exactly what is missing.\n"
        f"{voice_rule}{retry_rule}"
    )


def _ask_gemini(prompt: str, language: str, *, voice_mode: bool = False) -> tuple[str, str]:
    max_tokens = 450 if voice_mode else 900
    try:
        answer = gemini_service.generate_via_langchain(
            prompt, language=language, max_tokens=max_tokens
        )
        if answer:
            return answer, f"langchain:gemini:{gemini_service.settings.gemini_model}"
    except UpstreamUnavailable:
        pass
    answer = gemini_service.generate(prompt, language=language, max_tokens=max_tokens)
    if not (answer or "").strip():
        raise UpstreamUnavailable("The language model returned an empty answer.")
    return answer, f"gemini:{gemini_service.settings.gemini_model}"


def _out_of_scope_answer(language: str) -> str:
    if language == "hi":
        return ("मैं PulseLine का healthcare navigator हूँ, इस गैर-स्वास्थ्य अनुरोध में मदद नहीं कर "
                "सकता। आप Bhopal के अस्पताल, जाँच की कीमत, रिपोर्ट या स्वास्थ्य जानकारी पूछ सकते हैं।")
    if language == "hinglish":
        return ("Main PulseLine ka healthcare navigator hoon, is non-health request me madad nahi "
                "kar sakta. Aap Bhopal ke hospital, test price, report ya health information poochh "
                "sakte hain.")
    return ("I'm PulseLine's healthcare navigator, so I can't help with that non-health request. "
            "I can help with Bhopal hospitals, verified test prices, reports or general health "
            "information.")


def chat(
    db: Session,
    *,
    user: User | None,
    message: str,
    language: str | None = None,
    conversation_id: str | None = None,
    regenerate: bool = False,
    voice_mode: bool = False,
) -> dict:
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
                                      language=language or detect_language(message))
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

    history = _recent_history(db, conversation.id)
    detected = detect_language(message)
    if language:
        resolved_language = language
    else:
        resolved_language = detected
        # A short follow-up inherits the conversation language instead of flipping to English.
        if detected == "en" and conversation.language and len(re.findall(r"\S+", message)) <= 3:
            resolved_language = conversation.language
    language = resolved_language
    normalized = message.lower()

    if not regenerate:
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

    # 3. Pricing intent from the verified dataset. Follow-ups such as "Bhopal mein?" or
    #    "sabse sasta kaun hai?" reuse the service mentioned in earlier turns.
    asks_price = any(term in normalized for term in PRICE_TERMS)
    price_followup = _is_price_followup(message, history)
    if asks_price or price_followup:
        try:
            # A savepoint keeps the conversation/user inserts alive if only this lookup fails.
            with db.begin_nested():
                result = _price_intent(db, message)
                if result is None and (price_followup or not _match_service(message)):
                    result = _price_intent(db, _price_query(message, history))
        except Exception:
            # A pricing-table/database failure must not turn into a fake estimate or a 500.
            result = None
            safety_flags.append("pricing_lookup_failed")
        if result:
            comparison = any(term in normalized for term in COMPARISON_TERMS)
            formatted = _format_price_answer(result, language, comparison=comparison)
            if formatted:
                sources = []
                for provider in result.get("providers", [])[:4]:
                    sources.append({"title": f"{provider['provider_name']} price",
                                    "source_url": provider["source_url"],
                                    "verification_status": provider["verification_status"],
                                    "last_verified_at": provider["last_verified_at"]})
                flags = ["pricing_from_verified_records"]
                if price_followup and not asks_price:
                    flags.append("conversation_followup")
                return _finalize(db, conversation, formatted + "\n\n" + result.get("disclaimer", ""),
                                 sources, flags, "pricing_engine", language)

    # 4. RAG + model. Retrieval uses recent user turns for short follow-up questions.
    retrieval_query = message
    if history and (len(re.findall(r"\S+", message)) <= 7 or price_followup):
        previous_user = [m["content"] for m in history if m["role"] == "user"][-2:]
        retrieval_query = " ".join([*previous_user, message])
    try:
        with db.begin_nested():
            retrieved = rag_service.retrieve(
                db, retrieval_query, language=language if language == "hi" else "en", k=3
            )
    except Exception:
        retrieved = {"retriever": "unavailable", "documents": []}
        safety_flags.append("retrieval_unavailable")
    docs = retrieved["documents"]

    # Scope gate: block clearly non-health requests, but never block a health follow-up just
    # because the current sentence is short.
    in_scope = has_health_hint(normalized)
    if not in_scope and history:
        in_scope = any(
            has_health_hint(item["content"]) for item in history[-4:] if item["role"] == "user"
        )
    strong_match = bool(docs) and docs[0]["score"] >= (0.18 if in_scope else 0.45)
    clearly_non_health = any(term in normalized for term in NON_HEALTH_TERMS)
    if (not in_scope and clearly_non_health) or (not in_scope and not strong_match):
        answer = _out_of_scope_answer(language)
        return _finalize(db, conversation, answer, [], ["no_verified_context", "out_of_scope"],
                         "scope_guard", language)

    context = "\n\n".join(
        f"[{i+1}] {doc['title']} ({doc['category']})\n{doc['content']}"
        for i, doc in enumerate(docs)
    ) or ("(No verified local records matched this question. PulseLine's local retrieval may be "
          "temporarily unavailable. General health education may still apply; do not invent local "
          "prices, providers, doctors or availability.)")

    if gemini_service.is_configured():
        prompt = _build_prompt(message, language, context, history, voice_mode=voice_mode)
        try:
            answer, engine = _ask_gemini(prompt, language, voice_mode=voice_mode)
            if _looks_like_generic_refusal(answer) and in_scope:
                retry_prompt = _build_prompt(
                    message, language, context, history, voice_mode=voice_mode, retry=True
                )
                retry_answer, retry_engine = _ask_gemini(
                    retry_prompt, language, voice_mode=voice_mode
                )
                if retry_answer and not _looks_like_generic_refusal(retry_answer):
                    answer, engine = retry_answer, retry_engine
            if _looks_like_generic_refusal(answer):
                answer = _specialty_hint(message, language)
                safety_flags.append("explicit_missing_local_data")
            else:
                asks_local = any(term in normalized for term in LOCAL_FACT_TERMS)
                if docs:
                    safety_flags.append("llm_grounded_answer")
                if not asks_local or not docs:
                    safety_flags.append("general_medical_education")
                if not docs:
                    safety_flags.append("no_verified_local_records")
        except UpstreamUnavailable as exc:
            reason = str(exc).lower()
            kind = "empty" if ("empty" in reason or "no answer" in reason) else "unavailable"
            if docs:
                answer = _grounded_fallback(message, docs, language, voice_mode=voice_mode)
                engine = "grounded_kb_fallback"
                safety_flags.append("llm_unavailable_fallback")
            else:
                answer = _provider_failure_answer(language, kind)
                engine = "provider_error"
                safety_flags.append("llm_empty_response" if kind == "empty" else "llm_unavailable_fallback")
    else:
        answer = _grounded_fallback(message, docs, language, voice_mode=voice_mode)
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
    deduped_flags = list(dict.fromkeys(flags))
    message = AIMessage(conversation_id=conversation.id, role="assistant", content=answer,
                        sources=sources, safety_flags=deduped_flags, engine=engine)
    db.add(message)
    conversation.language = language
    db.commit()
    return {
        "conversation_id": conversation.id,
        "message_id": message.id,
        "answer": answer,
        "sources": sources,
        "safety_flags": deduped_flags,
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
