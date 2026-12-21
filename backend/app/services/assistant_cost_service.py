"""Cost + directions answers for the assistant, computed from the database.

The assistant used to answer cost questions for Bhopal only, and only when the sentence
happened to contain a price word. Anything else ("MRI karwana hai", "Indore me MRI kitna",
"kahan se karwau") fell through to general education text — no amount, no facility, no map.

This module answers those questions deterministically, using only what the databases hold:

* **Verified provider price records** (Bhopal, 74 records) -> real published amounts, each
  with its provider, source URL and verification date.
* **The CGHS/PM-JAY schedule model** (every city / state) -> a labelled *modelled estimate*
  from ``modelled_pricing_service`` (schedule x city tier x facility type, +/-18%).
* **The national hospital directory** -> facility names, phones and a Google Maps
  directions link built from the record's own coordinates or address.

Nothing is invented: if there is no schedule row and no published price, the answer says so
and still lists facilities with directions.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import DATA_DIR
from app.models import Hospital, Provider, Service
from app.services import modelled_pricing_service
from app.services.pricing_service import estimate as pricing_estimate

MIN_ALIAS_LEN = 4

PRICE_TERMS = [
    "cost", "price", "charge", "rate", "kitna", "kitne", "kharcha", "kharch", "paisa", "fees",
    "fee", "kimat", "keemat", "₹", "rupees", "budget", "expense",
    "कीमत", "कितना", "खर्च", "किराया", "रुपये", "फीस",
]

# "MRI me kitna time lagta hai" is a duration question, not a price question.
DURATION_TERMS = [
    "time", "kitna time", "kitne time", "duration", "kab tak", "how long", "how many minutes",
    "minutes", "hours", "ghanta", "ghante", "der", "wait", "waiting",
    "समय", "कितना समय", "कितने मिनट", "घंटे", "देरी",
]

COMPARISON_TERMS = [
    "sasta", "sabse sasta", "cheapest", "lowest", "compare", "comparison", "kaun sasta",
    "कौन सस्ता", "सबसे सस्ता", "कम कीमत",
]

# Words that mean "where do I go / how do I get there", not "explain this test".
CARE_TERMS = [
    "kahan", "kaha", "kahaan", "where", "which hospital", "which centre", "which center",
    "kaunsa hospital", "kaun sa hospital", "kaunse hospital", "kaunsi lab", "kaun si lab",
    "directions", "direction", "address", "pata", "map", "location", "near", "nearest",
    "paas", "aas paas", "distance", "karwana", "karwau", "karwana hai", "karwane", "karana",
    "admit", "book", "hospital", "hospitals", "clinic", "centre", "center", "diagnostic",
    "lab", "dikhana", "dikhwana", "consult",
    "कहां", "कहाँ", "कौन सा", "कौनसा", "अस्पताल", "पता", "दिशा", "नक्शा", "करवाना", "करवाने",
    "नज़दीक", "नजदीक", "पास", "जांच कहां",
]

# City spellings the directory itself does not contain, plus common Hindi forms.
CITY_ALIASES = {
    "bangalore": "Bengaluru Urban",
    "bengaluru": "Bengaluru Urban",
    "bombay": "Mumbai",
    "new delhi": "New Delhi",
    "delhi": "New Delhi",
    "gurgaon": "Gurugram",
    "trivandrum": "Thiruvananthapuram",
    "mysore": "Mysuru",
    "cochin": "Kochi",
    "ernakulam": "Kochi",
    "calcutta": "Kolkata",
    "madras": "Chennai",
    "banaras": "Varanasi",
    "benaras": "Varanasi",
    "prayagraj": "Allahabad",
    "भोपाल": "Bhopal",
    "इंदौर": "Indore",
    "जबलपुर": "Jabalpur",
    "ग्वालियर": "Gwalior",
    "उज्जैन": "Ujjain",
    "दिल्ली": "New Delhi",
    "मुंबई": "Mumbai",
    "मुम्बई": "Mumbai",
    "जयपुर": "Jaipur",
    "लखनऊ": "Lucknow",
    "पटना": "Patna",
    "कोच्चि": "Kochi",
    "चेन्नई": "Chennai",
    "कोलकाता": "Kolkata",
    "हैदराबाद": "Hyderabad",
    "बेंगलुरु": "Bengaluru Urban",
    "अहमदाबाद": "Ahmedabad",
    "पुणे": "Pune",
    "नागपुर": "Nagpur",
    "रायपुर": "Raipur",
    "वाराणसी": "Varanasi",
}

CATEGORY_ALIASES = {
    "MRI": ["mri", "magnetic resonance", "एमआरआई", "एम.आर.आई"],
    "CT": ["ct scan", "ct", "computed tomography", "सीटी स्कैन", "सीटी"],
    "USG": ["usg", "ultrasound", "sonography", "ultrasonography", "सोनोग्राफी", "अल्ट्रासाउंड"],
    "XRAY": ["x-ray", "xray", "x ray", "एक्स-रे", "एक्स रे"],
    "PATHOLOGY": ["blood test", "lab test", "pathology", "खून की जांच", "ब्लड टेस्ट"],
    "CARDIAC": ["ecg", "echo test", "2d echo", "tmt", "ईसीजी"],
    "PROCEDURE": [],
}

# The protocol we quote when the user names only a category ("MRI" -> MRI brain plain).
PREFERRED_PROTOCOL = {
    "MRI": "mri_brain_plain",
    "CT": "ct_brain_plain",
    "USG": "usg_whole_abdomen",
    "XRAY": "xray_chest_pa",
    "PATHOLOGY": "lab_cbc",
    "CARDIAC": "ecg",
}

NOT_A_QUOTE = {
    "en": "Modelled estimate — not a published price.",
    "hi": "यह मॉडल अनुमान है — प्रकाशित कीमत नहीं।",
    "hinglish": "Yeh modelled estimate hai — published price nahi.",
}


@dataclass
class Place:
    city: str | None
    state: str | None
    label: str
    explicit: bool


@dataclass
class ServiceMatch:
    service: dict
    aliases: tuple[str, ...]
    kind: str  # "exact" | "category"


def _norm(text: str) -> str:
    text = text.lower().replace("‑", "-").replace("–", "-")
    text = re.sub(r"[^\w\u0900-\u097F]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _hit(needle: str, haystack: str) -> bool:
    needle = _norm(needle)
    if not needle:
        return False
    if len(needle) < 5:
        return re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", haystack) is not None
    return needle in haystack


def has_price_words(message: str) -> bool:
    text = _norm(message)
    return any(_hit(term, text) for term in PRICE_TERMS)


def has_care_words(message: str) -> bool:
    text = _norm(message)
    return any(_hit(term, text) for term in CARE_TERMS)


def asks_duration(message: str) -> bool:
    text = _norm(message)
    return any(_hit(term, text) for term in DURATION_TERMS)


def wants_comparison(message: str) -> bool:
    text = _norm(message)
    return any(_hit(term, text) for term in COMPARISON_TERMS)


# --------------------------------------------------------------------------- places
def _city_index(db: Session) -> dict[str, tuple[str | None, str, int]]:
    """lower-city -> (state, display city, listing count), biggest listing count wins."""
    rows = db.execute(
        select(Hospital.city, Hospital.state, func.count())
        .group_by(Hospital.city, Hospital.state)
        .order_by(func.count().desc())
    ).all()
    out: dict[str, tuple[str | None, str, int]] = {}
    for city, state, count in rows:
        if not city:
            continue
        key = city.strip().lower()
        if key not in out:
            out[key] = (state, city.strip(), int(count))
    return out


def _state_index(db: Session) -> dict[str, tuple[str, int]]:
    rows = db.execute(
        select(Hospital.state, func.count()).group_by(Hospital.state).order_by(func.count().desc())
    ).all()
    return {state.strip().lower(): (state.strip(), int(count)) for state, count in rows if state}


def _locality_index(db: Session) -> dict[str, tuple[str, str | None]]:
    """Provider localities (e.g. "Saket Nagar") -> (city, state)."""
    rows = db.execute(
        select(Provider.locality, Provider.city, Provider.state, func.count())
        .where(Provider.locality.is_not(None))
        .group_by(Provider.locality, Provider.city, Provider.state)
    ).all()
    out: dict[str, tuple[str, str | None]] = {}
    for locality, city, state, _count in rows:
        if locality:
            out.setdefault(locality.strip().lower(), (city or "Bhopal", state))
    return out


# "Indore me", "Bhopal mein", "in Indore" — a capitalised place the indexes did not match.
_NAMED_PLACE = re.compile(
    r"\b(?:in|at)\s+([A-Z][A-Za-z]{2,})|\b([A-Z][A-Za-z]{2,})\s+(?:me|mein|में)\b"
)


def _named_place(message: str) -> str | None:
    match = _NAMED_PLACE.search(message)
    if not match:
        return None
    name = match.group(1) or match.group(2)
    # Sentence-start words and service words are not places.
    if not name or _norm(name) in _NON_PLACE_WORDS:
        return None
    return name


_NON_PLACE_WORDS = {
    "what", "which", "where", "when", "how", "does", "cost", "price", "rate", "mri", "ct",
    "scan", "blood", "test", "report", "sir", "madam", "please", "pulseline",
}


def resolve_place(db: Session, message: str) -> Place:
    text = _norm(message)
    best: tuple[int, Place] | None = None

    def consider(length: int, place: Place) -> None:
        nonlocal best
        if best is None or length > best[0]:
            best = (length, place)

    for alias, city in CITY_ALIASES.items():
        if _hit(alias, text):
            consider(len(_norm(alias)), Place(city=city, state=None, label=city, explicit=True))

    for key, (state, city, _count) in _city_index(db).items():
        if len(key) >= MIN_ALIAS_LEN and _hit(key, text):
            consider(len(key), Place(city=city, state=state, label=city, explicit=True))

    for key, (city, state) in _locality_index(db).items():
        if len(key) >= 5 and _hit(key, text):
            consider(len(key), Place(city=city, state=state, label=f"{city}", explicit=True))

    for key, (state, _count) in _state_index(db).items():
        if len(key) >= MIN_ALIAS_LEN and _hit(key, text):
            consider(len(key), Place(city=None, state=state, label=state, explicit=True))

    if best is not None:
        place = best[1]
        if place.state is None and place.city:
            place.state = _city_index(db).get(place.city.lower(), (None, place.city, 0))[0]
        return place

    # A named place we could not resolve must not inherit the Bhopal default: answering an
    # Indore question with Bhopal prices would be a fabricated location. "Indore me ..." /
    # "... in Indore" is treated as that place, and the answer says what is missing.
    named = _named_place(message)
    if named:
        return Place(city=named, state=None, label=named, explicit=True)

    return Place(
        city="Bhopal",
        state="Madhya Pradesh",
        label="Bhopal",
        explicit=False,
    )


# --------------------------------------------------------------------------- services
_CATALOG_CACHE: dict[str, tuple[str, ...]] | None = None


def _catalog_aliases() -> dict[str, tuple[str, ...]]:
    global _CATALOG_CACHE
    if _CATALOG_CACHE is None:
        path = Path(DATA_DIR) / "seed" / "service_catalog.json"
        data = json.loads(path.read_text())
        out: dict[str, tuple[str, ...]] = {}
        for item in data["services"]:
            aliases = {item["name"], item["key"].replace("_", " ")}
            aliases |= set(item.get("aliases") or [])
            aliases |= {f"{item['name']} {item.get('protocol', '')}".strip()}
            out[item["key"]] = tuple(sorted({a.strip() for a in aliases if a.strip()}))
        _CATALOG_CACHE = out
    return _CATALOG_CACHE


def _service_dict(service: Service) -> dict:
    return {
        "id": service.id,
        "key": service.key,
        "category": service.category,
        "name": service.name,
        "body_part": service.body_part,
        "protocol": service.protocol,
        "contrast": service.contrast,
        "department": service.department,
    }


def match_service(db: Session, message: str) -> ServiceMatch | None:
    text = _norm(message)
    aliases_by_key = _catalog_aliases()
    best: tuple[int, str, str] | None = None

    for service in db.scalars(select(Service)).all():
        for alias in aliases_by_key.get(service.key, (service.name,)):
            if len(alias) < MIN_ALIAS_LEN:
                continue
            if _hit(alias, text) and (best is None or len(alias) > best[0]):
                best = (len(alias), service.key, alias)

    if best is not None:
        service = db.scalar(select(Service).where(Service.key == best[1]))
        if service is not None:
            return ServiceMatch(
                service=_service_dict(service),
                aliases=(best[2],),
                kind="exact",
            )

    # Category only ("MRI", "CT scan", "blood test"): quote the base protocol and say so.
    for category, aliases in CATEGORY_ALIASES.items():
        for alias in aliases:
            if not _hit(alias, text):
                continue
            preferred_key = PREFERRED_PROTOCOL.get(category)
            service = (
                db.scalar(select(Service).where(Service.key == preferred_key))
                if preferred_key
                else None
            )
            if service is None:
                service = db.scalar(
                    select(Service).where(Service.category == category).order_by(Service.name)
                )
            if service is not None:
                return ServiceMatch(
                    service=_service_dict(service),
                    aliases=(alias,),
                    kind="category",
                )
    return None


# --------------------------------------------------------------------------- helpers
def _maps_url(name: str | None, city: str | None, state: str | None,
              lat: float | None, lon: float | None) -> str:
    if lat is not None and lon is not None:
        return f"https://www.google.com/maps/dir/?api=1&destination={lat},{lon}"
    query = " ".join(part for part in (name, city, state) if part)
    return f"https://www.google.com/maps/search/?api=1&query={quote_plus(query)}"


def _mask_phone(phone: str | None) -> str | None:
    return phone.strip() if phone else None


def _money(value: float | None) -> str:
    if value is None:
        return "—"
    return f"₹{value:,.0f}"


def _directory_facilities(db: Session, city: str | None, state: str | None,
                          limit: int = 5) -> list[dict]:
    """Facilities in a place, with directions — used when no amount can be calculated."""
    conditions = []
    if city:
        conditions.append(func.lower(Hospital.city) == city.strip().lower())
    elif state:
        conditions.append(func.lower(Hospital.state) == state.strip().lower())
    if not conditions:
        return []
    rows = db.scalars(
        select(Hospital).where(*conditions).order_by(Hospital.name).limit(limit)
    ).all()
    return [
        {
            "name": row.name,
            "city": row.city,
            "state": row.state,
            "phone": _mask_phone(row.phone),
            "directions_url": _maps_url(row.name, row.city, row.state, row.lat, row.lon),
            "source_url": row.source_url,
        }
        for row in rows
    ]


def _sentence(language: str, *, en: str, hi: str, hinglish: str) -> str:
    return hi if language == "hi" else hinglish if language == "hinglish" else en


# --------------------------------------------------------------------------- answer
def answer(
    db: Session,
    *,
    message: str,
    language: str = "en",
    service_text: str | None = None,
    history: list[dict] | None = None,
    force: bool = False,
    limit: int = 20,
) -> dict | None:
    """Answer a cost / "where do I go" question, or return None to let RAG answer.

    ``service_text`` lets a short follow-up ("Bhopal mein?") inherit the service from the
    previous user turns while the place is still read from the current message.
    """
    place = resolve_place(db, message)
    match = match_service(db, service_text or message) or match_service(db, message)
    if match is None:
        return None

    wants_money = has_price_words(message) or has_price_words(service_text or "")
    wants_care = has_care_words(message)
    if asks_duration(message):
        # "kitna time lagta hai" is not a cost question.
        wants_money = False
        if not (wants_care or place.explicit):
            return None
    if not (force or wants_money or wants_care or place.explicit):
        # Pure education ("what is an MRI", "how do I prepare") stays with RAG.
        return None

    service = match.service
    service_row = db.get(Service, service["id"])
    if service_row is None:
        return None

    verified = None
    if (place.city or "").lower() == "bhopal":
        verified = pricing_estimate(db, {"service_key": service["key"], "city": "Bhopal"})

    if verified and verified.get("status") == "ok" and verified.get("estimate"):
        return _verified_answer(db, verified, place, language, match, limit, message)
    return _modelled_answer(db, service_row, place, language, match, limit, verified, message)


# Chat text lists this many providers before deferring to the cards; the cards themselves are
# never truncated below the number of providers on record.
TEXT_BULLET_LIMIT = 6


def _facility_card(entry: dict, *, label: str, badge: str) -> dict:
    return {"kind": "facility", "label": label, "badge": badge, **entry}


def _other_bhopal_providers(db: Session, place: Place, priced_names: set[str],
                            limit: int = 12) -> list[Provider]:
    """Directory providers in the same city that carry no published price for this test.

    The price answer must still name every provider the directory holds for that city — a
    facility without a rate is listed with "price not published" instead of being dropped.
    """
    if not place.city:
        return []
    rows = db.scalars(
        select(Provider)
        .where(func.lower(Provider.city) == place.city.strip().lower())
        .order_by(Provider.name)
    ).all()
    extras = [row for row in rows if _norm_name(row.name) not in priced_names]
    return extras[:limit]


def _norm_name(name: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip()


def _verified_answer(db: Session, result: dict, place: Place, language: str, match: ServiceMatch,
                     limit: int, message: str) -> dict:
    service = result["service"]
    estimate = result["estimate"]
    # Every attributable Bhopal price on record for this exact protocol — the cards are the
    # answer for "kahan se karwau", so they must not stop at an arbitrary first four.
    prices = result.get("providers", [])[:limit]
    cheapest = prices[0] if prices else None  # pricing_service sorts cheapest-first

    head = _sentence(
        language,
        en=f"{service['name']} in {place.label} — verified provider prices",
        hi=f"{place.label} में {service['name']} — प्रदाताओं की सत्यापित कीमतें",
        hinglish=f"{place.label} me {service['name']} — providers ki verified prices",
    )
    range_line = _sentence(
        language,
        en=(f"₹{estimate['minimum']:,.0f} to ₹{estimate['maximum']:,.0f}, "
            f"typically ₹{estimate['expected']:,.0f}"),
        hi=(f"₹{estimate['minimum']:,.0f} से ₹{estimate['maximum']:,.0f}, "
            f"आम तौर पर ₹{estimate['expected']:,.0f}"),
        hinglish=(f"₹{estimate['minimum']:,.0f} se ₹{estimate['maximum']:,.0f}, "
                  f"normally ₹{estimate['expected']:,.0f}"),
    )
    basis = _sentence(
        language,
        en=f"Based on {result.get('providers_compared', len(prices))} providers' published prices "
           f"(confidence: {result.get('confidence')}).",
        hi=f"{result.get('providers_compared', len(prices))} प्रदाताओं की प्रकाशित कीमतों पर आधारित "
           f"(भरोसा: {result.get('confidence')}).",
        hinglish=f"{result.get('providers_compared', len(prices))} providers ki published prices par "
                 f"based (confidence: {result.get('confidence')}).",
    )

    lines = [head]
    if cheapest:
        lines.append(_sentence(
            language,
            en=f"Lowest published price: {_money(cheapest['price'])} at {cheapest['provider_name']}.",
            hi=f"सबसे सस्ता प्रकाशित रेट: {_money(cheapest['price'])} — {cheapest['provider_name']}।",
            hinglish=f"Sabse sasta published price: {_money(cheapest['price'])} — {cheapest['provider_name']}.",
        ))
    lines += [range_line, basis, ""]
    cards: list[dict] = []
    lines.append(_sentence(
        language,
        en=f"Facilities and directions ({len(prices)} providers on record):",
        hi=f"सुविधाएँ और दिशाएँ ({len(prices)} प्रदाता रिकॉर्ड में):",
        hinglish=f"Facilities aur directions ({len(prices)} providers record me):",
    ))
    for index, item in enumerate(prices):
        directions = _maps_url(item["provider_name"], place.city, place.state,
                               item.get("lat"), item.get("lon"))
        if index < TEXT_BULLET_LIMIT:
            # The chat text stays readable; every provider still gets a card below.
            bits = [f"{item['provider_name']} — {_money(item['price'])}"]
            where = ", ".join(filter(None, [item.get("locality"), place.city]))
            if where:
                bits.append(where)
            if item.get("phone"):
                bits.append(item["phone"])
            lines.append("• " + " · ".join(bits))
        cards.append(_facility_card({
            "name": item["provider_name"],
            "city": place.city,
            "state": place.state,
            "locality": item.get("locality"),
            "amount_min": item["price"],
            "amount_max": item["price"],
            "amount_point": item["price"],
            "amount_text": _money(item["price"]),
            "price_nature": "verified_price",
            "is_lowest": index == 0,
            "badge": _sentence(language, en="published price", hi="प्रकाशित कीमत",
                               hinglish="published price"),
            "phone": _mask_phone(item.get("phone")),
            "directions_url": directions,
            "source_url": item.get("source_url"),
        }, label=f"{item['provider_name']}, {place.label}", badge="verified_price"))

    if len(prices) > TEXT_BULLET_LIMIT:
        more = len(prices) - TEXT_BULLET_LIMIT
        lines.append(_sentence(
            language,
            en=f"…and {more} more provider{'s' if more != 1 else ''} — every one is listed below with its price and directions.",
            hi=f"…और {more} प्रदाता — नीचे हर एक की कीमत और दिशा दी गई है।",
            hinglish=f"…aur {more} providers — neeche har ek ki price aur directions di hui hain.",
        ))

    extras = _other_bhopal_providers(
        db, place, {_norm_name(item["provider_name"]) for item in prices}
    )
    if extras:
        lines.append("")
        lines.append(_sentence(
            language,
            en=(f"Also listed in {place.label} — no published price for this test, call to confirm:"),
            hi=(f"{place.label} में भी सूचीबद्ध — इस जाँच का प्रकाशित रेट नहीं है, पुष्टि के लिए कॉल करें:"),
            hinglish=(f"{place.label} me bhi listed — is test ka published rate nahi hai, confirm karne ke liye call karein:"),
        ))
        for extra in extras[:TEXT_BULLET_LIMIT]:
            bits = [extra.name]
            if extra.locality:
                bits.append(extra.locality)
            if extra.phone:
                bits.append(extra.phone)
            lines.append("• " + " · ".join(bits))
        if len(extras) > TEXT_BULLET_LIMIT:
            more_extra = len(extras) - TEXT_BULLET_LIMIT
            lines.append(_sentence(
                language,
                en=f"…and {more_extra} more — all listed below with directions.",
                hi=f"…और {more_extra} — नीचे सभी दिशाओं के साथ।",
                hinglish=f"…aur {more_extra} — neeche sab directions ke saath.",
            ))
        for extra in extras:
            lines_directions = _maps_url(extra.name, extra.city, extra.state, extra.lat, extra.lon)
            cards.append(_facility_card({
                "name": extra.name,
                "city": extra.city,
                "state": extra.state,
                "locality": extra.locality,
                "amount_min": None,
                "amount_max": None,
                "amount_point": None,
                "amount_text": None,
                "price_nature": "no_price_data",
                "is_lowest": False,
                "badge": _sentence(language, en="price not published", hi="कीमत प्रकाशित नहीं",
                                   hinglish="price not published"),
                "phone": _mask_phone(extra.phone),
                "directions_url": lines_directions,
                "source_url": extra.source_url,
            }, label=f"{extra.name}, {place.label}", badge="no_price_data"))

    note = _sentence(
        language,
        en="These are published list prices — ask the centre whether contrast, reporting and "
           "films are included, and confirm the final bill.",
        hi="ये प्रकाशित सूची कीमतें हैं — केंद्र से पूछें कि कंट्रास्ट, रिपोर्टिंग और फिल्में "
           "शामिल हैं या नहीं, और अंतिम बिल की पुष्टि करें।",
        hinglish="Yeh published list prices hain — centre se poochhein ki contrast, reporting aur "
                 "films include hain ya nahi, aur final bill confirm karein.",
    )
    lines += ["", note]

    # One source per provider, with the amount it supports — "verified sources" must show the
    # same complete set the cards do, not a sample of four.
    sources = [
        {
            "title": f"{item['provider_name']} — {_money(item['price'])}",
            "source_url": item["source_url"],
            "verification_status": item["verification_status"],
            "last_verified_at": item["last_verified_at"],
            "amount": item["price"],
            "price_nature": "verified_price",
        }
        for item in prices
    ]
    summary = {
        "label": "verified",
        "minimum": estimate["minimum"],
        "expected": estimate["expected"],
        "maximum": estimate["maximum"],
        "method": "published provider prices",
        "service": service,
        "place": {"city": place.city, "state": place.state, "label": place.label},
        "providers": len(prices),
        "directory_providers": len(extras),
        "lowest": (
            {"provider": cheapest["provider_name"], "amount": cheapest["price"],
             "source_url": cheapest.get("source_url")}
            if cheapest else None
        ),
    }
    return {
        "answer": "\n".join(lines),
        "sources": sources,
        "cards": cards,
        "summary": summary,
        "engine": "pricing_engine",
        "flags": ["cost_engine", "pricing_from_verified_records", "directions_from_directory"],
    }


def _modelled_answer(db: Session, service: Service, place: Place, language: str,
                     match: ServiceMatch, limit: int, verified: dict | None,
                     message: str) -> dict:
    modelled = modelled_pricing_service.estimate(
        db, service, city=place.city, state=place.state, limit=limit
    )
    summary_data = modelled.get("summary")
    facilities = modelled.get("facilities") or []
    category_note = ""
    if match.kind == "category":
        category_note = _sentence(
            language,
            en=(f"You named only “{match.aliases[0]}”, so this quotes the base protocol "
                f"{service.name}. Ask for another protocol if you need a different body part."),
            hi=(f"आपने सिर्फ “{match.aliases[0]}” लिखा, इसलिए यह आधारभूत प्रोटोकॉल "
                f"{service.name} का हिसाब है। दूसरे हिस्से के लिए प्रोटोकॉल बताएं।"),
            hinglish=(f"Aapne sirf “{match.aliases[0]}” likha, isliye yeh base protocol "
                      f"{service.name} ka hisaab hai. Dusre body part ke liye protocol bataiye."),
        )

    if not summary_data:
        # No schedule row for this protocol: say so, but still give facilities + directions.
        directory = _directory_facilities(db, place.city, place.state, limit=limit)
        lines = [
            _sentence(
                language,
                en=f"{service.name} in {place.label} — no CGHS/PM-JAY rate exists for this exact "
                   "protocol, so PulseLine will not quote a number.",
                hi=f"{place.label} में {service.name} — इस सटीक प्रोटोकॉल का CGHS/PM-JAY रेट नहीं है, "
                   "इसलिए कोई आंकड़ा नहीं बताया जा रहा।",
                hinglish=f"{place.label} me {service.name} — is exact protocol ka CGHS/PM-JAY rate "
                         "nahi hai, isliye koi number nahi de raha.",
            ),
        ]
        if category_note:
            lines.append(category_note)
        if directory:
            lines.append(_sentence(language, en="Facilities to call:", hi="इन केंद्रों पर पूछें:",
                                   hinglish="In centres par poochhein:"))
            for item in directory:
                bits = [item["name"]]
                if item.get("city"):
                    bits.append(item["city"])
                if item.get("phone"):
                    bits.append(item["phone"])
                lines.append("• " + " · ".join(bits))
        cards = [
            _facility_card({
                "name": item["name"],
                "city": item.get("city"),
                "state": item.get("state"),
                "amount_text": None,
                "price_nature": "no_price_data",
                "badge": _sentence(language, en="no published price", hi="प्रकाशित कीमत नहीं",
                                   hinglish="no published price"),
                "phone": item.get("phone"),
                "directions_url": item["directions_url"],
                "source_url": item.get("source_url"),
            }, label=f"{item['name']}, {place.label}", badge="no_price_data")
            for item in directory
        ]
        return {
            "answer": "\n".join(lines),
            "sources": [],
            "cards": cards,
            "summary": None,
            "engine": "cost_engine",
            "flags": ["cost_engine", "no_verified_price", "directions_from_directory"],
        }

    schedule = (modelled.get("benchmark") or {}).get("schedule_row") or {}
    tier = modelled.get("city_tier") or {}
    head = _sentence(
        language,
        en=f"{service.name} in {place.label} — modelled estimate",
        hi=f"{place.label} में {service.name} — मॉडल अनुमान",
        hinglish=f"{place.label} me {service.name} — model estimate",
    )
    range_line = _sentence(
        language,
        en=(f"₹{summary_data['minimum']:,.0f} to ₹{summary_data['maximum']:,.0f}, "
            f"typically ₹{summary_data['expected']:,.0f}"),
        hi=(f"₹{summary_data['minimum']:,.0f} से ₹{summary_data['maximum']:,.0f}, "
            f"आम तौर पर ₹{summary_data['expected']:,.0f}"),
        hinglish=(f"₹{summary_data['minimum']:,.0f} se ₹{summary_data['maximum']:,.0f}, "
                  f"normally ₹{summary_data['expected']:,.0f}"),
    )
    method = _sentence(
        language,
        en=(f"Method: {schedule.get('procedure_name', service.name)} "
            f"({schedule.get('code', 'schedule')}) {_money(schedule.get('amount'))} × city tier "
            f"{tier.get('tier', 'Y')} × facility type ±18%. {NOT_A_QUOTE['en']}"),
        hi=(f"तरीका: {schedule.get('procedure_name', service.name)} "
            f"({schedule.get('code', 'शेड्यूल')}) {_money(schedule.get('amount'))} × शहर श्रेणी "
            f"{tier.get('tier', 'Y')} × सुविधा प्रकार ±18%. {NOT_A_QUOTE['hi']}"),
        hinglish=(f"Method: {schedule.get('procedure_name', service.name)} "
                  f"({schedule.get('code', 'schedule')}) {_money(schedule.get('amount'))} × city tier "
                  f"{tier.get('tier', 'Y')} × facility type ±18%. {NOT_A_QUOTE['hinglish']}"),
    )

    lines = [head]
    if facilities:
        lowest = facilities[0]  # modelled_pricing_service sorts by modelled amount
        lines.append(_sentence(
            language,
            en=(f"Lowest modelled estimate: {_money(lowest['modelled_amount'])} at {lowest['name']} "
                f"({_money(lowest['modelled_min'])}–{_money(lowest['modelled_max'])})."),
            hi=(f"सबसे कम मॉडल अनुमान: {_money(lowest['modelled_amount'])} — {lowest['name']} "
                f"({_money(lowest['modelled_min'])}–{_money(lowest['modelled_max'])})."),
            hinglish=(f"Sabse kam model estimate: {_money(lowest['modelled_amount'])} — {lowest['name']} "
                      f"({_money(lowest['modelled_min'])}–{_money(lowest['modelled_max'])})."),
        ))
    lines += [range_line, method]
    if category_note:
        lines.append(category_note)
    lines.append("")

    if verified is not None and verified.get("providers"):
        # Bhopal has a few published prices but not enough for a verified range: show them too.
        lines.append(_sentence(language, en="Published prices we do have:",
                               hi="जो प्रकाशित कीमतें उपलब्ध हैं:",
                               hinglish="Jo published prices hain:"))
        for item in verified["providers"][:3]:
            lines.append(f"• {item['provider_name']}: {_money(item['price'])}")

    cards: list[dict] = []
    if facilities:
        lines.append(_sentence(
            language,
            en=f"Facilities and directions ({len(facilities)} on record):",
            hi=f"सुविधाएँ और दिशाएँ ({len(facilities)} रिकॉर्ड में):",
            hinglish=f"Facilities aur directions ({len(facilities)} record me):",
        ))
        for index, item in enumerate(facilities):
            if index < TEXT_BULLET_LIMIT:
                bits = [item["name"]]
                if item.get("city"):
                    bits.append(item["city"])
                if item.get("phone"):
                    bits.append(item["phone"])
                bits.append(f"{_money(item['modelled_min'])}–{_money(item['modelled_max'])}")
                lines.append("• " + " · ".join(bits))
            cards.append(_facility_card({
                "name": item["name"],
                "city": item.get("city"),
                "state": item.get("state"),
                "locality": None,
                "amount_min": item["modelled_min"],
                "amount_max": item["modelled_max"],
                "amount_point": item["modelled_amount"],
                "amount_text": f"{_money(item['modelled_min'])}–{_money(item['modelled_max'])}",
                "price_nature": "modelled_estimate",
                "is_lowest": index == 0,
                "badge": _sentence(language, en="modelled", hi="मॉडल", hinglish="modelled"),
                "phone": item.get("phone"),
                "directions_url": item["directions_url"],
                "source_url": item.get("source_url"),
            }, label=f"{item['name']}, {place.label}", badge="modelled_estimate"))
    else:
        lines.append(_sentence(
            language,
            en=f"No facility with coordinates is listed in {place.label} yet, so I cannot give "
               "directions. The directory in /app/directory covers 700+ cities.",
            hi=f"{place.label} में अभी निर्देशांक वाली कोई सुविधा सूचीबद्ध नहीं है, इसलिए दिशा नहीं "
               "दे सकता। /app/directory में 700+ शहर हैं।",
            hinglish=f"{place.label} me abhi coordinates wali koi facility listed nahi hai, isliye "
                     "directions nahi de sakta. /app/directory me 700+ cities hain.",
        ))

    if len(facilities) > TEXT_BULLET_LIMIT:
        more = len(facilities) - TEXT_BULLET_LIMIT
        lines.append(_sentence(
            language,
            en=f"…and {more} more facilit{'ies' if more != 1 else 'y'} — all listed below with directions.",
            hi=f"…और {more} सुविधाएँ — नीचे सभी दिशाओं के साथ दी गई हैं।",
            hinglish=f"…aur {more} facilities — neeche sab directions ke saath di hui hain.",
        ))

    note = _sentence(
        language,
        en="Call the centre before going: ask whether contrast, radiologist reporting and films "
           "are included, and confirm the final amount.",
        hi="जाने से पहले केंद्र पर कॉल करें: पूछें कि कंट्रास्ट, रेडियोलॉजिस्ट रिपोर्ट और फिल्में "
           "शामिल हैं या नहीं, और अंतिम राशि की पुष्टि करें।",
        hinglish="Jaane se pehle centre par call karein: poochhein ki contrast, radiologist reporting "
                 "aur films included hain ya nahi, aur final amount confirm karein.",
    )
    lines += ["", note]

    sources: list[dict] = []
    if schedule.get("source_url"):
        sources.append({
            "title": f"{schedule.get('procedure_name', service.name)} — {schedule.get('source_name', 'CGHS/PM-JAY schedule')}",
            "source_url": schedule["source_url"],
            "verification_status": "government_reference_rate",
        })
    for item in facilities:
        if item.get("source_url"):
            sources.append({
                "title": f"{item['name']} — directory record",
                "source_url": item["source_url"],
                "verification_status": "unverified_directory_listing",
            })

    summary_out = {
        "label": "modelled_estimate",
        "minimum": summary_data["minimum"],
        "expected": summary_data["expected"],
        "maximum": summary_data["maximum"],
        "method": "CGHS/PM-JAY schedule × city tier × facility type ±18%",
        "service": _service_dict(service),
        "place": {"city": place.city, "state": place.state, "label": place.label},
        "schedule": {
            "code": schedule.get("code"),
            "procedure_name": schedule.get("procedure_name"),
            "amount": schedule.get("amount"),
            "source_url": schedule.get("source_url"),
        },
        "facilities": len(facilities),
        "lowest": (
            {"provider": facilities[0]["name"], "amount": facilities[0]["modelled_amount"],
             "source_url": facilities[0].get("source_url")}
            if facilities else None
        ),
    }
    return {
        "answer": "\n".join(lines),
        "sources": sources,
        "cards": cards,
        "summary": summary_out,
        "engine": "cost_engine",
        "flags": ["cost_engine", "pricing_from_model_estimate", "modelled_estimate",
                  "directions_from_directory"],
    }
