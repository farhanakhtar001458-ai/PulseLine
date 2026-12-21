"""Document intake: what a supplied PDF is allowed to become, and what it is not."""
from __future__ import annotations

import json

import pytest

from app.ml.engine import trainer
from app.ml.engine.document_rows import rows_from_staging
from app.ml.engine.feature_spec import ALL_FEATURES
from app.services import pricing_document_service as intake

FICTIONAL_DOC = """मध्य प्रदेश आयुष्मान भारत अस्पताल सूची
कुल 1105 प्रविष्टियाँ, 51 ज़िले। इलाज और कीमत अभी असली नहीं हैं।
अनूपपुर (9 अस्पताल)
1
District Hospital Anuppur
अपेंडक्स ऑपरेशन
₹15,000
डिस्क्लेमर: इलाज और कीमत काल्पनिक हैं। इन पर भरोसा न करें।
"""

DERIVED_DOC = """Recognized Hospitals List, Andhra Pradesh (as on 01-10-2026)
Note: The source PDF (Directorate of Medical Education, A.P.) does not contain disease or expense data. The disease and expense columns here are indicative private-hospital price ranges (INR) taken from public web sources and attached according to each hospital's recognized specializations. They are not the actual charges of that hospital.
Total hospitals: 892 across 14 districts/groups
1 VIJAYANAGARAM Tirumala Multi Speciality Hospitals 11,000-15 L
"""

GUIDE_DOC = """Maharashtra Government Hospitals | Treatment Price Guide | Compiled 21 Dec 2026
Confirmed price points found in published sources
GMC Nagpur OPD registration
I20
Valid for 7 days, according to GMC Nagpur patient-charge schedule.
GMC Nagpur LFT
I200
Example laboratory tariff listed by GMC Nagpur.
GMC Nagpur lipid profile
I250
Example laboratory tariff listed by GMC Nagpur.
GMC Nagpur CT head (plain)
I350
Published CT schedule; contrast and other protocols cost differently.
GMC Nagpur CT abdomen (plain)
I450
Published CT schedule.
GMC Nagpur CT cardiac
I1,100
Published CT schedule.
Government medical college PPP whole-body PET-CT
I10,250
Published statewide rate for paying patients.
CT contrast agent
I420 (50 ml); I830 (100 ml)
Oct 2026 statewide rate.
MRI gadolinium contrast
I950 (10 ml)
Oct 2026 statewide rate.
"""


def test_fictional_document_is_quarantined_entirely():
    report = intake.build_report([("mp.pdf", FICTIONAL_DOC)])
    summary = report["summary"]
    assert summary["staged_rows"] == 0
    assert summary["quarantine_reasons"] == {intake.REASON_FICTIONAL: 1}
    assert report["documents"][0]["fictional"] is True
    assert "1105" in report["rows"][0]["label"]


def test_compiler_derived_ranges_are_never_attributed_to_a_hospital():
    report = intake.build_report([("ap.pdf", DERIVED_DOC)])
    assert report["summary"]["staged_rows"] == 0
    assert report["summary"]["quarantine_reasons"] == {intake.REASON_DERIVED: 1}
    row = report["rows"][0]
    assert row["provider_name"] is None
    assert "892" in row["label"]
    assert "not the actual charges" in row["evidence"]


def test_guide_lines_are_staged_with_tier_and_source_but_never_verified():
    report = intake.build_report([("mh.pdf", GUIDE_DOC)])
    staged = [row for row in report["rows"] if row["decision"] == intake.ROW_STAGED]
    assert {row["service_key"] for row in staged} == {
        "opd_registration", "lft", "lipid_profile", "ct_brain_plain", "ct_abdomen",
    }
    by_service = {row["service_key"]: row for row in staged}
    assert by_service["lft"]["amount_inr"] == 200.0
    assert by_service["ct_brain_plain"]["amount_inr"] == 350.0
    for row in staged:
        assert row["verification_status"] == "unverified_third_party"
        assert row["currency"] == "INR"
        assert row["source_url"].startswith("https://gmcnagpur.org/")
        assert row["provider_name"] == intake.GMC_NAGPUR_PROVIDER


def test_protocols_consumables_and_unmapped_items_are_quarantined_with_reasons():
    report = intake.build_report([("mh.pdf", GUIDE_DOC)])
    reasons = {row["label"]: row["reason"] for row in report["rows"]}
    assert reasons["GMC Nagpur CT cardiac"] == intake.REASON_AMBIGUOUS_PROTOCOL
    assert reasons["CT contrast agent"] == intake.REASON_CONSUMABLE
    assert reasons["MRI gadolinium contrast"] == intake.REASON_CONSUMABLE
    assert reasons["Government medical college PPP whole-body PET-CT"] == intake.REASON_STATEWIDE


def test_the_same_file_twice_is_counted_once():
    report = intake.build_report([("mh.pdf", GUIDE_DOC), ("mh.pdf", GUIDE_DOC)])
    assert report["summary"]["documents"] == 1
    staged = [row for row in report["rows"] if row["decision"] == intake.ROW_STAGED]
    assert len(staged) == 5  # fixture: OPD, LFT, lipid, CT head, CT abdomen


def test_staging_writer_is_the_only_output_and_records_no_db_writes(tmp_path):
    report = intake.build_report([("mh.pdf", GUIDE_DOC)])
    path = intake.write_staging(report, tmp_path / "staging.json")
    payload = json.loads(path.read_text())
    assert payload["summary"]["writes_to_database"] == 0
    assert payload["currency"] == "INR"
    assert "staging only" in payload["summary"]["note"].lower()


@pytest.fixture(scope="module")
def staged_report(client):
    return intake.build_report([("mh.pdf", GUIDE_DOC), ("mp.pdf", FICTIONAL_DOC),
                                ("ap.pdf", DERIVED_DOC)])


def test_training_rows_use_only_staged_lines_and_keep_the_tier(db, staged_report):
    rows, targets, meta = rows_from_staging(db, staged_report)
    assert len(rows) == 5
    assert len(targets) == len(rows)
    assert meta["used_rows"] == len(rows)
    for row in rows:
        assert set(row) - {"service_key"} == set(ALL_FEATURES)
        assert row["verification_status"] == "unverified_third_party"
        assert row["is_official"] == 0
    assert set(targets) == {20.0, 200.0, 250.0, 350.0, 450.0}


def test_document_training_run_is_never_served(db, staged_report):
    from app.ml.features import build_dataset

    base_rows, base_targets, _ = build_dataset(db)
    doc_rows, doc_targets, _ = rows_from_staging(db, staged_report)
    report = trainer.train(base_rows + doc_rows, base_targets + doc_targets,
                           models=["median_baseline", "ridge"])
    assert report["samples"] == len(base_rows) + len(doc_rows)
    assert report["status"] == "insufficient_data"
    assert report["served_for_estimates"] is False
    assert report["best_model"] in {"median_baseline", "ridge"}
    # whichever model won, the gate still refuses to serve it at this sample size
    assert report["thresholds"]["min_samples"] == 300
