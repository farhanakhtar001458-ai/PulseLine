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
from app.services import (assistant_cost_service, gemini_service, rag_service,
                          recommendation_service, unified_rag_service)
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

APPOINTMENT_TERMS = [
    "appointment", "appointments", "book a slot", "booking", "slot", "mil sakti", "milegi",
    "mil sakta", "milenge", "अपॉइंटमेंट", "बुकिंग", "स्लॉट",
]

PRICE_CONTEXT_TERMS = [
    *PRICE_TERMS, "₹", "published price", "price list", "indicative", "kharcha",
]

LOCAL_PACKAGE_TERMS = [
    "hospital", "package", "surgery", "procedure", "treatment", "operation",
    "अस्पताल", "पैकेज", "सर्जरी", "ऑपरेशन", "इलाज",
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


def requested_language_switch(text: str) -> str | None:
    """An explicit "English mein" / "Hinglish mein" instruction overrides the stored language."""
    lowered = (text or "").lower()
    if re.search(r"\bhinglish\b", lowered):
        return "hinglish"
    if re.search(r"\benglish\b", lowered) and re.search(
        r"\b(in english|english (?:mein|me|mein bolo|me bolo)|explain in english)\b", lowered
    ):
        return "en"
    if re.search(r"\bhindi\b", lowered) and re.search(
        r"\b(in hindi|hindi (?:mein|me|mein bolo|me bolo))\b", lowered
    ):
        return "hi"
    if re.search(r"हिंदी में|हिन्दी में|हिंग्लिश में", text or ""):
        return "hinglish" if "हिंग्लिश" in (text or "") else "hi"
    return None


def _language_switch_query(original: str, history: list[dict]) -> str:
    """A bare "English mein explain karo" must re-answer the previous health question."""
    previous = [m["content"] for m in history if m["role"] == "user"
                and has_health_hint(m["content"])][-8:]
    return " ".join([*previous, original])


def _missing_price_answer(language: str) -> str:
    if language == "hi":
        return ("PulseLine के सत्यापित भोपाल मूल्य रिकॉर्ड में इस सटीक सेवा या पैकेज की प्रकाशित "
                "कीमत नहीं है, इसलिए मैं अनुमान नहीं लगा रहा। कृपया सेवा का सटीक नाम बताएँ या "
                "अस्पताल से लिखित कोटेशन माँगें।")
    if language == "hinglish":
        return ("PulseLine ke verified Bhopal price records me is exact service/package ki "
                "published price nahi hai, isliye main anuman nahi laga raha. Service ka exact "
                "naam batayein ya hospital se written quote maangein.")
    return ("PulseLine's verified Bhopal records do not contain a published price for that exact "
            "service or package, so I won't estimate one. Please share the exact service name or "
            "ask the provider for a written quotation.")


def _missing_reference_rate_answer(language: str) -> str:
    if language == "hi":
        return ("PulseLine के सरकारी संदर्भ-दर संग्रह में इस सटीक प्रक्रिया की दर नहीं मिली, "
                "इसलिए मैं कोई राशि नहीं बना रहा। कृपया प्रक्रिया का पूरा नाम या CGHS/PM-JAY "
                "कोड बताएँ, या अस्पताल से लिखित कोटेशन माँगें।")
    if language == "hinglish":
        return ("PulseLine ke government reference-rate collection me is exact procedure ki "
                "rate nahi mili, isliye main koi amount nahi bana raha. Procedure ka poora "
                "naam ya CGHS/PM-JAY code batayein, ya hospital se written quote maangein.")
    return ("I couldn't find that exact procedure in PulseLine's government reference-rate "
            "collection, so I won't invent an amount. Please share the full procedure name "
            "or CGHS/PM-JAY code, or ask the hospital for a written quotation.")


def _appointment_answer(language: str) -> str:
    if language == "hi":
        return ("PulseLine खुद अस्पताल की लाइव अपॉइंटमेंट बुक नहीं करता। व्यवहारिक तरीका: "
                "1) Bhopal provider directory या price list से centre चुनें। "
                "2) Centre के दिए फ़ोन नंबर पर कॉल करें या रिसेप्शन पर जाकर MRI का slot माँगें; "
                "डॉक्टर का prescription और ID साथ रखें। "
                "3) जो तारीख़ और समय मिले, उसे PulseLine → Appointments में save करें, ताकि reminder "
                "मिल सके। PulseLine real-time slot availability की गारंटी नहीं देता।")
    if language == "hinglish":
        return ("PulseLine khud hospital ki live appointment book nahi karta. Practical workflow: "
                "1) Bhopal provider directory ya price list se centre chunein. "
                "2) Centre ke published phone number par call karein ya reception par jaakar MRI ka "
                "slot maangein; doctor ka prescription aur ID saath rakhein. "
                "3) Jo date/time mile, use PulseLine → Appointments me save karein taaki reminder "
                "mil sake. PulseLine real-time slot availability guarantee nahi karta.")
    return ("PulseLine does not book live hospital slots itself. Practical workflow: "
            "1) Choose a centre from the Bhopal provider directory or price list. "
            "2) Call the centre's published phone number or visit reception to request an MRI slot; "
            "carry the doctor's prescription and ID. "
            "3) Save the date and time in PulseLine → Appointments so you get an in-app reminder. "
            "PulseLine cannot guarantee real-time slot availability.")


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


def _recent_history(db: Session, conversation_id: str, limit: int = 20) -> list[dict]:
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
    recent = [m["content"] for m in history[-8:]]
    had_price_context = any(any(term in text.lower() for term in PRICE_CONTEXT_TERMS) for text in recent)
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
    # The user may now say only "uska price". Search recent USER turns, not assistant prose:
    # an educational answer can mention an unrelated test (e.g. "kidney function test") and
    # hijack the service match.
    recent = [m["content"] for m in history[-10:] if m["role"] == "user"]
    return " ".join([message, *reversed(recent)])


def _cost_service_text(db: Session, message: str, history: list[dict]) -> str:
    """Which text names the service for a cost answer.

    The current message wins. Otherwise walk the recent user turns backwards and take the most
    recent one that both names a service and reads like a cost/care question — so
    "CT aur MRI me difference kya hai" cannot hijack a later "uska price batao".
    """
    if assistant_cost_service.match_service(db, message):
        return message
    for item in reversed(history[-10:]):
        if item.get("role") != "user":
            continue
        content = item.get("content") or ""
        if not assistant_cost_service.match_service(db, content):
            continue
        if (assistant_cost_service.has_price_words(content)
                or assistant_cost_service.has_care_words(content)):
            return content
    return message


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
        f"ATTRIBUTED LOCAL CONTEXT (government benchmarks, published prices, directory listings, curated documents):\n{context}\n\n"
        f"CURRENT USER QUESTION: {message}\n\n"
        "HOW TO ANSWER:\n"
        "- If the question asks for a Bhopal price, hospital, doctor, phone number or availability, "
        "use only the attributed context above. If it is not there, say that PulseLine's records "
        "do not cover it; never invent it.\n"
        "- Government reference rates are official CGHS/PM-JAY benchmarks, NOT a hospital's "
        "confirmed price or final bill. Say that explicitly and show the source/effective date.\n"
        "- Provider-published prices are published/listed prices, not quotations. Label the "
        "provider, verification status and last-verified date. Third-party listed prices are "
        "not provider-confirmed.\n"
        "- A hospital directory listing marked unverified is a directory entry, not a verified "
        "or priced provider. Never present it as one.\n"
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

    switch = requested_language_switch(message)
    effective_message = message
    if switch:
        language = switch
        safety_flags.append("language_switch")
        if not has_health_hint(message):
            effective_message = _language_switch_query(message, history)
    normalized = effective_message.lower()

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

    # 3. A clearly non-health request must stay blocked even inside a health conversation.
    #    Otherwise "price of a flight" can inherit an old MRI price topic.
    non_price_text = normalized
    for term in PRICE_TERMS:
        non_price_text = non_price_text.replace(term, " ")
    if any(term in normalized for term in NON_HEALTH_TERMS) and not has_health_hint(non_price_text):
        answer = _out_of_scope_answer(language)
        return _finalize(db, conversation, answer, [], ["no_verified_context", "out_of_scope"],
                         "scope_guard", language)

    # 3b. Government CGHS/PM-JAY questions use the unified medical-rate records and are
    #     labelled as benchmarks, never as a hospital's confirmed price. The deterministic
    #     path avoids letting a general model relabel a benchmark as a quotation.
    if any(term in normalized for term in unified_rag_service.GOVERNMENT_RATE_TERMS):
        reference_records: list[dict] = []
        try:
            with db.begin_nested():
                reference_records = unified_rag_service.reference_rates(
                    db, effective_message, limit=5
                )
        except Exception:
            safety_flags.append("retrieval_unavailable")
        if reference_records:
            answer = unified_rag_service.format_reference_rates(reference_records, language)
            sources = [{
                "title": record["title"], "source_url": record.get("source_url"),
                "verification_status": record.get("verification_status"),
                "effective_date": record.get("effective_date"),
                "record_id": record.get("record_id"),
                "record_type": record.get("record_type"),
                "retriever": record.get("retriever"),
            } for record in reference_records]
            return _finalize(
                db, conversation, answer, sources,
                [*safety_flags, "government_reference_rate", "not_a_hospital_quote",
                 "unified_retrieval", "pricing_from_verified_records"],
                "government_reference_rates", language,
            )
        # "CGHS hospital in Bhopal" is a directory question, not a missing rate. Only answer
        # with the missing-rate message when no hospital/provider lookup is intended.
        hospital_intent = any(term in normalized
                              for term in unified_rag_service.HOSPITAL_TERMS)
        price_intent = any(term in normalized for term in unified_rag_service.PRICE_TERMS)
        if not (hospital_intent and not price_intent):
            return _finalize(
                db, conversation, _missing_reference_rate_answer(language), [],
                [*safety_flags, "government_reference_rate", "no_verified_price",
                 "unified_retrieval"],
                "government_reference_rates", language,
            )

    # 4. Cost + directions for any city or state, straight from the database.
    #    Verified provider prices where they exist (Bhopal); otherwise the CGHS/PM-JAY schedule
    #    model, always labelled, with a Google Maps direction for every facility.
    asks_price = (any(term in normalized for term in PRICE_TERMS)
                  or assistant_cost_service.has_price_words(effective_message))
    price_followup = _is_price_followup(message, history)
    cost_answer = None
    cost_lookup_failed = False
    if asks_price or price_followup or assistant_cost_service.has_care_words(effective_message):
        service_text = _cost_service_text(db, effective_message, history)
        try:
            with db.begin_nested():
                cost_answer = assistant_cost_service.answer(
                    db,
                    message=effective_message,
                    service_text=service_text,
                    language=language,
                    history=history,
                    force=asks_price or price_followup,
                )
        except Exception:
            # A pricing/directory failure must not become a fabricated number or a 500.
            cost_answer = None
            cost_lookup_failed = True
            safety_flags.append("pricing_lookup_failed")
        if cost_answer:
            cost_flags = [*safety_flags, *cost_answer["flags"]]
            if price_followup and not asks_price:
                cost_flags.append("conversation_followup")
            return _finalize(
                db, conversation, cost_answer["answer"],
                [*cost_answer["sources"], *cost_answer["cards"]],
                cost_flags, cost_answer["engine"], language,
            )

    # 4b. Legacy Bhopal price lookup: still the fallback when the newer layer has no match.
    if (asks_price or price_followup) and not cost_lookup_failed:
        try:
            # A savepoint keeps the conversation/user inserts alive if only this lookup fails.
            with db.begin_nested():
                result = _price_intent(db, effective_message)
                if price_followup or not _match_service(effective_message):
                    historical = _price_intent(db, _price_query(effective_message, history))
                    if historical and (not result or result.get("status") != "ok"):
                        result = historical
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
                flags = [*safety_flags, "pricing_from_verified_records"]
                if price_followup and not asks_price:
                    flags.append("conversation_followup")
                return _finalize(db, conversation, formatted + "\n\n" + result.get("disclaimer", ""),
                                 sources, flags, "pricing_engine", language)
        if asks_price and any(term in normalized for term in LOCAL_PACKAGE_TERMS):
            # Unknown package/surgery: report the missing price instead of returning an
            # unrelated emergency or pricing-methodology article.
            return _finalize(db, conversation, _missing_price_answer(language), [],
                             [*safety_flags, "no_verified_price"], "pricing_engine", language)

    # 5. Appointment questions need the product's real workflow, not generic MRI preparation.
    if any(term in normalized for term in APPOINTMENT_TERMS):
        return _finalize(db, conversation, _appointment_answer(language), [],
                         [*safety_flags, "appointment_workflow", "no_live_booking"],
                         "appointment_guidance", language)

    # 6. RAG + model. Retrieval uses recent user turns for short follow-up questions.
    retrieval_query = effective_message
    if history and (len(re.findall(r"\S+", message)) <= 7 or price_followup):
        previous_user = [m["content"] for m in history if m["role"] == "user"][-2:]
        retrieval_query = " ".join([*previous_user, message])
    # Unified retrieval is the primary path for all five datasets. The legacy knowledge
    # retriever is still consulted for general education and as a fallback when the additive
    # index has not been built yet, so existing behaviour is preserved during deployment.
    try:
        record_types = unified_rag_service.infer_record_types(retrieval_query)
    except Exception:
        record_types = ["knowledge_document"]
    unified_result: dict = {"retriever": "unavailable", "documents": []}
    unified_error = False
    try:
        with db.begin_nested():
            unified_result = unified_rag_service.retrieve(
                db, retrieval_query, language=language,
                record_types=record_types, limit=8,
            )
    except Exception:
        unified_error = True

    retrieved: dict = {"retriever": unified_result.get("retriever", "unavailable"),
                       "documents": list(unified_result.get("documents") or [])}
    needs_legacy = (not retrieved["documents"]) or ("knowledge_document" in record_types)
    legacy_error = False
    if needs_legacy:
        try:
            with db.begin_nested():
                legacy = rag_service.retrieve(
                    db, retrieval_query, language=language if language == "hi" else "en", k=3
                )
            def keys(doc: dict) -> set:
                return {value for value in
                        (doc.get("record_id"), doc.get("slug"), doc.get("title"))
                        if value}

            existing_keys = set().union(*(keys(doc) for doc in retrieved["documents"])) \
                if retrieved["documents"] else set()
            for doc in legacy.get("documents", []):
                if not keys(doc) & existing_keys:
                    retrieved["documents"].append(doc)
                    existing_keys |= keys(doc)
            if not unified_result.get("documents"):
                retrieved["retriever"] = legacy.get("retriever", retrieved["retriever"])
        except Exception:
            legacy_error = True
    if (unified_error and legacy_error) or (not retrieved["documents"] and legacy_error):
        safety_flags.append("retrieval_unavailable")
    docs = retrieved["documents"]
    used_unified = any(doc.get("record_type") for doc in docs)
    if used_unified:
        safety_flags.append("unified_retrieval")
    doc_types = {doc.get("record_type") for doc in docs}
    if "medical_rate" in doc_types:
        safety_flags.append("government_reference_rate")
    if "provider_price" in doc_types:
        if any((doc.get("metadata") or {}).get("provider_published")
               for doc in docs if doc.get("record_type") == "provider_price"):
            safety_flags.append("published_provider_price")
        else:
            safety_flags.append("third_party_provider_price")
    if "hospital" in doc_types and any(
        (doc.get("verification_status") or "").startswith("unverified") for doc in docs
        if doc.get("record_type") == "hospital"
    ):
        safety_flags.append("unverified_directory_listing")

    # Scope gate: block clearly non-health requests, but never block a health follow-up just
    # because the current sentence is short. A matching hospital/rate/provider record is
    # itself in-scope even when its name contains no generic health keyword.
    in_scope = has_health_hint(normalized) or any(
        doc.get("record_type") in {"hospital", "medical_rate", "provider", "provider_price"}
        for doc in docs
    )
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
                    effective_message, language, context, history, voice_mode=voice_mode, retry=True
                )
                retry_answer, retry_engine = _ask_gemini(
                    retry_prompt, language, voice_mode=voice_mode
                )
                if retry_answer and not _looks_like_generic_refusal(retry_answer):
                    answer, engine = retry_answer, retry_engine
            if _looks_like_generic_refusal(answer):
                answer = _specialty_hint(effective_message, language)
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
                answer = _grounded_fallback(effective_message, docs, language, voice_mode=voice_mode)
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

    sources = []
    for doc in docs:
        source = {
            "title": doc.get("title"), "slug": doc.get("slug"),
            "source_url": doc.get("source_url"), "source_note": doc.get("source_note"),
            "retriever": doc.get("retriever") or retrieved["retriever"],
            "score": doc.get("score"),
        }
        for key in ("record_id", "record_type", "source_table", "verification_status",
                    "effective_date", "last_verified_at"):
            if doc.get(key) is not None:
                source[key] = doc[key]
        sources.append(source)
    if not docs:
        safety_flags.append("no_verified_context")
    return _finalize(db, conversation, answer, sources, safety_flags, engine, language)


def _split_cards(sources: list[dict]) -> tuple[list[dict], list[dict]]:
    """Separate facility cards from citation sources.

    Both live in the message's ``sources`` JSON column so a reloaded conversation keeps its
    directions; cards are marked with ``kind="facility"`` and split out on the way to a client.
    """
    plain: list[dict] = []
    cards: list[dict] = []
    for source in sources or []:
        if isinstance(source, dict) and source.get("kind") == "facility":
            cards.append(source)
        else:
            plain.append(source)
    return plain, cards


def _finalize(db: Session, conversation: AIConversation, answer: str, sources: list[dict],
              flags: list[str], engine: str, language: str) -> dict:
    # Last line of defence: provider payloads are flattened to text before they are stored
    # or returned, so clients never receive a serialised content block.
    answer = gemini_service.coerce_text(answer)
    deduped_flags = list(dict.fromkeys(flags))
    stored = list(sources or [])
    plain_sources, cards = _split_cards(stored)
    message = AIMessage(conversation_id=conversation.id, role="assistant", content=answer,
                        sources=stored, safety_flags=deduped_flags, engine=engine)
    db.add(message)
    conversation.language = language
    db.commit()
    return {
        "conversation_id": conversation.id,
        "message_id": message.id,
        "answer": answer,
        "sources": plain_sources,
        "cards": cards,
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
    rendered = []
    for m in messages:
        plain_sources, cards = _split_cards(m.sources or [])
        rendered.append({
            "id": m.id, "role": m.role,
            "content": gemini_service.repair_legacy_text(m.content),
            "sources": plain_sources, "cards": cards,
            "safety_flags": m.safety_flags, "engine": m.engine,
            "created_at": m.created_at.isoformat() if m.created_at else None,
        })
    return {
        "conversation_id": conversation.id,
        "title": conversation.title,
        "language": conversation.language,
        "messages": rendered,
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
