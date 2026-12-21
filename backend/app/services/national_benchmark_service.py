"""National reference benchmarks and state-wise directory summaries.

Why this module exists
----------------------
Verified, attributable *provider* prices in PulseLine currently exist for Bhopal only
(19 curated providers, 74 published price records). The other datasets are national:

* ``medical_rates`` – CGHS (2,003) and PM-JAY (1,401) government schedule rates.
* ``hospitals`` – the all-India AIKosh/NIHFW directory (~30k rows, 36 states/UTs).

So a user in any other state can be answered honestly, without inventing a price:

1. the closest **government reference rate** (CGHS/PM-JAY) for the exact protocol, with
   its procedure name, code, unit and source URL, always labelled as a benchmark; and
2. how many directory facilities are listed in that state (optionally filtered to the
   speciality that would perform the test), with a few attributable sample rows.

Nothing in this module produces a "market price" for a state. A CGHS/PM-JAY amount is a
reimbursement/package benchmark, never a hospital's quote, and it is never merged into a
provider-price range.
"""
from __future__ import annotations

import re
from urllib.parse import quote_plus
from typing import Any, Iterable

from sqlalchemy import String, cast, func, select
from sqlalchemy.orm import Session

from app.models import Hospital, MedicalRate
from app.services.pricing_service import normalize_text

# A benchmark row must be a single-item schedule entry, not a multi-item package: the
# CGHS PDF contains "Pre - ECT ... (Cognitive Tests, CBC, CT / MRI Brain, ECG ...)" rows
# which would otherwise match almost every test.
MAX_PROCEDURE_NAME_LEN = 200

GOVERNMENT_MARKERS = ("CGHS", "PM-JAY", "PMJAY", "GOVERNMENT")

MODALITY_PATTERNS = {
    "MRI": (r"\bmri\b", r"magnetic resonance"),
    "CT": (r"\bct\b", r"computed tomography"),
    "USG": (r"\busg\b", r"ultrasound", r"sonograph", r"\bdoppler\b"),
    "XRAY": (r"\bx ray\b", r"\bxray\b", r"radiograph"),
}

ANATOMY_SYNONYMS = {
    "brain": ("brain", "head", "cranial"),
    "cervical spine": ("cervical spine", "cervico dorsal", "cervical", "c spine"),
    "lumbar spine": ("lumbar spine", "lumbar", "l spine", "ls spine"),
    "dorsal spine": ("dorsal spine", "thoracic spine", "dorsal", "d spine"),
    "whole spine": ("whole spine", "total spine"),
    "spine": ("spine", "vertebral"),
    "knee": ("knee",),
    "shoulder": ("shoulder",),
    "hip": ("hip",),
    "abdomen": ("abdomen", "abdominal"),
    "whole abdomen": ("whole abdomen", "abdomen and pelvis"),
    "upper abdomen": ("upper abdomen", "hepatobiliary", "upper abdo"),
    "lower abdomen": ("lower abdomen", "lower abdo"),
    "pelvis": ("pelvis", "pelvic", "pelvi"),
    "kidney ureter bladder": ("kidney ureter bladder", "kub", "urinary bladder"),
    "prostate": ("prostate",),
    "orbit": ("orbit",),
    "breast": ("breast", "mammograph", "mammogram"),
    "chest": ("chest", "thorax", "thoracic", "lung", "hrct"),
    "heart": ("heart", "cardiac", "coronary"),
    "biliary tree": ("biliary", "cholangio", "cholangiopancreatography"),
    "angiography": ("angiograph",),
    "vascular": ("vascular", "vessel", "doppler", "angiograph"),
    "paranasal sinuses": ("paranasal", "para nasal", "pns", "sinus"),
    "thyroid": ("thyroid",),
    "hand": ("hand", "wrist"),
    "foot": ("foot", "ankle"),
    "whole body": ("whole body",),
    "obstetric": ("obstetric", "obs ", "pregnan", "antenatal", "fetal", "anomal", "nuchal"),
    "eye": ("eye", "ophthalm", "lens", "cataract"),
    "oncology": ("chemotherapy", "cancer", "onco"),
}

# Explicit protocol phrases. When present they complement, never replace, the anatomy
# filter: "MRI Brain Screening" must not match "MRI Whole Spine Screening".
PROTOCOL_PHRASES = {
    "mri_brain_screening": ("screening",),
    "mri_brain_epilepsy": ("epilepsy",),
    "mri_brain_stroke": ("stroke",),
    "mri_angiography": ("angiograph",),
    "mrcp": ("cholangio", "mrcp"),
    "mri_cardiac": ("cardiac", "heart"),
    "mri_whole_abdomen": ("whole abdomen",),
    "ct_angiography": ("angiograph",),
    "ct_coronary_angiography": ("coronary angiograph",),
    "ct_hrct_chest": ("high resolution", "hrct"),
    "ct_kub": ("kub",),
    "usg_kub": ("kub",),
    "usg_nt_scan": ("nt scan", "nuchal"),
    "usg_doppler": ("doppler",),
    "usg_color_doppler": ("colour doppler", "color doppler", "doppler"),
}

LAB_PHRASES = {
    "cbc": ("complete haemogram", "complete hemogram", "complete blood count", "haemogram", "cbc"),
    "hemoglobin": ("haemoglobin", "hemoglobin"),
    "esr": ("erythrocyte sedimentation", "esr"),
    "platelet_count": ("platelet count", "platelet"),
    "blood_sugar_fasting": ("blood glucose fasting", "fasting blood sugar", "glucose fasting",
                            "fasting plasma glucose", "fbs"),
    "blood_sugar_pp": ("blood glucose pp", "post prandial", "postprandial", "ppbs"),
    "hba1c": ("hba1c", "glycated", "glycosylated"),
    "lipid_profile": ("lipid profile", "lipid"),
    "lft": ("liver function",),
    "kft": ("kidney function", "renal function"),
    "thyroid_profile": ("thyroid function", "thyroid profile", "t3 t4 tsh", "tft"),
    "vitamin_d": ("vitamin d", "cholecalciferol", "calcidiol"),
    "vitamin_b12": ("vitamin b12", "cyanocobalamin"),
    "urine_routine": ("urine routine", "urinalysis", "routine urine"),
    "urine_culture": ("urine culture", "bacterial culture and sensitivity",
                      "bacterial culture", "culture and sensitivity"),
    "d_dimer": ("d dimer",),
    "crp": ("c reactive protein", "crp"),
    "blood_group": ("blood group", "abo", "rh typing"),
}

PROCEDURE_PHRASES = {
    "proc_appendectomy": ("appendicectomy", "appendectomy"),
    "proc_hernia": ("inguinal hernia", "hernioplasty", "herniorrhaphy", "hernia repair", "hernia"),
    "proc_cholecystectomy": ("cholecystectomy", "gall bladder", "gallbladder"),
    "proc_normal_delivery": ("normal delivery", "vaginal delivery", "spontaneous delivery"),
    "proc_c_section": ("caesarean", "cesarean", "lscs"),
    "proc_cataract": ("cataract",),
    "proc_knee_replacement": ("knee replacement", "knee arthroplasty", "total knee"),
    "proc_dialysis": ("haemodialysis", "hemodialysis", "dialysis"),
    "proc_chemotherapy": ("chemotherapy",),
}

CARDIAC_PHRASES = {
    "ecg": ("electrocardiogram", "ecg", "ekg"),
    "echo_2d": ("echocardiograph", "echo cardiograph"),
    "tmt": ("treadmill", "tmt"),
    "holter": ("holter",),
}

# Words that add no matching value and would otherwise skew the coverage score.
STOPWORDS = {"plain", "with", "without", "contrast", "scan", "test", "and", "of", "the",
             "study", "protocol", "per", "the"}

# Speciality hints used to count directory facilities that would plausibly perform the test.
SPECIALITY_HINTS = {
    "MRI": "radiolog",
    "CT": "radiolog",
    "USG": "radiolog",
    "XRAY": "radiolog",
    "PATHOLOGY": "patholog",
    "CARDIAC": "cardiolog",
    "PROCEDURE": "surger",
}

# British/American spellings appear interchangeably in the CGHS PDF and the service
# catalogue ("haemoglobin" vs "hemoglobin"); normalise them before comparing.
SPELLING_EQUIVALENTS = (
    ("haem", "hem"), ("aemia", "emia"), ("oedema", "edema"), ("oest", "est"),
    ("paediat", "pediat"), ("orthopaed", "orthoped"), ("oesoph", "esoph"),
    ("colour", "color"), ("tumour", "tumor"),
)

PROTOCOL_MODIFIERS = ("angiograph", "triple phase", "pet", "screening", "stress",
                      "perfusion", "dynamic", "spectroscopy", "whole body")

BENCHMARK_NOTE = (
    "CGHS and PM-JAY amounts are government reference/package rates (a reimbursement "
    "benchmark), not a price quoted by any particular hospital. Confirm the final bill with "
    "the facility and check ward, accreditation, inclusions and city tier before comparing."
)

DIRECTORY_NOTE = (
    "Directory counts come from the ingested AIKosh/NIHFW national hospital directory as "
    "published. A listing is not a price quote, quality ranking or availability check."
)


def is_government_source(source_name: str | None) -> bool:
    upper = (source_name or "").upper()
    return any(marker in upper for marker in GOVERNMENT_MARKERS)


def _text(value: str | None) -> str:
    text = normalize_text(value)
    for british, american in SPELLING_EQUIVALENTS:
        text = text.replace(british, american)
    return text


def _phrase_in(phrase: str, text: str) -> bool:
    return _text(phrase) in text


def _names_match(service: dict, row_name: str) -> tuple[float, bool]:
    """Score one schedule row against a catalogue service.

    Returns ``(score, contrast_conflict)``. ``score == 0`` means "not a candidate".
    """
    text = _text(row_name)
    if not text or len(row_name) > MAX_PROCEDURE_NAME_LEN:
        return 0.0, False
    if "package for" in text:
        return 0.0, False

    key = service.get("key") or ""
    category = (service.get("category") or "").upper()

    phrase_sets: Iterable[str] | None = None
    for table in (LAB_PHRASES, PROCEDURE_PHRASES, CARDIAC_PHRASES):
        if key in table:
            phrase_sets = table[key]
            break

    if phrase_sets is not None:
        hits = [phrase for phrase in phrase_sets if _phrase_in(phrase, text)]
        if not hits:
            return 0.0, False
        score = 10 + max(len(hit) for hit in hits) / 10
        if key == "urine_culture" and "mycobacterial" in text:
            score -= 3
        return score - len(row_name) / 100, False

    modality = MODALITY_PATTERNS.get(category)
    if not modality or not any(re.search(pattern, text) for pattern in modality):
        return 0.0, False
    if re.search(r"\bpet\b", text) and "pet" not in _text(service.get("name")):
        return 0.0, False
    if category == "XRAY" and re.search(r"\bmri\b|\bct\b", text):
        return 0.0, False

    anatomy = ANATOMY_SYNONYMS.get(_text(service.get("body_part")), ())
    anatomy_hits = [term for term in anatomy if _phrase_in(term, text)]
    if not anatomy_hits:
        # Without the anatomy the row is a different scan (e.g. "MRI Whole Spine Screening"
        # for "MRI Brain Screening"), so it is not a candidate at all.
        return 0.0, False
    protocol = PROTOCOL_PHRASES.get(key)
    protocol_hits = [term for term in protocol if _phrase_in(term, text)] if protocol else []
    if protocol and not protocol_hits:
        return 0.0, False

    score = 10 + max(len(term) for term in anatomy_hits) / 10
    if protocol_hits:
        score += 1.5
    if min(text.find(term) for term in anatomy_hits) <= 25:
        score += 0.8

    # A schedule row with an extra protocol qualifier the user did not ask for (angiography
    # on a plain CT chest, triple phase on a plain CT abdomen, PET, spectroscopy) is a
    # different investigation: keep it out of the top match.
    wanted = _text(service.get("name"))
    for modifier in PROTOCOL_MODIFIERS:
        if modifier in text and modifier not in wanted:
            score -= 2.0
    if key == "xray_digital" and "digital" not in text:
        return 0.0, False
    if key == "ct_chest" and "high resolution" in text:
        score -= 2.0

    wants_contrast = bool(service.get("contrast"))
    has_without = bool(re.search(r"without contrast|non contrast|noncontrast|plain", text))
    has_with = bool(re.search(r"with contrast|\bcontrast\b", text)) and not has_without
    conflict = False
    if has_with and not wants_contrast:
        score -= 3.0
        conflict = True
    elif has_without and wants_contrast:
        score -= 1.0
        conflict = True
    elif has_with == wants_contrast:
        score += 1.5

    return score - len(row_name) / 100, conflict


def _coverage(service: dict, row_name: str) -> float:
    """Share of the catalogue service's meaningful words present in the schedule row."""
    tokens = [token for token in _text(service.get("name")).split() if token not in STOPWORDS]
    if not tokens:
        return 0.0
    text = _text(row_name)
    return sum(1 for token in tokens if token in text) / len(tokens)


def _row_payload(row: dict) -> dict:
    return {
        "code": row.get("code"),
        "procedure_name": row.get("procedure_name"),
        "amount": row.get("amount"),
        "base_amount": row.get("base_amount"),
        "currency": row.get("currency") or "INR",
        "unit": row.get("unit"),
        "category": row.get("category"),
        "specialty": row.get("specialty"),
        "city_tier": row.get("city_tier"),
        "ward": row.get("ward"),
        "accreditation": row.get("accreditation"),
        "multiplier_policy": row.get("multiplier_policy"),
        "source_name": row.get("source_name"),
        "source_url": row.get("source_url"),
        "verification_status": "government_reference_rate",
        "is_government_reference": True,
        "label": "Government reference rate",
    }


def _rate_rows(db: Session) -> list[dict]:
    columns = (
        MedicalRate.id, MedicalRate.code, MedicalRate.procedure_name, MedicalRate.category,
        MedicalRate.specialty, MedicalRate.base_amount, MedicalRate.amount, MedicalRate.currency,
        MedicalRate.unit, MedicalRate.city_tier, MedicalRate.ward, MedicalRate.accreditation,
        MedicalRate.multiplier_policy, MedicalRate.source_name, MedicalRate.source_url,
    )
    rows = db.execute(select(*columns)).mappings().all()
    return [dict(row) for row in rows if is_government_source(row.get("source_name"))]


def speciality_counts(db: Session, *, limit: int = 40) -> list[dict]:
    """Most common specialities across the national directory rows.

    The directory stores ``specialties`` as a JSON list, so this aggregates in Python rather
    than depending on Postgres-only JSON operators.
    """
    from collections import Counter

    counter: Counter[str] = Counter()
    for row in db.scalars(select(Hospital.specialties)).all():
        for item in row or []:
            name = str(item).strip()
            if name:
                counter[name] += 1
    return [{"speciality": name, "facilities": count}
            for name, count in counter.most_common(limit)]


def benchmark_for_service(db: Session, service: dict | None, *, limit: int = 3) -> dict:
    """Closest CGHS/PM-JAY schedule rows for one catalogue service.

    Returns an empty ``rows`` list rather than a fabricated amount when nothing matches.
    """
    if not service:
        return {
            "available": False,
            "match_quality": "none",
            "rows": [],
            "note": BENCHMARK_NOTE,
            "message": "No service was resolved, so no government benchmark can be shown.",
        }

    scored: list[tuple[float, float, dict]] = []
    conflicted: list[tuple[float, float, dict]] = []
    for row in _rate_rows(db):
        score, conflict = _names_match(service, row.get("procedure_name") or "")
        if score <= 0:
            continue
        coverage = _coverage(service, row.get("procedure_name") or "")
        # Prefer the protocol the user asked for, then the more specific row.
        target = conflicted if conflict else scored
        target.append((round(score, 4), coverage, row))

    mismatch_note = None
    if not scored and conflicted:
        # e.g. CGHS publishes "MRI Cervical Spine" only *with* contrast. Showing it is
        # better than showing nothing, but it must be labelled as a different protocol.
        scored = conflicted
        mismatch_note = ("The closest government row uses a different contrast setting than "
                         "the selected protocol. Check the procedure name before using it.")

    if not scored:
        return {
            "available": False,
            "match_quality": "none",
            "rows": [],
            "note": BENCHMARK_NOTE,
            "message": (
                "PulseLine found no CGHS/PM-JAY schedule row for this exact protocol. It will "
                "not guess a government rate for a different procedure."
            ),
        }

    scored.sort(key=lambda item: (-item[0], -item[1], len(item[2].get("procedure_name") or "")))
    best_score, best_coverage = scored[0][0], scored[0][1]
    match_quality = "exact" if best_coverage >= 0.6 else "related"
    selected: list[dict] = []
    seen_sources: set[str] = set()
    for score, coverage, row in scored:
        # Only rows of essentially the same specificity: a "Caesarean delivery" benchmark must
        # not drag "Caesarean hysterectomy" in as an equivalent rate.
        if score < best_score - 0.9 or coverage < best_coverage - 0.2:
            continue
        # One closest row per scheme (CGHS vs PM-JAY): the two are different benchmarks and
        # both are useful side by side, but ten near-identical rows are not.
        source = (row.get("source_name") or "").strip()
        if source in seen_sources:
            continue
        seen_sources.add(source)
        selected.append(_row_payload(row))
        if len(selected) >= max(1, min(limit, 5)):
            break

    result = {
        "available": True,
        "match_quality": match_quality,
        "rows": selected,
        "note": BENCHMARK_NOTE,
        "message": (
            "Closest government schedule rows. The procedure name, code and source are shown "
            "exactly as published — check that they match the test you were advised."
        ),
    }
    if mismatch_note:
        result["protocol_mismatch_note"] = mismatch_note
    return result


def _speciality_condition(service: dict | None):
    hint = SPECIALITY_HINTS.get((service or {}).get("category", "").upper())
    if not hint:
        return None
    return func.lower(cast(Hospital.specialties, String)).like(f"%{hint}%")


def _directions_url(row: Hospital) -> str:
    if row.lat is not None and row.lon is not None:
        return f"https://www.google.com/maps/dir/?api=1&destination={row.lat},{row.lon}"
    query = " ".join(filter(None, [row.name, row.city, row.state]))
    return f"https://www.google.com/maps/search/?api=1&query={quote_plus(query)}"


def directory_summary(db: Session, *, state: str | None = None,
                      service: dict | None = None, limit: int = 5) -> dict:
    """Facility counts for a state (or all India) with attributable sample rows."""
    state_clean = (state or "").strip()
    base_conditions = []
    if state_clean:
        base_conditions.append(func.lower(Hospital.state) == state_clean.lower())

    total = db.scalar(select(func.count()).select_from(Hospital).where(*base_conditions)) or 0

    speciality_condition = _speciality_condition(service)
    speciality_total = None
    if speciality_condition is not None:
        speciality_total = db.scalar(
            select(func.count()).select_from(Hospital).where(*base_conditions, speciality_condition)
        ) or 0

    rows: list[Hospital] = []
    if speciality_condition is not None:
        rows = list(db.scalars(
            select(Hospital).where(*base_conditions, speciality_condition)
            .order_by(Hospital.name.asc(), Hospital.id.asc()).limit(limit)
        ).all())
    if len(rows) < limit:
        remaining = limit - len(rows)
        extra_conditions = list(base_conditions)
        if rows:
            extra_conditions.append(Hospital.id.not_in([row.id for row in rows]))
        rows.extend(db.scalars(
            select(Hospital).where(*extra_conditions)
            .order_by(Hospital.name.asc(), Hospital.id.asc()).limit(remaining)
        ).all())

    return {
        "state": state_clean or None,
        "scope": "state" if state_clean else "national",
        "hospitals": int(total),
        "speciality_hospitals": int(speciality_total) if speciality_total is not None else None,
        "speciality_hint": SPECIALITY_HINTS.get((service or {}).get("category", "").upper()),
        "samples": [
            {
                "id": row.id,
                "name": row.name,
                "city": row.city,
                "state": row.state,
                "address": row.address,
                "phone": row.phone,
                "lat": row.lat,
                "lon": row.lon,
                "directions_url": _directions_url(row),
                "accreditation": row.accreditation,
                "source_url": row.source_url,
                "verification_status": row.verification_status,
                "verification_label": "Unverified directory listing",
            }
            for row in rows
        ],
        "note": DIRECTORY_NOTE,
    }


def state_counts(db: Session, *, limit: int = 60) -> list[dict]:
    """Hospital directory rows per state/UT, biggest first (used by the catalogue chips)."""
    rows = db.execute(
        select(Hospital.state, func.count().label("hospitals"))
        .where(Hospital.state.is_not(None), Hospital.state != "")
        .group_by(Hospital.state)
        .order_by(func.count().desc(), Hospital.state.asc())
        .limit(limit)
    ).all()
    return [{"state": row.state, "hospitals": int(row.hospitals)} for row in rows]


def context(db: Session, *, service: dict | None, state: str | None = None,
            scope: str = "national", limit: int = 3) -> dict[str, Any]:
    """Benchmark + directory block shared by the API and the estimator UI."""
    benchmark = benchmark_for_service(db, service, limit=limit)
    directory = directory_summary(db, state=state, service=service)
    provider_note = (
        "Verified, attributable provider price records exist for Bhopal only. PulseLine will "
        "not average or extrapolate them to another state."
    )
    return {
        "scope": "state" if (state and scope != "national") else "national",
        "state": state or None,
        "service": service,
        "national_benchmark": benchmark,
        "directory": directory,
        "verified_provider_prices": {
            "available": False,
            "cities": ["Bhopal"],
            "note": provider_note,
        },
        "notes": [BENCHMARK_NOTE, DIRECTORY_NOTE, provider_note],
    }
