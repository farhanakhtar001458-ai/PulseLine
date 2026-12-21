"""Intake and triage for pricing documents (user-supplied PDFs).

Users send price documents expecting them to become verified pricing data. Most of them cannot:
a hospital list with *derived* expense columns, or a list whose own footer says the prices are
fictional, is not evidence. This module therefore never imports anything directly. It:

1. reads the document text,
2. looks for the document's **own statements** about what its numbers are,
3. maps only lines that name a facility **and** a per-item amount to an existing catalogue
   service,
4. tags each line with a trust tier, a source URL and the exact evidence line,
5. and writes everything else to a *quarantine* list with a machine-readable reason.

Nothing here writes to the database. Output is a JSON staging file plus a report, so a human can
review before anything is promoted. Promotion rules live in ``docs/PRICING_DOCUMENT_INTAKE.md``.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

# The Maharashtra guide's own "Sources and verification notes" points at these official pages.
# We record the URL because the document cites it, not because PulseLine fetched it.
GMC_NAGPUR_SOURCE_URL = "https://gmcnagpur.org/page/hospital/patient-charges"
GMC_NAGPUR_PROVIDER = "Government Medical College & Hospital, Nagpur"

# Phrases a document uses when its numbers are *not* real. Case/script variants included.
FICTIONAL_MARKERS = (
    "काल्पनिक",           # "fictional"
    "असली नहीं",           # "not real"
    "not real",
    "fictional",
    "placeholder",
    "dummy data",
    "sample data",
)

# Phrases that mean the money column was *derived* by the compiler, not published by the facility.
DERIVED_MARKERS = (
    "indicative private-hospital price ranges",
    "not the actual charges",
    "does not contain disease or expense data",
    "attached according to each hospital",
    "indicative expenses added by specialization",
)

# Phrases that identify a compiled guide quoting official schedules.
GUIDE_MARKERS = ("confirmed price points", "compiled", "accessed")

ROW_STAGED = "staged"
ROW_QUARANTINED = "quarantined"

REASON_FICTIONAL = "source_declares_prices_fictional"
REASON_DERIVED = "price_derived_by_compiler_not_the_hospital"
REASON_NOT_IN_CATALOGUE = "service_not_in_catalogue"
REASON_AMBIGUOUS_PROTOCOL = "ambiguous_protocol_needs_split"
REASON_CONSUMABLE = "consumable_not_a_patient_service"
REASON_COMPOUND_RATE = "compound_rate_needs_split"
REASON_NO_AMOUNT = "amount_not_found"
REASON_STATEWIDE = "statewide_rate_not_facility_specific"

# (label exactly as printed in the guide, catalogue service key or None, reason or None)
MAHARASHTRA_LINES: tuple[tuple[str, str | None, str | None], ...] = (
    ("GMC Nagpur OPD registration", "opd_registration", None),
    ("GMC Nagpur general bed", "ward_bed_general", None),
    ("GMC Nagpur ICU", "icu_bed", None),
    ("GMC Nagpur blood sugar / RBS", "blood_sugar_random", None),
    ("GMC Nagpur serum creatinine", "serum_creatinine", None),
    ("GMC Nagpur LFT", "lft", None),
    ("GMC Nagpur lipid profile", "lipid_profile", None),
    ("GMC Nagpur CT head (plain)", "ct_brain_plain", None),
    ("GMC Nagpur CT abdomen (plain)", "ct_abdomen", None),
    ("GMC Nagpur CT cardiac", None, REASON_AMBIGUOUS_PROTOCOL),
    ("Government medical college PPP whole-body PET-CT", "pet_ct_whole_body", REASON_STATEWIDE),
    ("CT contrast agent", None, REASON_CONSUMABLE),
    ("MRI gadolinium contrast", None, REASON_CONSUMABLE),
)

# Units matter as much as the amount: a bed-day is not a test, and a statewide PPP rate is not a
# facility's own price. These are attached per label, never inferred.
LABEL_UNITS = {
    "GMC Nagpur OPD registration": "per registration (valid 7 days)",
    "GMC Nagpur general bed": "per day",
    "GMC Nagpur ICU": "per day",
}
DEFAULT_UNIT = "per test"

# "I20", "I1,100" — the rupee glyph is rendered as "I" in this document's text layer.
_AMOUNT = re.compile(r"I\s?([\d][\d,]*)")
_RANGE = re.compile(r"(\d[\d,\.]*)\s*(L)?\s*[-–]\s*(\d[\d,\.]*)\s*(L)?")


@dataclass
class DocumentFinding:
    """What the document says about itself."""

    name: str
    characters: int
    fictional: bool
    derived: bool
    compiled_guide: bool
    evidence: list[str] = field(default_factory=list)
    counters: dict = field(default_factory=dict)


@dataclass
class DocumentRow:
    document: str
    label: str
    decision: str
    reason: str | None
    service_key: str | None
    provider_name: str | None
    city: str | None
    state: str | None
    amount_inr: float | None
    unit: str | None
    currency: str
    price_nature: str
    source_type: str
    verification_status: str
    source_url: str | None
    evidence: str
    notes: list[str] = field(default_factory=list)


def _flatten(text: str) -> str:
    """Collapse PDF line wrapping so a label split across lines is still found."""
    return " ".join(text.split())


def _amount_after(text: str, label: str) -> float | None:
    flat = _flatten(text)
    index = flat.find(_flatten(label))
    if index < 0:
        return None
    window = flat[index: index + 400]
    match = _AMOUNT.search(window[len(_flatten(label)):])
    if not match:
        return None
    try:
        return float(match.group(1).replace(",", ""))
    except ValueError:  # pragma: no cover - defensive
        return None


def _first_line_containing(text: str, needle: str) -> str:
    for line in text.splitlines():
        if needle.lower() in line.lower():
            return " ".join(line.split())
    return ""


def classify_document(name: str, text: str) -> DocumentFinding:
    lowered = text.lower()
    fictional_hits = [marker for marker in FICTIONAL_MARKERS if marker.lower() in lowered]
    derived_hits = [marker for marker in DERIVED_MARKERS if marker.lower() in lowered]
    guide_hits = [marker for marker in GUIDE_MARKERS if marker.lower() in lowered]

    counters = {
        "price_tokens": len(re.findall(r"[₹I]\s?\d", text)),
        "ranges": len(_RANGE.findall(text)),
        "district_groups": len(re.findall(r"\((\d+)\s*अस्पताल\)", text)),
        "total_hospitals": _int_after(text, "Total hospitals:"),
    }
    evidence = []
    for marker in fictional_hits + derived_hits:
        line = _first_line_containing(text, marker)
        if line and line not in evidence:
            evidence.append(line[:400])

    return DocumentFinding(
        name=name,
        characters=len(text),
        fictional=bool(fictional_hits),
        derived=bool(derived_hits),
        compiled_guide=bool(guide_hits),
        evidence=evidence,
        counters=counters,
    )


def _int_after(text: str, label: str) -> int | None:
    index = text.find(label)
    if index < 0:
        return None
    match = re.search(r"(\d[\d,]*)", text[index + len(label): index + len(label) + 40])
    return int(match.group(1).replace(",", "")) if match else None


def parse_maharashtra_guide(text: str) -> list[DocumentRow]:
    """Only lines that name the facility *and* a per-item amount become candidates."""
    rows: list[DocumentRow] = []
    flat = _flatten(text)
    for label, service_key, reason in MAHARASHTRA_LINES:
        if _flatten(label) not in flat:
            continue
        amount = _amount_after(text, label)
        notes = ["Quoted from a compiled guide; PulseLine has not re-fetched the hospital page."]
        if label == "GMC Nagpur CT cardiac":
            notes.append("'CT cardiac' can mean calcium score or coronary CTA — protocols are not merged.")
        if reason is None and amount is None:
            reason = REASON_NO_AMOUNT
        rows.append(
            DocumentRow(
                document="Maharashtra Government Hospitals Treatment Price Guide (compiled 21 Dec 2026)",
                label=label,
                decision=ROW_STAGED if reason is None else ROW_QUARANTINED,
                reason=reason,
                service_key=service_key,
                provider_name=GMC_NAGPUR_PROVIDER if label.startswith("GMC Nagpur") else None,
                city="Nagpur" if label.startswith("GMC Nagpur") else None,
                state="Maharashtra",
                amount_inr=amount,
                unit=LABEL_UNITS.get(label, DEFAULT_UNIT if service_key else None),
                currency="INR",
                price_nature="published_price_list",
                source_type="third_party_compilation",
                verification_status="unverified_third_party",
                source_url=GMC_NAGPUR_SOURCE_URL if label.startswith("GMC Nagpur") else None,
                evidence=_first_line_containing(text, label),
                notes=notes,
            )
        )
    return rows


def parse_recognized_hospitals(text: str) -> list[DocumentRow]:
    """The AP list attaches a derived range to each facility — no row is attributable."""
    total = _int_after(text, "Total hospitals:") or 0
    note = _first_line_containing(text, "They are not the actual charges")
    return [
        DocumentRow(
            document="Recognized Hospitals List, Andhra Pradesh (as on 01-10-2026)",
            label=f"{total} hospital rows with a derived expense range",
            decision=ROW_QUARANTINED,
            reason=REASON_DERIVED,
            service_key=None,
            provider_name=None,
            city=None,
            state="Andhra Pradesh",
            amount_inr=None,
            unit=None,
            currency="INR",
            price_nature="derived_range",
            source_type="third_party_compilation",
            verification_status="unverified_third_party",
            source_url=None,
            evidence=note[:400],
            notes=[
                "The document states the source PDF has no expense data and that the ranges were "
                "attached by specialisation from Yashoda/ImpactGuru/PM-JAY figures.",
                "Using these per hospital would attribute a compiler's range to that facility.",
            ],
        )
    ]


def parse_mp_ayushman(text: str) -> list[DocumentRow]:
    """The MP list states its prices are fictional — everything is quarantined."""
    disclaimer = ""
    for line in text.splitlines():
        if "काल्पनिक" in line or "असली नहीं" in line:
            disclaimer = " ".join(line.split())
            break
    entries = _int_after(text, "कुल") or 0
    return [
        DocumentRow(
            document="MP Ayushman Bharat hospital list (district-wise, v2)",
            label=f"{entries} hospital entries with two price columns",
            decision=ROW_QUARANTINED,
            reason=REASON_FICTIONAL,
            service_key=None,
            provider_name=None,
            city=None,
            state="Madhya Pradesh",
            amount_inr=None,
            unit=None,
            currency="INR",
            price_nature="fictional_placeholder",
            source_type="third_party_compilation",
            verification_status="unverified_third_party",
            source_url=None,
            evidence=disclaimer[:400],
            notes=[
                "The header says the treatment and price columns are not real yet; the footer calls "
                "them fictional and says not to rely on them.",
                "Importing these would create prices that no hospital ever published.",
            ],
        )
    ]


def parse_document(name: str, text: str) -> tuple[DocumentFinding, list[DocumentRow]]:
    finding = classify_document(name, text)
    if finding.fictional:
        return finding, parse_mp_ayushman(text)
    if finding.derived:
        return finding, parse_recognized_hospitals(text)
    if finding.compiled_guide:
        return finding, parse_maharashtra_guide(text)
    return finding, []


def build_report(documents: list[tuple[str, str]]) -> dict:
    findings: list[dict] = []
    rows: list[DocumentRow] = []
    seen: set[str] = set()
    for name, text in documents:
        if name in seen:  # the same file passed twice must not double-count
            continue
        seen.add(name)
        finding, parsed = parse_document(name, text)
        findings.append(asdict(finding))
        rows.extend(parsed)

    staged = [row for row in rows if row.decision == ROW_STAGED]
    quarantined = [row for row in rows if row.decision == ROW_QUARANTINED]
    return {
        "generated_at": date.today().isoformat(),
        "currency": "INR",
        "documents": findings,
        "rows": [asdict(row) for row in rows],
        "summary": {
            "documents": len(findings),
            "candidate_rows": len(rows),
            "staged_rows": len(staged),
            "quarantined_rows": len(quarantined),
            "staged_services": sorted({row.service_key for row in staged if row.service_key}),
            "quarantine_reasons": _reason_counts(quarantined),
            "writes_to_database": 0,
            "note": (
                "Staging only. Nothing here is written to pricing_records, and no row is marked "
                "verified_official_web: PulseLine has not fetched the provider's own page."
            ),
        },
    }


def _reason_counts(rows: list[DocumentRow]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        key = row.reason or "unspecified"
        counts[key] = counts.get(key, 0) + 1
    return counts


def write_staging(report: dict, path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    return out
