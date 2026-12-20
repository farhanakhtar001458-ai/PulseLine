from __future__ import annotations

import csv
import importlib.util
import sys
from pathlib import Path

from sqlalchemy import func, select

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("ingest_healthcare_data", ROOT / "scripts" / "ingest_healthcare_data.py")
assert SPEC and SPEC.loader
etl = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = etl  # dataclass() looks the module up while exec_module() runs
SPEC.loader.exec_module(etl)


def test_bhopal_default_multipliers_and_non_ipd_exception():
    lab = etl.build_rate(source_name="CGHS", source_url="https://example.gov/cghs.pdf",
                         code="LB001", procedure_name="Urine Routine", category="lab_test",
                         base_amount=100)
    assert lab["base_amount"] == 100
    assert lab["amount"] == 90  # Tier Y 0.90; no ward multiplier for a lab test
    assert lab["tier_multiplier"] == 0.90
    assert lab["ward_multiplier"] == 1.0
    assert lab["is_indicative"] is True

    surgery = etl.build_rate(source_name="CGHS", source_url="https://example.gov/cghs.pdf",
                             code="CP001", procedure_name="PTCA", category="surgery",
                             base_amount=97000, ward="general")
    assert surgery["ward_multiplier"] == 0.95
    assert surgery["amount"] == round(97000 * 0.90 * 0.95, 2)

    quote = etl.build_rate(source_name="Provider", source_url="https://example.com/list",
                           code="PR-1", procedure_name="MRI Head", category="imaging_scan",
                           base_amount=4098, policy="none_provider_published")
    assert quote["amount"] == 4098
    assert quote["tier_multiplier"] == 1.0


def test_classifier_uses_word_boundaries_for_icu():
    assert etl.classify_rate("Reticulocyte Count", "Laboratory Investigation", "LB014") == "lab_test"
    assert etl.classify_rate("ICU/ICCU/NICU charges", "Critical Care", "CC001") == "room_rent"
    assert etl.classify_rate("Consultation OPD", "Consultation", "CN001") == "consultation"
    assert etl.classify_rate("MRI Brain", "Radiological Investigation", "RI030") == "imaging_scan"
    assert etl.classify_rate("Coronary Angioplasty", "Cardiology Procedure", "CP001") == "surgery"


def test_hospital_csv_normalises_real_columns_and_keeps_bad_coordinate_row(tmp_path):
    path = tmp_path / "hospital_directory.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "Sr_No", "Location_Coordinates", "Location", "Hospital_Name", "Hospital_Category",
            "Hospital_Care_Type", "State", "District", "Subdistrict", "Town", "Pincode",
            "Telephone", "Mobile_Number", "Emergency_Num", "Website", "Specialties",
            "Facilities", "Accreditation", "Total_Num_Beds", "Establised_Year",
            "Address_Original_First_Line", "Hospital_Primary_Email_Id", "State_ID", "District_ID",
        ])
        writer.writeheader()
        writer.writerow({"Sr_No": "1", "Location_Coordinates": "23.27, 77.39", "Location": "Bhopal",
                         "Hospital_Name": "Adarsh Hospital", "Hospital_Category": "0",
                         "Hospital_Care_Type": "Hospital", "State": "Madhya Pradesh",
                         "District": "Bhopal", "Subdistrict": "0", "Town": "0", "Pincode": "462001",
                         "Telephone": "0", "Mobile_Number": "0755-1234567", "Emergency_Num": "108",
                         "Website": "0", "Specialties": "Cardiology; Neurology", "Facilities": "ICU",
                         "Accreditation": "NABH", "Total_Num_Beds": "50", "Establised_Year": "1999",
                         "Address_Original_First_Line": "MP Nagar", "Hospital_Primary_Email_Id": "0",
                         "State_ID": "23", "District_ID": "444"})
        writer.writerow({"Sr_No": "2", "Location_Coordinates": "Error", "Location": "Bhopal",
                         "Hospital_Name": "No Coordinate Hospital", "State": "Madhya Pradesh",
                         "District": "Bhopal", "Pincode": "0", "Specialties": "0"})

    source = etl.SOURCES[0]
    rows, invalid = etl.parse_hospital_csv(path, source)
    assert len(rows) == 2
    assert rows[0]["external_id"] == "aikosh_hospitals:1"
    assert rows[0]["city"] == "Bhopal"
    assert rows[0]["lat"] == 23.27 and rows[0]["lon"] == 77.39
    assert rows[0]["specialties"] == ["Cardiology", "Neurology"]
    assert rows[0]["beds"] == 50
    assert rows[0]["phone"] == "0755-1234567"
    assert rows[1]["lat"] is None and rows[1]["geo_precision"] == "unparseable"
    assert invalid["bad_coordinates_kept"] == 1


def test_hospital_csv_nullifies_out_of_range_integer_fields(tmp_path):
    """A huge bed count must not crash PostgreSQL INTEGER insertion or become a fake value."""
    path = tmp_path / "hospital_directory.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "Sr_No", "Location_Coordinates", "Hospital_Name", "State", "District",
            "Total_Num_Beds", "Establised_Year",
        ])
        writer.writeheader()
        writer.writerow({"Sr_No": "1", "Location_Coordinates": "23.27, 77.39",
                         "Hospital_Name": "Beds Overflow Hospital", "State": "Madhya Pradesh",
                         "District": "Bhopal", "Total_Num_Beds": "99999999999",
                         "Establised_Year": "999999"})
        writer.writerow({"Sr_No": "2", "Location_Coordinates": "23.27, 77.39",
                         "Hospital_Name": "Plausible Hospital", "State": "Madhya Pradesh",
                         "District": "Bhopal", "Total_Num_Beds": "50",
                         "Establised_Year": "1999"})

    rows, invalid = etl.parse_hospital_csv(path, etl.SOURCES[0])
    assert len(rows) == 2
    assert rows[0]["beds"] is None
    assert rows[0]["established_year"] is None
    assert invalid["implausible_beds"] == 1
    assert invalid["implausible_established_year"] == 1
    assert rows[1]["beds"] == 50
    assert rows[1]["established_year"] == 1999


def test_pmjay_csv_skips_blank_amounts_and_keeps_codes(tmp_path):
    path = tmp_path / "hbp.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "specialty_code", "specialty_name", "package_code", "package_name",
            "package_amount_rs", "pre_investigations", "post_investigations",
            "govt_reserved", "referral_basis",
        ])
        writer.writeheader()
        writer.writerow({"specialty_code": "SE", "specialty_name": "Ophthalmology",
                         "package_code": "SE020A", "package_name": "Cataract - Phaco",
                         "package_amount_rs": "10000", "pre_investigations": "Notes",
                         "post_investigations": "Photo", "govt_reserved": "No"})
        writer.writerow({"specialty_code": "SE", "specialty_name": "Ophthalmology",
                         "package_code": "SE020B", "package_name": "Cataract - SICS",
                         "package_amount_rs": "", "govt_reserved": "No"})
    source = etl.SOURCES[-1]
    rows, invalid = etl.parse_pmjay_csv(path, source)
    assert len(rows) == 1
    assert rows[0]["code"] == "SE020A"
    assert rows[0]["base_amount"] == 10000
    assert rows[0]["amount"] == 10000  # PM-JAY national package is retained without CGHS multipliers
    assert rows[0]["city_tier"] == "N"
    assert rows[0]["notes"].startswith("PM-JAY HBP 2022")
    assert invalid["missing_amount"] == 1


def test_dedupe_uses_required_keys():
    rows = [
        {"external_id": "a", "name": "A"},
        {"external_id": "a", "name": "A duplicate"},
        {"external_id": "b", "name": "B"},
    ]
    unique, dropped = etl.dedupe(rows, ("external_id",))
    assert len(unique) == 2 and dropped == 1

    rates = [
        {"source_name": "CGHS", "code": "LB001", "procedure_name": "Urine"},
        {"source_name": "CGHS", "code": "LB001", "procedure_name": "Urine"},
        {"source_name": "PMJAY", "code": "LB001", "procedure_name": "Urine"},
    ]
    unique, dropped = etl.dedupe(rates, ("source_name", "code", "procedure_name"))
    assert len(unique) == 2 and dropped == 1


def test_database_credentials_are_redacted_from_the_report():
    url = "postgresql+psycopg://pulse:sup3r-secret@db.example:5432/pulseline"
    redacted = etl.redact_database_url(url)
    assert "sup3r-secret" not in redacted
    assert redacted == "postgresql+psycopg://pulse:***@db.example:5432/pulseline"
    assert etl.redact_database_url("sqlite:///./pulseline.db") == "sqlite:///./pulseline.db"


def test_upsert_writes_into_existing_database(db):
    from app.models import Hospital

    etl.init_db()

    row = {
        "id": etl.uuid.uuid4().hex, "external_id": "test-ingest:1", "name": "Synthetic Test Hospital",
        "hospital_category": None, "care_type": "Hospital", "ownership": None, "address": None,
        "city": "Bhopal", "district": "Bhopal", "state": "Madhya Pradesh", "pincode": "462001",
        "phone": None, "emergency_phone": None, "email": None, "website": None, "lat": 23.25,
        "lon": 77.41, "geo_precision": "source_coordinates", "specialties": [], "facilities": [],
        "accreditation": None, "beds": None, "established_year": None,
        "source_name": "test", "source_url": "https://example.test", "source_retrieved_at": "2026-12-20",
        "verification_status": "test", "raw_payload": {},
    }
    etl.upsert(db, Hospital, [row], ("external_id",))
    stored = db.scalar(select(Hospital).where(Hospital.external_id == "test-ingest:1"))
    assert stored is not None and stored.city == "Bhopal"
    # Re-running updates instead of duplicating.
    etl.upsert(db, Hospital, [{**row, "name": "Synthetic Test Hospital Updated"}], ("external_id",))
    count = db.scalar(select(func.count()).select_from(Hospital).where(Hospital.external_id == "test-ingest:1"))
    assert count == 1
