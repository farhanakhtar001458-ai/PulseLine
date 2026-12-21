from __future__ import annotations

import io

from reportlab.pdfgen import canvas


def make_lab_pdf() -> bytes:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    lines = [
        "City Diagnostics - Laboratory Report",
        "Patient: Demo",
        "Hemoglobin 13.4 g/dL 13.0 - 17.0",
        "HbA1c 7.2 % 4.0 - 5.6",
        "Total Cholesterol 210 mg/dL 125 - 200",
        "TSH 2.4 mIU/L 0.4 - 4.0",
    ]
    y = 780
    for line in lines:
        pdf.drawString(60, y, line)
        y -= 22
    pdf.save()
    return buffer.getvalue()


def test_plan_budget_totals_and_exports(client, patient_headers):
    plan = client.post("/api/v1/plans", json={
        "title": "Annual check-up", "budget": 8000, "description": "Routine screening"},
        headers=patient_headers)
    assert plan.status_code == 201
    plan_id = plan.json()["id"]

    first = client.post(f"/api/v1/plans/{plan_id}/items", json={
        "kind": "test", "title": "MRI Brain Plain", "estimated_cost": 6000, "actual_cost": 0,
        "status": "planned"}, headers=patient_headers)
    assert first.status_code == 201

    second = client.post(f"/api/v1/plans/{plan_id}/items", json={
        "kind": "follow_up", "title": "Neurology consult", "estimated_cost": 800,
        "actual_cost": 700, "status": "completed"}, headers=patient_headers)
    assert second.status_code == 201

    body = second.json()
    assert body["totals"]["estimated"] == 6800
    assert body["totals"]["actual"] == 700
    assert body["totals"]["remaining"] == 7300
    assert body["totals"]["progress_percent"] == 8.8

    csv_export = client.get(f"/api/v1/plans/{plan_id}/export.csv", headers=patient_headers)
    assert csv_export.status_code == 200
    assert "text/csv" in csv_export.headers["content-type"]
    assert b"MRI Brain Plain" in csv_export.content

    pdf_export = client.get(f"/api/v1/plans/{plan_id}/export.pdf", headers=patient_headers)
    assert pdf_export.status_code == 200
    assert pdf_export.headers["content-type"] == "application/pdf"
    assert pdf_export.content[:4] == b"%PDF"


def upload_and_read(client, headers, files, *, language="en"):
    """Upload, then read the result the way the browser does.

    ``POST /reports/upload`` now returns ``processing`` as soon as the bytes are stored and the
    OCR runs afterwards, so the values come from ``GET /reports/{id}`` (exactly the poll the web
    client runs). Asserting on the upload body would only ever see "processing".
    """
    upload = client.post(f"/api/v1/reports/upload?language={language}", files=files, headers=headers)
    assert upload.status_code == 201, upload.text
    body = upload.json()
    assert body["status"] == "processing", body
    assert body["poll_after_seconds"] >= 1
    detail = client.get(f"/api/v1/reports/{body['report_id']}", headers=headers)
    assert detail.status_code == 200, detail.text
    return body, detail.json()


def test_expenses_track_estimated_and_actual(client, patient_headers):
    created = client.post("/api/v1/expenses", json={
        "label": "MRI at Choice Pathlab", "amount": 4098, "category": "diagnostics",
        "kind": "actual", "incurred_on": "2026-12-19"}, headers=patient_headers)
    assert created.status_code == 201
    listing = client.get("/api/v1/expenses", headers=patient_headers).json()
    assert listing["totals"]["actual"] >= 4098
    expense_id = created.json()["id"]
    assert client.delete(f"/api/v1/expenses/{expense_id}", headers=patient_headers).status_code == 204


def test_appointments_create_reminder_notification(client, patient_headers):
    appointment = client.post("/api/v1/appointments", json={
        "title": "MRI Brain Plain at Choice Pathlab",
        "scheduled_for": "2027-01-05T10:30:00Z",
        "estimated_cost": 6000,
        "reminder_at": "2027-01-04T10:30:00Z",
    }, headers=patient_headers)
    assert appointment.status_code == 201
    notifications = client.get("/api/v1/notifications", headers=patient_headers).json()
    assert any(n["kind"] == "appointment" for n in notifications["notifications"])
    assert notifications["push"]["configured"] is False


def test_report_upload_extracts_values_from_pdf(client, patient_headers):
    _, detail = upload_and_read(client, patient_headers,
                                {"file": ("lab.pdf", make_lab_pdf(), "application/pdf")})
    assert detail["report"]["status"] == "processed"
    assert detail["processing"] is False
    assert detail["extraction"]["engine"].startswith("pypdf")
    values = {v["test"].lower(): v for v in detail["extraction"]["values"]}
    assert any("hemoglobin" in key for key in values)
    assert any("hba1c" in key for key in values)
    hba1c = next(v for k, v in values.items() if "hba1c" in k)
    assert hba1c["value"] == 7.2
    assert hba1c["flag"] == "above_range"
    assert "not a diagnosis" in detail["disclaimer"]
    assert detail["extraction"]["flags"]["abnormal_count"] >= 2
    assert detail["extraction"]["summary_en"]


def test_report_manual_text_path(client, patient_headers):
    body, detail = upload_and_read(
        client, patient_headers,
        {"file": ("scan.jpg", b"\xff\xd8\xff\xe0not-a-real-jpeg", "image/jpeg")})
    assert detail["report"]["status"] == "needs_manual_text"
    assert detail["extraction"] is None
    assert "type the printed values" in detail["next_step"].lower()
    report_id = body["report_id"]
    manual = client.post(f"/api/v1/reports/{report_id}/extract-text", json={
        "text": "Vitamin D 18 ng/mL 30 - 100\nESR 25 mm/hr 0 - 20", "language": "en"},
        headers=patient_headers)
    assert manual.status_code == 200
    assert manual.json()["status"] == "processed_manual"
    assert manual.json()["summary"]["abnormal_count"] == 2


def test_report_download_token_is_short_lived_and_signed(client, patient_headers):
    upload = client.post("/api/v1/reports/upload",
                         files={"file": ("lab.pdf", make_lab_pdf(), "application/pdf")},
                         headers=patient_headers).json()
    report_id = upload["report"]["id"]
    token = client.get(f"/api/v1/reports/{report_id}/download-token", headers=patient_headers).json()
    assert token["ttl_seconds"] <= 600
    download = client.get(f"/api/v1/reports/{report_id}/download", params={"token": token["token"]})
    assert download.status_code == 200
    assert download.content[:4] == b"%PDF"


def test_report_summary_can_be_requested_in_hindi(client, patient_headers):
    upload = client.post("/api/v1/reports/upload",
                         files={"file": ("lab.pdf", make_lab_pdf(), "application/pdf")},
                         headers=patient_headers).json()
    report_id = upload["report"]["id"]
    hindi = client.post(f"/api/v1/reports/{report_id}/summarize", json={"language": "hi"},
                        headers=patient_headers)
    assert hindi.status_code == 200
    assert "रिपोर्ट" in hindi.json()["summary"]["summary"]


def test_user_can_update_health_profile(client, patient_headers):
    response = client.put("/api/v1/users/me/health-profile", json={
        "blood_group": "B+", "allergies": "Penicillin", "height_cm": 172,
        "emergency_contact_phone": "+91 90000 00000"}, headers=patient_headers)
    assert response.status_code == 200
    fetched = client.get("/api/v1/users/me/health-profile", headers=patient_headers).json()
    assert fetched["blood_group"] == "B+"


def test_consent_records_are_additive(client, patient_headers):
    client.post("/api/v1/users/me/consents", json={"consent_type": "report_analysis",
                                                    "granted": True}, headers=patient_headers)
    data = client.get("/api/v1/users/me/consents", headers=patient_headers).json()
    consent = next(c for c in data["consents"] if c["consent_type"] == "report_analysis")
    assert consent["granted"] is True


def test_account_deletion_removes_access(client, patient_headers):
    import uuid

    email = f"delete-{uuid.uuid4().hex[:6]}@example.com"
    registered = client.post("/api/v1/auth/register", json={
        "email": email, "password": "Testing12345", "full_name": "Delete Me",
        "consent_terms": True}).json()
    headers = {"Authorization": f"Bearer {registered['tokens']['access_token']}"}
    client.post("/api/v1/plans", json={"title": "Temp plan"}, headers=headers)
    assert client.delete("/api/v1/users/me", headers=headers).status_code == 204
    assert client.get("/api/v1/plans", headers=headers).status_code == 401


def make_lab_png() -> bytes:
    """A realistic printed lab row, rendered to an image so the OCR path is exercised."""
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1000, 360), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 28)
    except Exception:  # pragma: no cover - host without DejaVu
        font = ImageFont.load_default()
    draw.text((30, 20), "CITY DIAGNOSTICS, BHOPAL", fill="black", font=font)
    draw.text((30, 90), "HbA1c 7.2 % 4.0 - 5.6", fill="black", font=font)
    draw.text((30, 160), "Hemoglobin 13.4 g/dL 13.0 - 17.0", fill="black", font=font)
    draw.text((30, 230), "Fasting Sugar 118 mg/dL 70 - 100", fill="black", font=font)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_image_report_is_read_by_local_ocr(client, patient_headers):
    import pytest

    pytest.importorskip("rapidocr_onnxruntime")
    _, detail = upload_and_read(client, patient_headers,
                                {"file": ("scan.png", make_lab_png(), "image/png")})
    assert detail["report"]["status"] == "processed", detail
    assert detail["extraction"]["engine"] == "rapidocr_onnx_ppocr_v4"
    values = {v["test"].lower(): v for v in detail["extraction"]["values"]}
    hba1c = next((v for k, v in values.items() if "hba" in k), None)
    assert hba1c is not None, values
    assert hba1c["value"] == 7.2
    assert hba1c["flag"] == "above_range"


def test_scanned_pdf_without_text_layer_is_rendered_and_ocred(client, patient_headers):
    import pytest
    from PIL import Image

    pytest.importorskip("rapidocr_onnxruntime")
    pytest.importorskip("pymupdf")
    image = Image.open(io.BytesIO(make_lab_png())).convert("RGB")
    pdf_buffer = io.BytesIO()
    image.save(pdf_buffer, format="PDF")
    _, detail = upload_and_read(
        client, patient_headers,
        {"file": ("scanned.pdf", pdf_buffer.getvalue(), "application/pdf")})
    assert detail["report"]["status"] == "processed", detail
    assert detail["extraction"]["engine"] == "rapidocr_onnx_ppocr_v4"
    assert len(detail["extraction"]["values"]) >= 2


def test_report_bytes_survive_local_disk_loss(client, patient_headers, db):
    from sqlalchemy import select

    from app.models import MedicalReport, ReportFile
    from app.services import report_service

    upload = client.post("/api/v1/reports/upload",
                         files={"file": ("lab.pdf", make_lab_pdf(), "application/pdf")},
                         headers=patient_headers).json()
    report_id = upload["report"]["id"]

    db.expire_all()
    stored = db.scalar(select(ReportFile).where(ReportFile.report_id == report_id))
    assert stored is not None and bytes(stored.data)[:4] == b"%PDF"

    # Simulate the old Render restart: the local file is gone, but the DB copy remains.
    report = db.get(MedicalReport, report_id)
    report_service.report_path(report).unlink(missing_ok=True)
    db.commit()

    token = client.get(f"/api/v1/reports/{report_id}/download-token",
                       headers=patient_headers).json()
    download = client.get(f"/api/v1/reports/{report_id}/download",
                          params={"token": token["token"]})
    assert download.status_code == 200
    assert download.content[:4] == b"%PDF"


def test_missing_legacy_report_file_is_reported_without_a_crash(client, patient_headers, db):
    from sqlalchemy import select

    from app.models import MedicalReport, ReportFile
    from app.services import report_service

    upload = client.post("/api/v1/reports/upload",
                         files={"file": ("lab.pdf", make_lab_pdf(), "application/pdf")},
                         headers=patient_headers).json()
    report_id = upload["report"]["id"]

    db.expire_all()
    stored = db.scalar(select(ReportFile).where(ReportFile.report_id == report_id))
    db.delete(stored)
    report = db.get(MedicalReport, report_id)
    report_service.report_path(report).unlink(missing_ok=True)
    db.commit()

    detail = client.get(f"/api/v1/reports/{report_id}", headers=patient_headers)
    assert detail.status_code == 200
    assert detail.json()["file_available"] is False
    assert "no longer available" in detail.json()["message"]

    token = client.get(f"/api/v1/reports/{report_id}/download-token",
                       headers=patient_headers).json()
    missing = client.get(f"/api/v1/reports/{report_id}/download",
                         params={"token": token["token"]})
    assert missing.status_code == 404
    assert "no longer available" in missing.json()["error"]["message"]

    assert client.delete(f"/api/v1/reports/{report_id}",
                         headers=patient_headers).status_code == 204


def test_appointment_rejects_past_dates(client, patient_headers):
    response = client.post("/api/v1/appointments", json={
        "title": "Past MRI appointment",
        "scheduled_for": "2020-01-01T10:00:00Z",
    }, headers=patient_headers)
    assert response.status_code == 422
    assert "future" in response.text.lower()


def test_appointment_duplicate_is_rejected_but_cancelled_slot_can_be_rebooked(client, patient_headers):
    when = "2027-02-11T09:15:00Z"
    first = client.post("/api/v1/appointments", json={
        "title": "MRI Brain Plain follow-up",
        "scheduled_for": when,
        "provider_id": "provider-for-duplicate-test",
    }, headers=patient_headers)
    assert first.status_code == 201
    duplicate = client.post("/api/v1/appointments", json={
        "title": "MRI Brain Plain follow-up",
        "scheduled_for": when,
        "provider_id": "provider-for-duplicate-test",
    }, headers=patient_headers)
    assert duplicate.status_code == 409
    cancelled = client.put(f"/api/v1/appointments/{first.json()['id']}",
                           json={"status": "cancelled"}, headers=patient_headers)
    assert cancelled.status_code == 200
    rebooked = client.post("/api/v1/appointments", json={
        "title": "MRI Brain Plain follow-up",
        "scheduled_for": when,
        "provider_id": "provider-for-duplicate-test",
    }, headers=patient_headers)
    assert rebooked.status_code == 201
