#!/usr/bin/env python3
"""Ingest Indian hospital-directory and medical-rate data into the existing PulseLine DB.

Why this script exists
----------------------
PulseLine already has a working storage layer: SQLAlchemy + ``DATABASE_URL`` and the
``providers`` / ``pricing_records`` tables for the curated Bhopal dataset.  This ETL does **not**
create a second database.  It adds two tables to that same database:

* ``hospitals``      – all-India geocoded hospital directory rows
* ``medical_rates``  – normalised CGHS / PM-JAY / provider-published reference rates

The curated ``providers`` and ``pricing_records`` tables are left untouched: a national directory
row must not silently become a price-comparable Bhopal provider.

Usage
-----
    cd /path/to/PulseLine
    DATABASE_URL='postgresql+psycopg://...' python scripts/ingest_healthcare_data.py

    # Offline / reproducible run from files already in ./data/raw
    python scripts/ingest_healthcare_data.py --skip-download

    # Only write the cleaned backups and print the report
    python scripts/ingest_healthcare_data.py --skip-download --dry-run

Every source URL is listed in ``SOURCES``. Login/CAPTCHA/reference-only sources are skipped and
printed with the exact manual action instead of being silently ignored.  ``--allow-mirrors`` may
use the documented public mirror when a government host is unreachable from the runner; the row's
``source_url`` remains the official URL and the mirror is recorded in the manifest.

No credential is hardcoded.  The database URL, and an optional ``REDIS_URL``, come only from the
environment.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import re
import sys
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import httpx  # noqa: E402
from sqlalchemy import inspect  # noqa: E402
from sqlalchemy.dialects.postgresql import insert as pg_insert  # noqa: E402
from sqlalchemy.dialects.sqlite import insert as sqlite_insert  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.core.database import SessionLocal, engine  # noqa: E402
from app.models import Hospital, MedicalRate  # noqa: E402

TODAY = date.today().isoformat()
CATEGORIES = ("consultation", "lab_test", "imaging_scan", "surgery", "room_rent")

TIER_MULTIPLIERS = {"X": 1.00, "Y": 0.90, "Z": 0.80}
ACCREDITATION_MULTIPLIERS = {"non_nabh": 0.85, "nabh": 1.00, "super_speciality": 1.15}
WARD_MULTIPLIERS = {"general": 0.95, "semi_private": 1.00, "private": 1.05}

TIER_CITY = "Y"           # Bhopal is a Tier-2 (Y) city in the supplied policy
DEFAULT_ACCREDITATION = "nabh"
DEFAULT_WARD = "semi_private"


@dataclass(frozen=True)
class Source:
    key: str
    name: str
    url: str
    filename: str
    kind: str
    requires_login: bool = False
    reference_only: bool = False
    note: str = ""
    mirror_url: str | None = None
    ingest: bool = True


SOURCES: tuple[Source, ...] = (
    Source(
        "aikosh_hospitals",
        "AIKosh National Hospital Directory (geo-coded)",
        "https://aikosh.indiaai.gov.in/home/datasets/details/national_hospital_directory_with_geo_code_and_additional_parameters_updated_till_last_month.html",
        "hospital_directory.csv",
        "hospital_csv",
        note="Govt of India / NIHFW directory. 9.86 MB, geocoded, updated monthly.",
        mirror_url="https://raw.githubusercontent.com/saiuday07/hospital-accessibility/main/data/raw/hospital_directory.csv",
    ),
    Source(
        "dataful_hmis",
        "Dataful HMIS Public Health Facilities",
        "https://dataful.in/datasets/24760/",
        "dataful_hmis.csv",
        "hospital_csv",
        note="Publishes 46,498 district-level facility COUNTS, not individual facility names/coordinates. No hospital row can be created without inventing one.",
        ingest=False,
    ),
    Source(
        "kaggle_hospitals",
        "Kaggle Hospitals in India",
        "https://www.kaggle.com/datasets/fringewidth/hospitals-in-india",
        "kaggle_hospitals.csv",
        "hospital_csv",
        requires_login=True,
        note="Kaggle login/CAPTCHA. Download manually into data/raw/kaggle_hospitals.csv.",
    ),
    Source(
        "kaggle_readmission",
        "Kaggle India Hospital Readmission Dataset 2015–2024",
        "https://www.kaggle.com/datasets/digutlaranjithkumar/india-hospital-readmission-dataset-20152024",
        "kaggle_readmission.csv",
        "reference_csv",
        requires_login=True,
        note="Synthetic billing calibrated to tiers/PM-JAY, not an official rate schedule. Never ingest synthetic prices as verified rates.",
        ingest=False,
    ),
    Source(
        "abdm_hfr",
        "ABDM HFR API documentation (schema/nearby reference)",
        "https://docs.abdm.gov.in/docs/hiecm/v3/registries/nhpr/hfr",
        "abdm_hfr.html",
        "reference_html",
        reference_only=True,
        note="API schema/reference only. Authenticated HFR access is required for records; no bulk file is published here.",
        ingest=False,
    ),
    Source(
        "cghs_master",
        "CGHS Revised Rates (effective 13 Oct 2025, 2,584 procedures)",
        "https://delhijalboard.delhi.gov.in/sites/default/files/Jalboard/universal-tab/new_cghs_rates_applicable.pdf",
        "cghs_rate_2025.pdf",
        "cghs_pdf",
        note="Official 03.10.2025 OM, Annexure-I. The public copy used here contains the Tier I rate table.",
        mirror_url="https://raw.githubusercontent.com/adityathakareee/policy-to-patient/ui-redesign-stitch/data/rates/source/cghs_rate.pdf",
    ),
    Source(
        "cghs_lookup",
        "CGHS Rates Quick-Lookup Portal",
        "https://cghshospitals.com/rates",
        "cghs_lookup.html",
        "reference_html",
        reference_only=True,
        note="HTML lookup for the same 2,584 procedures; duplicate of the master PDF, no downloadable dataset.",
        ingest=False,
    ),
    Source(
        "cghs_radiology",
        "CGHS Radiology & Imaging Rates",
        "https://medicaldialogues.in/pdf_upload/cghs-rates-radiology-212281.pdf",
        "cghs_radiology_2023.pdf",
        "cghs_radiology_pdf",
        note="36 radiological investigations; PDF table.",
    ),
    Source(
        "cghs_bhopal",
        "CGHS Bhopal Rate List (2024, updated 01 Feb 2024)",
        "https://www.spab.ac.in/pdf/2025/CGHS_Rates2024Bhopal.pdf",
        "cghs_bhopal_2024.pdf",
        "cghs_bhopal_pdf",
        note="Bhopal-specific legacy schedule; place the PDF in data/raw if the host blocks automated download.",
    ),
    Source(
        "pmjay_hbp2022",
        "PM-JAY HBP 2022 Master (1,949 packages)",
        "https://www.bestworstinsurance.com/in/documents/pmjay-package-list-hbp-2022",
        "hbp_package_rates.csv",
        "pmjay_csv",
        note="NHA HBP 2022 package master. CSV is a public extraction of the official PDF; original official URL: https://nha.gov.in/strapi/uploads/HBP_2022_14bf060cbb.pdf",
        mirror_url="https://raw.githubusercontent.com/Vybhav72954/access-gate/main/data/reference/hbp_package_rates.csv",
    ),
)


# ----------------------------------------------------------------------------- small utilities
def clean_text(value: Any, max_len: int | None = None) -> str | None:
    if value is None:
        return None
    text = str(value).replace("\\n", " ").replace("\u00a0", " ")
    text = re.sub(r"\s+", " ", text).strip(" \t\r\n,;|-")
    if text.lower() in {"", "0", "na", "n/a", "none", "null", "error", "-"}:
        return None
    return text[:max_len] if max_len else text


def as_int(value: Any) -> int | None:
    text = clean_text(value)
    if not text:
        return None
    match = re.search(r"-?\d+", text.replace(",", ""))
    return int(match.group()) if match else None


def as_float(value: Any) -> float | None:
    text = clean_text(value)
    if not text:
        return None
    text = text.replace("₹", "").replace("Rs.", "").replace("Rs", "").replace(",", "").strip()
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    return float(match.group()) if match else None


def parse_money_tokens(text: str) -> list[int]:
    """Return integer rupee amounts, ignoring dates like 1.02.2024 and slash forms."""
    values: list[int] = []
    for match in re.finditer(r"(?<![\w/.])(\d{1,3}(?:,\d{3})+|\d+)(?![\w/.])", text):
        digits = match.group(1).replace(",", "")
        if len(digits) > 7:
            continue
        values.append(int(digits))
    return values


def parse_coordinates(value: Any) -> tuple[float | None, float | None, str]:
    raw_text = "" if value is None else str(value).strip()
    if raw_text.lower() == "error":
        return None, None, "unparseable"
    text = clean_text(value)
    if not text:
        return None, None, "missing"
    parts = re.split(r"\s*,\s*", text)
    if len(parts) != 2:
        return None, None, "unparseable"
    try:
        lat, lon = float(parts[0]), float(parts[1])
    except ValueError:
        return None, None, "unparseable"
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None, None, "out_of_range"
    if lat == 0 and lon == 0:
        return None, None, "null_island"
    # This source is an India-only directory. Keep the hospital row for text search,
    # but never publish a coordinate outside India's mainland/island bounding envelope.
    # Includes Lakshadweep and Andaman & Nicobar Islands.
    if not (6.0 <= lat <= 38.5 and 68.0 <= lon <= 98.5):
        return None, None, "outside_india"
    return round(lat, 7), round(lon, 7), "source_coordinates"


def list_from_text(value: Any, limit: int = 100) -> list[str]:
    text = clean_text(value)
    if not text:
        return []
    parts = re.split(r"[;,|]", text)
    return [p.strip() for p in parts if clean_text(p)][:limit]


def money(value: float) -> float:
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def redact_database_url(url: str) -> str:
    try:
        parts = urlsplit(url)
        if parts.password:
            netloc = f"{parts.username}:***@{parts.hostname}"
            if parts.port:
                netloc += f":{parts.port}"
            return f"{parts.scheme}://{netloc}{parts.path}"
    except Exception:
        pass
    return url


# ----------------------------------------------------------------------------- source handling
@dataclass
class SourceOutcome:
    key: str
    name: str
    url: str
    status: str
    detail: str
    path: str | None = None
    retrieved_via: str | None = None
    sha256: str | None = None


def _download(url: str, destination: Path, timeout: float = 90) -> tuple[bool, str]:
    headers = {
        "User-Agent": "PulseLine-ETL/1.0 (+https://pulseline-seven.vercel.app; data ingestion)",
        "Accept": "*/*",
    }
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True, headers=headers) as client:
            with client.stream("GET", url) as response:
                if response.status_code != 200:
                    return False, f"HTTP {response.status_code}"
                content_type = response.headers.get("content-type", "")
                if "text/html" in content_type and destination.suffix.lower() in {".csv", ".pdf"}:
                    return False, f"unexpected content-type {content_type}"
                destination.parent.mkdir(parents=True, exist_ok=True)
                tmp = destination.with_suffix(destination.suffix + ".part")
                size = 0
                with tmp.open("wb") as handle:
                    for chunk in response.iter_bytes(1024 * 256):
                        size += len(chunk)
                        if size > 200 * 1024 * 1024:
                            return False, "file exceeds 200 MB safety limit"
                        handle.write(chunk)
                if size == 0:
                    tmp.unlink(missing_ok=True)
                    return False, "empty response"
                tmp.replace(destination)
                return True, f"{size} bytes ({content_type or 'unknown type'})"
    except Exception as exc:  # network/TLS/anti-bot
        return False, f"{type(exc).__name__}: {str(exc)[:180]}"


def resolve_sources(raw_dir: Path, allow_download: bool, allow_mirrors: bool) -> list[SourceOutcome]:
    raw_dir.mkdir(parents=True, exist_ok=True)
    outcomes: list[SourceOutcome] = []
    for source in SOURCES:
        path = raw_dir / source.filename
        if source.requires_login:
            outcomes.append(SourceOutcome(source.key, source.name, source.url, "skipped_login",
                                          f"{source.note} Manual action: download to {path}."))
            continue
        if source.reference_only:
            outcomes.append(SourceOutcome(source.key, source.name, source.url, "skipped_reference_only",
                                          source.note))
            continue
        if not source.ingest:
            outcomes.append(SourceOutcome(source.key, source.name, source.url, "skipped_not_ingestible",
                                          source.note))
            continue
        if path.exists() and path.stat().st_size > 0:
            outcomes.append(SourceOutcome(
                source.key, source.name, source.url, "local",
                f"Using {path.name}; no network call.", str(path), "local",
                sha256_file(path),
            ))
            continue
        if not allow_download:
            outcomes.append(SourceOutcome(source.key, source.name, source.url, "skipped_no_local",
                                          f"Missing {path}; run without --skip-download or place it manually."))
            continue

        ok, detail = _download(source.url, path)
        via = "official_url"
        if not ok and allow_mirrors and source.mirror_url:
            mirror_detail = detail
            ok, detail = _download(source.mirror_url, path)
            via = "public_mirror"
            if ok:
                detail = f"official URL failed ({mirror_detail}); {detail}"
        if ok:
            outcomes.append(SourceOutcome(source.key, source.name, source.url, "downloaded",
                                          detail, str(path), via, sha256_file(path)))
        else:
            outcomes.append(SourceOutcome(source.key, source.name, source.url, "skipped_download",
                                          f"{detail}. Manual action: download to {path}."))
    return outcomes


# ----------------------------------------------------------------------------- normalisation
def classify_rate(name: str, specialty: str, code: str) -> str:
    text = f"{name} {specialty}".lower()
    if re.search(r"\b(room|ward|icu|iccu|nicu|picu|hdu|day care|nursing care|bed charge)\b", text):
        return "room_rent"
    if "consult" in text or re.search(r"\bopd\b", text):
        return "consultation"
    if any(term in text for term in ("laborator", "patholog", "oncology investigation", "genetic")):
        return "lab_test"
    if any(term in text for term in (
        "radiolog", "imaging", "nuclear medicine", "cardiology investigation",
        "neurology investigation", "pulmonology investigation", "ophthalmology investigation",
        "eeg", "ecg", "echo", "doppler", "scan", "x-ray", "x ray", "mammograph",
    )):
        return "imaging_scan"
    return "surgery"


def rate_unit(category: str, name: str) -> str:
    lowered = name.lower()
    if category == "room_rent":
        return "per day"
    if "per day" in lowered or "/day" in lowered:
        return "per day"
    if category == "consultation":
        return "per consultation"
    if category in {"lab_test", "imaging_scan"}:
        return "per test"
    return "per procedure"


def multipliers_for(code: str, category: str, policy: str,
                    tier: str = TIER_CITY, accreditation: str = DEFAULT_ACCREDITATION,
                    ward: str = DEFAULT_WARD) -> tuple[float, float, float, float]:
    """Return amount and the three applied multipliers.

    CGHS rule 2(e): consultations, investigations and day-care/minor procedures do not vary by
    ward. Provider-published prices and the exact room-rent table are not multiplied at all.
    """
    if policy != "cghs_2025_reference":
        return 1.0, 1.0, 1.0, 1.0
    tier_mult = TIER_MULTIPLIERS[tier]
    acc_mult = ACCREDITATION_MULTIPLIERS[accreditation]
    ward_applicable = category == "surgery"
    ward_mult = WARD_MULTIPLIERS[ward] if ward_applicable else 1.0
    return tier_mult, acc_mult, ward_mult, tier_mult * acc_mult * ward_mult


def build_rate(*, source_name: str, source_url: str, code: str, procedure_name: str,
               category: str, base_amount: float, specialty: str | None = None,
               policy: str = "cghs_2025_reference", source_amounts: dict | None = None,
               inclusions: str | None = None, notes: str | None = None,
               unit: str | None = None, city_tier: str = TIER_CITY,
               accreditation: str = DEFAULT_ACCREDITATION,
               ward: str = DEFAULT_WARD) -> dict:
    base = money(base_amount)
    tier_mult, acc_mult, ward_mult, total_mult = multipliers_for(
        code, category, policy, city_tier, accreditation, ward)
    amount = base if policy != "cghs_2025_reference" else money(base * total_mult)
    return {
        "id": uuid.uuid4().hex,
        "source_name": source_name,
        "source_url": source_url,
        "code": code.strip(),
        "procedure_name": procedure_name.strip(),
        "category": category,
        "specialty": clean_text(specialty, 160),
        "base_amount": base,
        "amount": amount,
        "currency": "INR",
        "unit": unit or rate_unit(category, procedure_name),
        "city_tier": city_tier,
        "accreditation": accreditation,
        "ward": ward,
        "tier_multiplier": tier_mult,
        "accreditation_multiplier": acc_mult,
        "ward_multiplier": ward_mult,
        "multiplier_policy": policy,
        "source_amounts": source_amounts or {},
        "inclusions": clean_text(inclusions, 2000),
        "notes": clean_text(notes, 2000),
        "is_indicative": True,
    }


# ----------------------------------------------------------------------------- parsers
def parse_hospital_csv(path: Path, source: Source, retrieved_at: str = TODAY) -> tuple[list[dict], dict]:
    rows: list[dict] = []
    invalid = {"missing_name": 0, "coordinates_missing": 0, "coordinates_unparseable": 0,
               "coordinates_out_of_range": 0, "coordinates_null_island": 0,
               "coordinates_outside_india": 0, "duplicate_external_id": 0,
               "implausible_beds": 0, "implausible_established_year": 0}
    seen: set[str] = set()
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
        reader = csv.DictReader(handle)
        for index, raw in enumerate(reader, start=1):
            name = clean_text(raw.get("Hospital_Name"), 240)
            if not name:
                invalid["missing_name"] += 1
                continue
            sr_no = clean_text(raw.get("Sr_No")) or str(index)
            external_id = f"{source.key}:{sr_no}"
            if external_id in seen:
                invalid["duplicate_external_id"] += 1
                continue
            seen.add(external_id)
            lat, lon, geo_precision = parse_coordinates(raw.get("Location_Coordinates"))
            if lat is None:
                invalid[f"coordinates_{geo_precision}"] += 1
            state = clean_text(raw.get("State"), 120)
            district = clean_text(raw.get("District"), 120)
            subdistrict = clean_text(raw.get("Subdistrict"), 120)
            town = clean_text(raw.get("Town"), 120)
            city = town or subdistrict or district or state
            address_parts = [clean_text(raw.get("Location")), clean_text(raw.get("Address_Original_First_Line")),
                             clean_text(raw.get("Subtown")), clean_text(raw.get("Village"))]
            address = ", ".join(dict.fromkeys(p for p in address_parts if p)) or None
            phone = (clean_text(raw.get("Telephone"), 80) or clean_text(raw.get("Mobile_Number"), 80)
                     or clean_text(raw.get("Emergency_Num"), 80))
            pincode_match = re.search(r"\b\d{6}\b", clean_text(raw.get("Pincode")) or "")
            pincode = pincode_match.group() if pincode_match else None
            beds = as_int(raw.get("Total_Num_Beds"))
            year = as_int(raw.get("Establised_Year"))
            # PostgreSQL INTEGER is 32-bit. The source contains at least one absurd
            # Total_Num_Beds value; keep the row but do not invent a usable bed count.
            if beds is not None and not (0 < beds <= 100_000):
                invalid["implausible_beds"] += 1
                beds = None
            if year is not None and not (1800 < year < 2100):
                invalid["implausible_established_year"] += 1
                year = None
            rows.append({
                "id": uuid.uuid4().hex,
                "external_id": external_id,
                "name": name,
                "hospital_category": clean_text(raw.get("Hospital_Category"), 80),
                "care_type": clean_text(raw.get("Hospital_Care_Type"), 80),
                "ownership": clean_text(raw.get("Ownership"), 80)
                             or clean_text(raw.get("Hospital_Care_Type"), 80),
                "address": address,
                "city": city,
                "district": district,
                "state": state,
                "pincode": pincode,
                "phone": phone,
                "emergency_phone": clean_text(raw.get("Emergency_Num"), 80),
                "email": clean_text(raw.get("Hospital_Primary_Email_Id"), 255),
                "website": clean_text(raw.get("Website"), 1000),
                "lat": lat,
                "lon": lon,
                "geo_precision": geo_precision,
                "specialties": list_from_text(raw.get("Specialties")),
                "facilities": list_from_text(raw.get("Facilities")),
                "accreditation": clean_text(raw.get("Accreditation"), 160),
                "beds": beds,
                "established_year": year,
                "source_name": source.name,
                "source_url": source.url,
                "source_retrieved_at": retrieved_at,
                "verification_status": "unverified_directory",
                "raw_payload": {
                    "sr_no": sr_no,
                    "discipline": clean_text(raw.get("Discipline_Systems_of_Medicine")),
                    "emergency_services": clean_text(raw.get("Emergency_Services")),
                    "state_id": clean_text(raw.get("State_ID")),
                    "district_id": clean_text(raw.get("District_ID")),
                    "source_file": path.name,
                },
            })
    return rows, invalid


def _clean_pdf_lines(page_text: str) -> list[str]:
    text = page_text.replace("CGHS rates for Tier I (X City)", "")
    text = re.sub(r"S-\d+/CGHS\(HQ\)/HEC/2024\(PartI\) I/\d+/2025", "", text, flags=re.I)
    text = re.sub(r"5-16/CGHS\(HQ\)/HEC/2024\(PartI\) I/3807087/2025", "", text, flags=re.I)
    text = re.sub(r"Sr\.\s*\nNo\s*\nCGHS\s*\nCode CGHS TREATMENT PROCEDURE/INVESTIGATION LIST\s*"
                  r"\nRates for Semi-Private Ward\s*\nSpeciality Classification Non-\s*"
                  r"\nNABH NABH Super\s*\nSpeciality", "", text)
    return [line.strip() for line in text.splitlines() if line.strip()]


def parse_cghs_pdf(path: Path, source: Source) -> tuple[list[dict], dict]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    page_texts: list[str] = []
    for page in reader.pages:
        text = page.extract_text() or ""
        if "TREATMENT PROCEDURE/INVESTIGATION LIST" in text or "Tier I (X City)" in text:
            page_texts.append("\n".join(_clean_pdf_lines(text)))
    text = "\n".join(page_texts)
    starts = list(re.finditer(
        r"(?m)^\s*(\d{1,4})\s+([A-Z]{2,4}\s?\d{2,5}(?:/\d+)?[A-Z]?)\s+", text))
    rows: list[dict] = []
    invalid = {"no_rates": 0, "bad_name": 0, "duplicate": 0}
    seen: set[tuple[str, str]] = set()
    for index, match in enumerate(starts):
        segment = text[match.end(): starts[index + 1].start() if index + 1 < len(starts) else len(text)]
        flat = " ".join(line.strip() for line in segment.splitlines() if line.strip())
        numbers = parse_money_tokens(flat)
        if len(numbers) < 3:
            invalid["no_rates"] += 1
            continue
        # Rates are the last three numbers; everything before is the procedure name.
        rate_matches = list(re.finditer(r"(?<![\w/.])(\d{1,3}(?:,\d{3})+|\d+)(?![\w/.])", flat))
        last_three = rate_matches[-3:]
        non_nabh = int(last_three[0].group(1).replace(",", ""))
        nabh = int(last_three[1].group(1).replace(",", ""))
        super_speciality = int(last_three[2].group(1).replace(",", ""))
        if not (0 < nabh < 10_000_000):
            invalid["no_rates"] += 1
            continue
        name = flat[:last_three[0].start()].strip(" -–|")
        specialty = flat[last_three[2].end():].strip(" -–|")
        name = re.sub(r"\s+", " ", name)
        if len(name) < 3:
            invalid["bad_name"] += 1
            continue
        code = match.group(2).replace(" ", "")
        key = (code, name.lower())
        if key in seen:
            invalid["duplicate"] += 1
            continue
        seen.add(key)
        category = classify_rate(name, specialty, code)
        rows.append(build_rate(
            source_name=source.name,
            source_url=source.url,
            code=code,
            procedure_name=name[:500],
            category=category,
            base_amount=float(nabh),
            specialty=specialty[:160],
            policy="cghs_2025_reference",
            source_amounts={
                "non_nabh_tier1_semi_private": non_nabh,
                "nabh_tier1_semi_private": nabh,
                "super_speciality_tier1_semi_private": super_speciality,
                "tier": "X",
                "ward": "semi_private",
            },
            notes="CGHS OM 03.10.2025, effective 13.10.2025. Base is the NABH Tier-I semi-private rate; Bhopal default applies Tier Y ×0.90.",
        ))
    return rows, invalid


def parse_cghs_radiology_pdf(path: Path, source: Source) -> tuple[list[dict], dict]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    rows: list[dict] = []
    invalid = {"no_rates": 0}
    seen: set[str] = set()
    line_pattern = re.compile(r"^\s*\d{1,3}\s+([\d/]{1,8})\s+(.+?)\s+([\d,]+)\s+([\d,]+)\s*$")
    for page in reader.pages:
        for line in (page.extract_text() or "").splitlines():
            match = line_pattern.match(line)
            if not match:
                continue
            code, name, nabh, non_nabh = match.groups()
            name = clean_text(name, 500)
            if not name:
                invalid["no_rates"] += 1
                continue
            key = f"{code}:{name.lower()}"
            if key in seen:
                continue
            seen.add(key)
            rows.append(build_rate(
                source_name=source.name, source_url=source.url, code=f"RAD-{code}",
                procedure_name=name, category="imaging_scan", base_amount=float(nabh.replace(",", "")),
                specialty="Radiology & Imaging", policy="cghs_2025_reference",
                source_amounts={"nabh": int(nabh.replace(",", "")),
                                 "non_nabh": int(non_nabh.replace(",", ""))},
                notes="CGHS radiology OM dated 19.06.2023; Bhopal default applies Tier Y.",
            ))
    return rows, invalid


def parse_cghs_bhopal_pdf(path: Path, source: Source) -> tuple[list[dict], dict]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    rows: list[dict] = []
    invalid = {"no_rates": 0}
    seen: set[str] = set()
    pattern = re.compile(r"^\s*(\d{1,4})\s+(.+?)\s+([\d,]+)(?:\s*\([^)]*\))?\s+([\d,]+)(?:\s*\([^)]*\))?\s*$")
    for page in reader.pages:
        for line in (page.extract_text() or "").splitlines():
            match = pattern.match(line)
            if not match:
                continue
            serial, name, non_nabh, nabh = match.groups()
            name = clean_text(name, 500)
            if not name or re.fullmatch(r"[A-Z &/.-]{6,}", name):
                invalid["no_rates"] += 1
                continue
            code = f"BPL-{int(serial):04d}"
            if code in seen:
                continue
            seen.add(code)
            rows.append(build_rate(
                source_name=source.name, source_url=source.url, code=code,
                procedure_name=name,
                category=classify_rate(name, "Bhopal CGHS", code),
                base_amount=float(nabh.replace(",", "")),
                specialty="Bhopal CGHS schedule", policy="cghs_2025_reference",
                source_amounts={"non_nabh": int(non_nabh.replace(",", "")),
                                 "nabh": int(nabh.replace(",", ""))},
                notes="Bhopal-specific 2024 schedule. City tier is already Y; the tier multiplier is applied once.",
            ))
    return rows, invalid


def parse_pmjay_csv(path: Path, source: Source) -> tuple[list[dict], dict]:
    rows: list[dict] = []
    invalid = {"missing_name": 0, "missing_amount": 0, "duplicate": 0}
    seen: set[tuple[str, str]] = set()
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
        for raw in csv.DictReader(handle):
            code = clean_text(raw.get("package_code"), 60)
            name = clean_text(raw.get("package_name"), 500)
            amount = as_float(raw.get("package_amount_rs"))
            if not code or not name:
                invalid["missing_name"] += 1
                continue
            if amount is None or amount <= 0:
                invalid["missing_amount"] += 1
                continue
            key = (code, name.lower())
            if key in seen:
                invalid["duplicate"] += 1
                continue
            seen.add(key)
            specialty = clean_text(raw.get("specialty_name"), 160)
            category = classify_rate(name, specialty or "", code)
            inclusions = " ".join(filter(None, [clean_text(raw.get("pre_investigations")),
                                                clean_text(raw.get("post_investigations"))]))
            rows.append(build_rate(
                source_name=source.name, source_url=source.url, code=code, procedure_name=name,
                category=category, base_amount=amount, specialty=specialty,
                policy="none_pmjay_national_package",
                source_amounts={"pmjay_national_package_amount": amount},
                inclusions=inclusions,
                city_tier="N",  # Schema enum: N = national PM-JAY package; no city multiplier applies.
                accreditation="not_applicable",
                ward="not_applicable",
                notes="PM-JAY HBP 2022 package amount retained exactly as published in the source extraction; no CGHS tier, accreditation, or ward multiplier is applied. Source mirror extraction; verify against the current official NHA HBP schedule before clinical or billing use.",
            ))
    return rows, invalid


def parse_provider_seed(path: Path) -> tuple[list[dict], dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    rows: list[dict] = []
    invalid = {"missing_price": 0, "duplicate": 0}
    seen: set[tuple[str, str]] = set()
    for record in data.get("records", []):
        amount = record.get("discounted_price") or record.get("standard_price")
        if not amount or float(amount) <= 0:
            invalid["missing_price"] += 1
            continue
        code = str(record.get("id") or hashlib.sha1(
            f"{record.get('provider_slug')}:{record.get('service_name_raw')}".encode()).hexdigest()[:12])
        name = clean_text(record.get("service_name_raw"), 500)
        if not name:
            invalid["missing_price"] += 1
            continue
        key = (code, name.lower())
        if key in seen:
            invalid["duplicate"] += 1
            continue
        seen.add(key)
        rows.append(build_rate(
            source_name="Bhopal provider published price lists",
            source_url=record.get("source_url") or "https://pulseline-seven.vercel.app",
            code=code, procedure_name=name,
            category=classify_rate(name, record.get("service_category") or "", code),
            base_amount=float(amount), specialty=record.get("service_category"),
            policy="none_provider_published",
            source_amounts={"standard_price": record.get("standard_price"),
                            "discounted_price": record.get("discounted_price")},
            inclusions=record.get("inclusions"),
            notes=f"Provider: {record.get('provider_slug')}; verification={record.get('verification_status')}; "
                  f"published price, not a scheme rate, so no tier/accreditation multiplier is applied.",
        ))
    return rows, invalid


def parse_provider_seed_hospitals(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = []
    for item in data.get("providers", []):
        name = clean_text(item.get("name"), 240)
        if not name:
            continue
        rows.append({
            "id": uuid.uuid4().hex,
            "external_id": f"pulse-seed:{item.get('slug')}",
            "name": name,
            "hospital_category": clean_text(item.get("category"), 80),
            "care_type": clean_text(item.get("provider_type"), 80),
            "ownership": clean_text(item.get("category"), 80),
            "address": clean_text(item.get("address"), 2000),
            "city": clean_text(item.get("city"), 120) or "Bhopal",
            "district": "Bhopal",
            "state": clean_text(item.get("state"), 120) or "Madhya Pradesh",
            "pincode": (re.search(r"462\d{3}", item.get("address") or "") or [None])[0] if item.get("address") else None,
            "phone": clean_text(item.get("phone"), 80),
            "emergency_phone": None,
            "email": None,
            "website": clean_text(item.get("website"), 1000),
            "lat": item.get("lat"),
            "lon": item.get("lon"),
            "geo_precision": item.get("geo_precision") or "unknown",
            "specialties": list_from_text(item.get("services_summary")),
            "facilities": [],
            "accreditation": None,
            "beds": None,
            "established_year": None,
            "source_name": "PulseLine curated Bhopal seed",
            "source_url": item.get("source_url") or "https://pulseline-seven.vercel.app",
            "source_retrieved_at": item.get("retrieved_at") or TODAY,
            "verification_status": "unverified_curated_seed",
            "raw_payload": {"slug": item.get("slug"), "listing_status": item.get("listing_status")},
        })
    return rows


def room_rent_rows(source: Source) -> list[dict]:
    """Annexure III Table 1, CGHS OM 03.10.2025."""
    exact = [
        ("ROOM-GEN", "General ward room charge", 1500, "general"),
        ("ROOM-SEMI", "Semi-private ward room charge", 3000, "semi_private"),
        ("ROOM-PRIVATE", "Private ward room charge", 4500, "private"),
        ("ROOM-ICU", "ICU/ICCU/NICU/PICU/HDU isolation ward charge", 5400, "icu"),
        ("ROOM-DAYCARE", "Day-care bed charge (6–8 hours)", 1500, "day_care"),
    ]
    rows = []
    for code, name, amount, ward in exact:
        rows.append(build_rate(
            source_name=source.name, source_url=source.url, code=code, procedure_name=name,
            category="room_rent", base_amount=float(amount), specialty="Ward/ICU charges",
            policy="exact_schedule", ward=ward,
            source_amounts={"published_room_charge": amount, "ward": ward},
            notes="CGHS Annexure III Table 1; ICU and day-care charges are uniform across ward entitlement.",
        ))
    return rows


# ----------------------------------------------------------------------------- persistence
def dedupe(rows: Iterable[dict], key_fields: tuple[str, ...]) -> tuple[list[dict], int]:
    seen: set[tuple] = set()
    unique: list[dict] = []
    dropped = 0
    for row in rows:
        key = tuple(row.get(field) for field in key_fields)
        if key in seen:
            dropped += 1
            continue
        seen.add(key)
        unique.append(row)
    return unique, dropped


def upsert(db, model, rows: list[dict], key_fields: tuple[str, ...], batch_size: int = 200) -> int:
    if not rows:
        return 0
    dialect = db.bind.dialect.name if db.bind is not None else engine.dialect.name
    insert_fn = sqlite_insert if dialect == "sqlite" else pg_insert
    update_fields = [col.name for col in model.__table__.columns
                     if col.name not in key_fields and col.name not in {"id", "created_at"}]
    total = 0
    for start in range(0, len(rows), batch_size):
        chunk = rows[start:start + batch_size]
        statement = insert_fn(model).values(chunk)
        statement = statement.on_conflict_do_update(
            index_elements=list(key_fields),
            set_={field: getattr(statement.excluded, field) for field in update_fields},
        )
        db.execute(statement)
        total += len(chunk)
    return total


def write_backup(path: Path, rows: list[dict]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
    return sha256_file(path)


def populate_cache(rate_rows: list[dict], hospital_rows: list[dict], summary: dict) -> dict:
    redis_url = os.environ.get("REDIS_URL")
    if not redis_url:
        return {"status": "not_configured", "reason": "REDIS_URL is not set; no cache keys written."}
    try:
        import redis  # type: ignore
    except ImportError:
        return {"status": "skipped", "reason": "REDIS_URL set but the redis package is not installed."}
    try:
        client = redis.Redis.from_url(redis_url, decode_responses=True)
        client.ping()
        by_city: dict[str, list[str]] = defaultdict(list)
        for hospital in hospital_rows:
            if hospital.get("city"):
                by_city[slug(hospital["city"])].append(hospital["external_id"])
        for city, ids in by_city.items():
            client.setex(f"hospitals:city:{city}", 86400, json.dumps(ids[:5000]))
        by_category: dict[str, list[str]] = defaultdict(list)
        for rate in rate_rows:
            by_category[rate["category"]].append(rate["code"])
        for category, codes in by_category.items():
            client.setex(f"rates:category:{category}", 86400, json.dumps(sorted(set(codes))))
        for rate in rate_rows:
            policy = rate["multiplier_policy"]
            for tier in TIER_MULTIPLIERS:
                for accreditation in ACCREDITATION_MULTIPLIERS:
                    _, _, _, multiplier = multipliers_for(
                        rate["code"], rate["category"], policy, tier, accreditation, DEFAULT_WARD)
                    amount = rate["base_amount"] if policy != "cghs_2025_reference" else money(rate["base_amount"] * multiplier)
                    key = f"estimate:{tier}:{accreditation}:{rate['code']}"
                    client.setex(key, 86400, str(amount))
        return {"status": "ok", "city_keys": len(by_city), "category_keys": len(by_category),
                "estimate_keys": len(rate_rows) * 9}
    except Exception as exc:
        return {"status": "failed", "reason": f"{type(exc).__name__}: {str(exc)[:180]}"}


# ----------------------------------------------------------------------------- report
def project_path(path: Path | str | None) -> str | None:
    if path is None:
        return None
    try:
        return str(Path(path).resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def print_report(summary: dict) -> None:
    print("\n" + "=" * 78)
    print("HEALTHCARE DATA INGESTION SUMMARY")
    print("=" * 78)
    print(f"Detected storage: {summary['storage']['backend']}")
    print(f"  database: {summary['storage']['database']}")
    print(f"  existing curated tables: {', '.join(summary['storage']['existing_tables']) or 'none'}")
    print(f"  new/ingestion tables:    {', '.join(summary['storage']['ingestion_tables'])}")
    print(f"  cache: {summary['cache']['status']} — {summary['cache'].get('reason', '')}")
    print(f"\nHospitals ingested: {summary['hospitals']['total']}")
    print(f"  Bhopal: {summary['hospitals']['bhopal']}")
    print(f"  all-India states/UTs: {summary['hospitals']['states']}")
    print(f"  with coordinates: {summary['hospitals']['with_coordinates']}")
    print(f"  sources: {json.dumps(summary['hospitals']['by_source'], ensure_ascii=False)}")
    print("\nMedical rates ingested: " + str(summary['rates']['total']))
    for category in CATEGORIES:
        print(f"  {category:14s}: {summary['rates']['by_category'].get(category, 0)}")
    print(f"  sources: {json.dumps(summary['rates']['by_source'], ensure_ascii=False)}")
    print(f"  Bhopal-default rows (Tier Y / NABH / semi-private): {summary['rates']['bhopal_default']}")
    print(f"  all rows is_indicative: {summary['rates']['all_indicative']}")

    print("\nSkipped URLs needing manual download / reference-only:")
    if not summary["skipped"]:
        print("  none")
    for item in summary["skipped"]:
        print(f"  - [{item['status']}] {item['name']}\n      {item['url']}\n      {item['detail']}")
    print("\nInvalid / missing rows:")
    for key, value in summary["invalid"].items():
        print(f"  {key}: {value}")
    print(f"\nProcessed backups: {summary['processed_dir']}")
    print(f"Manifest: {summary['manifest_path']}")
    print("=" * 78 + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--raw-dir", type=Path, default=ROOT / "data" / "raw")
    parser.add_argument("--processed-dir", type=Path, default=ROOT / "data" / "processed")
    parser.add_argument("--skip-download", action="store_true", help="Use only files already in data/raw")
    parser.add_argument("--allow-mirrors", action="store_true",
                        help="If a government host is unreachable, try the documented public mirror")
    parser.add_argument("--dry-run", action="store_true", help="Parse and write backups, but do not touch the DB")
    parser.add_argument("--limit-hospitals", type=int, default=0, help="Debug: cap parsed hospital rows")
    args = parser.parse_args(argv)

    settings = get_settings()
    raw_dir = args.raw_dir.resolve()
    processed_dir = args.processed_dir.resolve()
    processed_dir.mkdir(parents=True, exist_ok=True)

    outcomes = resolve_sources(raw_dir, not args.skip_download, args.allow_mirrors)
    by_key = {outcome.key: outcome for outcome in outcomes}

    hospital_rows: list[dict] = []
    rate_rows: list[dict] = []
    invalid: Counter = Counter()

    hospital_source = by_key["aikosh_hospitals"]
    if hospital_source.path:
        rows, bad = parse_hospital_csv(Path(hospital_source.path), SOURCES[0])
        hospital_rows.extend(rows)
        invalid.update({f"hospitals.{k}": v for k, v in bad.items()})
    if args.limit_hospitals > 0:
        hospital_rows = hospital_rows[:args.limit_hospitals]

    seed_hospitals = BACKEND / "app" / "data" / "seed" / "providers.json"
    if seed_hospitals.exists():
        hospital_rows.extend(parse_provider_seed_hospitals(seed_hospitals))

    cghs_source = by_key["cghs_master"]
    if cghs_source.path:
        rows, bad = parse_cghs_pdf(Path(cghs_source.path), SOURCES[5])
        rate_rows.extend(rows)
        invalid.update({f"rates.cghs.{k}": v for k, v in bad.items()})
        rate_rows.extend(room_rent_rows(SOURCES[5]))

    radiology_source = by_key["cghs_radiology"]
    if radiology_source.path:
        rows, bad = parse_cghs_radiology_pdf(Path(radiology_source.path), SOURCES[7])
        rate_rows.extend(rows)
        invalid.update({f"rates.radiology.{k}": v for k, v in bad.items()})

    bhopal_source = by_key["cghs_bhopal"]
    if bhopal_source.path:
        rows, bad = parse_cghs_bhopal_pdf(Path(bhopal_source.path), SOURCES[8])
        rate_rows.extend(rows)
        invalid.update({f"rates.bhopal.{k}": v for k, v in bad.items()})

    pmjay_source = by_key["pmjay_hbp2022"]
    if pmjay_source.path:
        rows, bad = parse_pmjay_csv(Path(pmjay_source.path), SOURCES[9])
        rate_rows.extend(rows)
        invalid.update({f"rates.pmjay.{k}": v for k, v in bad.items()})

    provider_prices = BACKEND / "app" / "data" / "seed" / "pricing_records.json"
    if provider_prices.exists():
        rows, bad = parse_provider_seed(provider_prices)
        rate_rows.extend(rows)
        invalid.update({f"rates.provider_seed.{k}": v for k, v in bad.items()})

    hospital_rows, duplicate_hospitals = dedupe(hospital_rows, ("external_id",))
    rate_rows, duplicate_rates = dedupe(rate_rows, ("source_name", "code", "procedure_name"))
    invalid["hospitals.duplicate_external_id"] += duplicate_hospitals
    invalid["rates.duplicate_key"] += duplicate_rates

    # Ensure every row has a category from the required five and a positive base amount.
    clean_rates = []
    for row in rate_rows:
        if row["category"] not in CATEGORIES:
            invalid["rates.unknown_category"] += 1
            continue
        if not row.get("base_amount") or row["base_amount"] <= 0:
            invalid["rates.missing_price"] += 1
            continue
        clean_rates.append(row)
    rate_rows = clean_rates

    hospital_path = processed_dir / "hospitals.jsonl.gz"
    rate_path = processed_dir / "medical_rates.jsonl.gz"
    hospital_sha = write_backup(hospital_path, hospital_rows)
    rate_sha = write_backup(rate_path, rate_rows)

    # Production ingestion must never bootstrap or mutate the database schema.
    # The required tables must already exist; schema changes are handled separately.
    existing_tables = sorted(inspect(engine).get_table_names()) if not args.dry_run else []
    required_tables = {"hospitals", "medical_rates"}
    missing_tables = sorted(required_tables - set(existing_tables))
    if not args.dry_run and missing_tables:
        raise RuntimeError(
            "Required ingestion table(s) are missing; refusing schema creation: "
            + ", ".join(missing_tables)
        )

    db_totals = {"hospitals": 0, "medical_rates": 0}
    if not args.dry_run:
        db = SessionLocal()
        try:
            db_totals["hospitals"] = upsert(db, Hospital, hospital_rows, ("external_id",))
            db_totals["medical_rates"] = upsert(db, MedicalRate, rate_rows,
                                                ("source_name", "code", "procedure_name"))
            # Commit both datasets together: either both imports succeed or neither does.
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    cache_summary = (
        {"status": "skipped", "reason": "Dry-run mode; no external cache writes performed."}
        if args.dry_run else populate_cache(rate_rows, hospital_rows, {})
    )

    bhopal = sum(1 for row in hospital_rows
                 if "bhopal" in f"{row.get('city') or ''} {row.get('district') or ''}".lower())
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "storage": {
            "backend": "SQLAlchemy " + ("SQLite" if settings.is_sqlite else "PostgreSQL"),
            "database": redact_database_url(settings.database_url),
            "existing_tables": [t for t in existing_tables
                                if t in {"providers", "pricing_records", "services", "pricing_sources"}],
            "ingestion_tables": ["hospitals", "medical_rates"],
            "database_rows": db_totals,
        },
        "cache": cache_summary,
        "hospitals": {
            "total": len(hospital_rows),
            "bhopal": bhopal,
            "states": len({row.get("state") for row in hospital_rows if row.get("state")}),
            "with_coordinates": sum(1 for row in hospital_rows if row.get("lat") is not None),
            "by_source": dict(Counter(row["source_name"] for row in hospital_rows)),
            "backup": project_path(hospital_path),
            "backup_sha256": hospital_sha,
        },
        "rates": {
            "total": len(rate_rows),
            "by_category": dict(Counter(row["category"] for row in rate_rows)),
            "by_source": dict(Counter(row["source_name"] for row in rate_rows)),
            "bhopal_default": sum(1 for row in rate_rows
                                  if row["multiplier_policy"] == "cghs_2025_reference"
                                  and row["city_tier"] == "Y" and row["accreditation"] == "nabh"),
            "all_indicative": all(row.get("is_indicative") is True for row in rate_rows),
            "backup": project_path(rate_path),
            "backup_sha256": rate_sha,
        },
        "sources": [{**outcome.__dict__, "path": project_path(outcome.path)}
                    for outcome in outcomes],
        "skipped": [{**outcome.__dict__, "path": project_path(outcome.path)}
                    for outcome in outcomes if outcome.status.startswith("skipped")],
        "invalid": dict(invalid),
        "processed_dir": project_path(processed_dir),
        "manifest_path": project_path(processed_dir / "manifest.json"),
    }
    (processed_dir / "manifest.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print_report(summary)
    return 0 if hospital_rows and rate_rows else 1


if __name__ == "__main__":
    raise SystemExit(main())
