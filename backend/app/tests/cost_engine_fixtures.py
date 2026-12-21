"""Deterministic in-memory feature rows for the cost-engine tests.

These rows are **test scaffolding only**. They are generated in memory, never written to the
database, never served by an endpoint, and never mixed with real pricing records. Their only
job is to prove the harness behaves correctly above and below the governance thresholds.
"""
from __future__ import annotations

import random

from app.ml.engine.feature_spec import ALL_FEATURES

PROTOCOLS = ("plain", "contrast", "screening")
CATEGORIES = ("imaging", "pathology", "procedure")
BODY_PARTS = ("head", "abdomen", "chest")


def synthetic_inr_rows(
    *,
    services: int = 30,
    per_service: int = 12,
    verified_ratio: float = 0.6,
    seed: int = 7,
) -> tuple[list[dict], list[float]]:
    """Rows whose price is a function of the schema's own features.

    The generator has to make a *fitted* model beat the median-by-procedure baseline, otherwise
    the "model is served" branch can never be exercised. It does that the way real price lists
    behave: contrast doubles the price, private facilities charge more, and stale entries drift
    upward. The baseline (median per procedure) cannot see any of those.
    """
    rng = random.Random(seed)
    rows: list[dict] = []
    targets: list[float] = []
    for service_index in range(services):
        # The service's own identity is deliberately not a model feature (see features.py), so the
        # price level is driven by the categories the schema *does* expose.
        base = 800.0 + 1500.0 * (service_index % len(CATEGORIES)) + 700.0 * (service_index % len(BODY_PARTS))
        for record_index in range(per_service):
            contrast = record_index % 3 == 1
            verified = rng.random() < verified_ratio
            provider_type = rng.choice(("hospital", "diagnostic_centre", "pathology_lab"))
            row = {
                "service_key": f"synthetic_{service_index:02d}",
                "service_category": CATEGORIES[service_index % len(CATEGORIES)],
                "body_part": BODY_PARTS[service_index % len(BODY_PARTS)],
                "protocol": PROTOCOLS[service_index % len(PROTOCOLS)],
                "contrast": int(contrast),
                "provider_type": provider_type,
                "provider_category": rng.choice(("private", "government_tertiary", "private_chain")),
                "source_type": "official_website" if verified else "third_party_directory",
                "verification_status": ("verified_official_web" if verified
                                        else "unverified_third_party"),
                "is_official": int(verified),
                "days_since_verified": rng.randint(0, 120),
                "price_discount_ratio": round(rng.uniform(0.7, 1.0), 4),
            }
            assert set(row) - {"service_key"} == set(ALL_FEATURES)
            facility_factor = {"hospital": 1.25, "diagnostic_centre": 1.0,
                               "pathology_lab": 0.75}[provider_type]
            staleness = 1.0 + 0.004 * row["days_since_verified"]
            price = base * (2.4 if contrast else 1.0) * facility_factor * staleness \
                * rng.uniform(0.98, 1.02)
            rows.append(row)
            targets.append(round(price, 2))
    return rows, targets


def below_threshold_rows() -> tuple[list[dict], list[float]]:
    """74 rows across 30 procedures — the current production shape."""
    rows, targets = synthetic_inr_rows(services=30, per_service=3)
    return rows[:74], targets[:74]
