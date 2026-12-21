"""Modelled (derived) cost estimates for the all-India directory.

Why this exists
---------------
The national directory has **30,292 facilities and zero published prices**. The catalogue has
81 protocols, and CGHS/PM-JAY publish national schedule rates for 71 of them. So for any city
or state PulseLine can say, honestly and reproducibly:

    government schedule rate  ×  city-tier factor  ×  facility-type factor  =  indicative range

That answer is a *model*, not a provider's price. Nothing here reads, invents or stores a
provider price record: the calculation runs per request from the published CGHS/PM-JAY row,
so every number is traceable to a real schedule line and a documented factor. Results carry
``price_nature = "modelled_estimate"`` and a label the UI must show, and they are never mixed
into ``pricing_records``, the estimator's Bhopal range, or the assistant's verified prices.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import String, func, or_, select
from sqlalchemy.orm import Session

from app.models import Hospital, Service
from app.services import national_benchmark_service
from app.services.pricing_service import service_to_dict

MODELLED_LABEL = "Modelled estimate — not a published price"

# CGHS uses city tiers X (metro), Y (tier-2) and Z (tier-3). The schedule rows imported here
# are normalised at tier Y, so these factors re-apply the tier spread in reverse.
CITY_TIER_FACTORS = {"X": 1.35, "Y": 1.0, "Z": 0.80}

METRO_CITIES = {
    "delhi", "new delhi", "mumbai", "greater mumbai", "bengaluru", "bangalore",
    "bengaluru urban", "chennai", "kolkata", "hyderabad", "pune", "ahmedabad",
    "gurugram", "gurgaon", "noida", "gautam buddha nagar", "faridabad", "thane",
}

TIER_TWO_CITIES = {
    "bhopal", "indore", "jaipur", "lucknow", "surat", "vadodara", "kochi", "ernakulam",
    "coimbatore", "nagpur", "patna", "kanpur", "nashik", "visakhapatnam", "chandigarh",
    "madurai", "mangaluru", "mysuru", "mysore", "trivandrum", "thiruvananthapuram",
    "cochin", "guwahati", "bhubaneswar", "dehradun", "raipur", "ranchi", "jabalpur",
    "gwalior", "ujjain", "agra", "varanasi", "meerut", "ludhiana", "amritsar",
    "jodhpur", "udaipur", "kota", "vijayawada", "guntur", "warangal", "tiruchirappalli",
    "salem", "kozhikode", "thrissur", "kolhapur", "solapur", "aurangabad", "nanded",
    "rajkot", "bhavnagar", "jamnagar", "gandhinagar", "srinagar", "jammu", "shimla",
    "goa", "panaji", "puducherry", "nellore", "hubballi", "belagavi", "davangere",
}

# Facility-type factors are deliberately conservative: a government facility tends to charge
# the schedule rate itself, a private hospital charges a premium, and a diagnostic centre sits
# between the two.
FACILITY_FACTORS = {
    "government": 0.85,
    "public": 0.85,
    "trust": 0.90,
    "charitable": 0.90,
    "diagnostic": 1.00,
    "diagnostic_centre": 1.00,
    "imaging": 1.05,
    "clinic": 0.95,
    "private": 1.15,
    "unknown": 1.05,
}

SPREAD = 0.18  # ±18% band around the modelled point estimate


@dataclass
class CityTier:
    tier: str
    factor: float
    basis: str


def city_tier(city: str | None, state: str | None = None) -> CityTier:
    name = (city or "").strip().lower()
    if name in METRO_CITIES:
        return CityTier("X", CITY_TIER_FACTORS["X"], f"{city} is a metro city (CGHS tier X)")
    if name in TIER_TWO_CITIES:
        return CityTier("Y", CITY_TIER_FACTORS["Y"], f"{city} is a tier-2 city (CGHS tier Y)")
    if name:
        return CityTier("Z", CITY_TIER_FACTORS["Z"], f"{city} is treated as a tier-3 city (CGHS tier Z)")
    if state:
        return CityTier("Y", CITY_TIER_FACTORS["Y"], f"{state}: state-wide tier Y default")
    return CityTier("Y", CITY_TIER_FACTORS["Y"], "All-India default (CGHS tier Y)")


def facility_factor(row: Hospital) -> tuple[float, str]:
    blob = " ".join(
        str(value or "").lower()
        for value in (row.hospital_category, row.care_type, row.ownership, row.name)
    )
    for keyword, factor in (
        ("diagnostic", FACILITY_FACTORS["diagnostic"]),
        ("imaging", FACILITY_FACTORS["imaging"]),
        ("scan", FACILITY_FACTORS["imaging"]),
        ("medical college", FACILITY_FACTORS["government"]),
        ("government", FACILITY_FACTORS["government"]),
        ("district hospital", FACILITY_FACTORS["government"]),
        ("civil hospital", FACILITY_FACTORS["government"]),
        ("municipal", FACILITY_FACTORS["government"]),
        ("trust", FACILITY_FACTORS["trust"]),
        ("charitable", FACILITY_FACTORS["charitable"]),
        ("clinic", FACILITY_FACTORS["clinic"]),
        ("nursing home", FACILITY_FACTORS["clinic"]),
        ("private", FACILITY_FACTORS["private"]),
        ("hospital", 1.10),
    ):
        if keyword in blob:
            return factor, f"facility type matched “{keyword}”"
    return FACILITY_FACTORS["unknown"], "facility type not published — neutral factor"


def _round(amount: float) -> float:
    """Round to a presentable rupee value (never below ₹10)."""
    if amount >= 5000:
        return float(round(amount / 100.0) * 100)
    if amount >= 500:
        return float(round(amount / 10.0) * 10)
    return float(max(10, round(amount)))


def _speciality_term(service: dict | None) -> str | None:
    return national_benchmark_service.SPECIALITY_HINTS.get(
        ((service or {}).get("category") or "").upper()
    )


def _directions_url(row: Hospital) -> str:
    if row.lat is not None and row.lon is not None:
        return f"https://www.google.com/maps/dir/?api=1&destination={row.lat},{row.lon}"
    query = " ".join(filter(None, [row.name, row.city, row.state]))
    from urllib.parse import quote_plus

    return f"https://www.google.com/maps/search/?api=1&query={quote_plus(query)}"


def _facility_query(*, state: str | None, city: str | None, speciality: str | None,
                    q: str | None):
    conditions = []
    if state:
        conditions.append(func.lower(Hospital.state) == state.strip().lower())
    if city:
        conditions.append(func.lower(Hospital.city) == city.strip().lower())
    if q:
        pattern = f"%{q.strip()}%"
        conditions.append(or_(Hospital.name.ilike(pattern), Hospital.city.ilike(pattern)))
    if speciality:
        conditions.append(
            func.lower(func.cast(Hospital.specialties, String)).like(f"%{speciality}%")
        )
    return conditions


def _facilities(db: Session, *, state: str | None, city: str | None, service: dict | None,
                q: str | None, limit: int) -> tuple[int, int, list[Hospital]]:
    """Return (facilities in the area, facilities matching the service speciality, rows).

    Speciality-matching facilities are listed first, then the rest of the area fills the
    remainder, so a cost answer is never blank just because a hospital did not tag its
    specialities. Both counts are reported so the UI never conflates them.
    """
    speciality = _speciality_term(service)
    area_conditions = _facility_query(state=state, city=city, speciality=None, q=q)
    area_total = db.scalar(
        select(func.count()).select_from(Hospital).where(*area_conditions)
    ) or 0
    matched_total = 0
    matched: list[Hospital] = []
    if speciality:
        speciality_conditions = _facility_query(state=state, city=city, speciality=speciality, q=q)
        matched_total = db.scalar(
            select(func.count()).select_from(Hospital).where(*speciality_conditions)
        ) or 0
        matched = list(db.scalars(
            select(Hospital).where(*speciality_conditions)
            .order_by(Hospital.name.asc()).limit(limit)
        ).all())
    if len(matched) < limit and area_total > len(matched):
        seen = {row.id for row in matched}
        extra = db.scalars(
            select(Hospital).where(*area_conditions)
            .order_by(Hospital.name.asc()).limit(limit + len(seen) + 50)
        ).all()
        for row in extra:
            if len(matched) >= limit:
                break
            if row.id not in seen:
                matched.append(row)
    return int(area_total), int(matched_total), matched


def _largest_city(db: Session, state: str) -> str | None:
    """Biggest listed city in a state — used to pick a fair tier for a state-wide estimate."""
    row = db.execute(
        select(Hospital.city, func.count().label("n"))
        .where(func.lower(Hospital.state) == state.strip().lower())
        .where(Hospital.city.is_not(None))
        .group_by(Hospital.city)
        .order_by(func.count().desc())
        .limit(1)
    ).first()
    return row[0] if row else None


def estimate(
    db: Session,
    service: Service | None,
    *,
    state: str | None = None,
    city: str | None = None,
    q: str | None = None,
    limit: int = 12,
) -> dict[str, Any]:
    """Modelled per-facility indicative cost for one protocol in one place.

    Returns ``status = "no_benchmark"`` (with no amount) when CGHS/PM-JAY publish nothing
    comparable for that protocol — the model never borrows a different procedure's rate.
    """
    service_dict = service_to_dict(service) if service else None
    benchmark = national_benchmark_service.benchmark_for_service(db, service_dict, limit=1)
    tier_city = city
    tier_basis_city = False
    if not city and state:
        # A state-wide number needs one tier: use the state's largest listed city and say so.
        tier_city = _largest_city(db, state)
        tier_basis_city = bool(tier_city)
    tier = city_tier(tier_city, state)
    if tier_basis_city:
        tier = type(tier)(
            tier.tier, tier.factor, f"{state}: tier of the state's largest listed city ({tier_city})"
        )
    total, matched_total, rows = _facilities(
        db, state=state, city=city, service=service_dict, q=q, limit=limit
    )

    base = {
        "service": service_dict,
        "scope": "city" if city else ("state" if state else "national"),
        "city": city or None,
        "state": state or None,
        "facilities_total": total,
        "facilities_matched": matched_total,
        "city_tier": {
            "tier": tier.tier,
            "factor": tier.factor,
            "basis": tier.basis,
        },
        "label": "modelled_estimate",
        "label_text": MODELLED_LABEL,
        "directory_note": (
            "Facility rows come from the ingested AIKosh/NIHFW national directory. "
            "The amount is a model output, not a price the facility published."
        ),
    }

    if not benchmark.get("available") or not benchmark.get("rows"):
        return {
            **base,
            "status": "no_benchmark",
            "benchmark": benchmark,
            "summary": None,
            "facilities": [],
            "message": (
                "CGHS/PM-JAY publish no comparable schedule row for this exact protocol, so "
                "PulseLine cannot model a cost for it. It will not borrow another procedure's rate."
            ),
        }

    schedule = benchmark["rows"][0]
    schedule_amount = float(schedule["amount"])
    facilities = []
    for row in rows:
        factor, basis = facility_factor(row)
        point = schedule_amount * tier.factor * factor
        facilities.append({
            "id": row.id,
            "name": row.name,
            "city": row.city,
            "state": row.state,
            "address": row.address,
            "phone": row.phone,
            "hospital_category": row.hospital_category,
            "ownership": row.ownership,
            "accreditation": row.accreditation,
            "specialties": (row.specialties or [])[:5],
            "geo_precision": row.geo_precision,
            "lat": row.lat,
            "lon": row.lon,
            "directions_url": _directions_url(row),
            "source_url": row.source_url,
            "source_name": row.source_name,
            "verification_label": "Unverified directory listing",
            "has_published_price": False,
            "modelled_amount": _round(point),
            "modelled_min": _round(point * (1 - SPREAD)),
            "modelled_max": _round(point * (1 + SPREAD)),
            "modelled_basis": (
                f"{schedule['code']} {schedule['amount']:,.0f} × tier {tier.tier} "
                f"{tier.factor:g} × facility {factor:g} ({basis})"
            ),
            "price_nature": "modelled_estimate",
            "label_text": MODELLED_LABEL,
        })

    facilities.sort(key=lambda item: item["modelled_amount"])
    amounts = [item["modelled_amount"] for item in facilities]
    summary = None
    if amounts:
        # Range = cheapest facility's low band to the priciest facility's high band, so a city
        # where every listed facility is a government hospital still shows a real uncertainty.
        summary = {
            "minimum": min(item["modelled_min"] for item in facilities),
            "expected": _round(sum(amounts) / len(amounts)),
            "maximum": max(item["modelled_max"] for item in facilities),
            "facilities_used": len(amounts),
            "method": "cghs_pmjay_schedule × city_tier × facility_type",
            "band_percent": round(SPREAD * 100),
        }

    return {
        **base,
        "status": "modelled",
        "benchmark": {"schedule_row": schedule, "note": benchmark.get("note")},
        "summary": summary,
        "facilities": facilities,
        "message": None,
    }
