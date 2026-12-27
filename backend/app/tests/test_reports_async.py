"""Report upload is asynchronous: the bytes are saved, the response leaves, OCR runs after.

Regression note: OCR used to run inside ``POST /reports/upload``. On a sleeping Render instance a
photo of a lab report pushed the response past the proxy's limit, the browser showed
"backend is starting up", and because the row was already committed a retry left duplicate
reports with no values (status ``uploaded``, engine ``—``). These tests pin the new contract:

* 201 comes back with ``status = processing`` and nothing extracted yet;
* ``GET /reports/{id}`` carries the result once the background task finishes;
* ``POST /reports/{id}/process`` reads a stored report again;
* a row abandoned by a restart is reported honestly, never left "processing" forever.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.core.database import SessionLocal
from sqlalchemy import delete

from app.models import MedicalReport, ReportExtraction, ReportFile
from app.services import ocr_service, report_service

LAB_TEXT = "\n".join([
    "CITY DIAGNOSTICS - COMPLETE BLOOD COUNT",
    "Hemoglobin 13.4 g/dL 13.0 - 17.0",
    "Platelets 210 /uL 150 - 410",
])


def _pdf_bytes(text: str) -> bytes:
    import pymupdf

    document = pymupdf.open()
    page = document.new_page()
    page.insert_textbox(pymupdf.Rect(40, 60, 560, 760), text, fontsize=11)
    data = document.tobytes()
    document.close()
    return data


def _register(client, name: str = "Report Tester") -> dict:
    email = f"reports-{uuid.uuid4().hex[:10]}@example.in"
    response = client.post("/api/v1/auth/register", json={
        "email": email, "password": "Reports@12345", "full_name": name, "consent_terms": True,
    })
    assert response.status_code == 201, response.text
    body = response.json()
    return {"id": body["user"]["id"],
            "headers": {"Authorization": f"Bearer {body['tokens']['access_token']}"}}


def _upload(client, account: dict, data: bytes = None, name: str = "cbc.pdf") -> dict:
    payload = data if data is not None else _pdf_bytes(LAB_TEXT)
    response = client.post(
        "/api/v1/reports/upload",
        files={"file": (name, payload, "application/pdf")},
        headers=account["headers"],
    )
    assert response.status_code == 201, response.text
    return response.json()


def _purge(session, report_id: str) -> None:
    session.execute(delete(ReportFile).where(ReportFile.report_id == report_id))
    session.execute(delete(ReportExtraction).where(ReportExtraction.report_id == report_id))
    row = session.get(MedicalReport, report_id)
    if row is not None:
        session.delete(row)
    session.commit()


def test_upload_answers_processing_before_the_engine_runs(client):
    account = _register(client)
    body = _upload(client, account)

    assert body["status"] == "processing"
    assert body["report"]["status"] == "processing"
    assert body["values"] == [] and body["summary"] is None
    assert body["poll_after_seconds"] >= 1
    assert "/reports/{id}" in body["next_step"]
    # The response keeps the old keys so an older client still reads a shape it knows.
    assert set(body) >= {"report", "report_id", "status", "ocr", "values", "summary", "message"}


def test_polling_returns_the_extracted_values(client):
    account = _register(client)
    report_id = _upload(client, account)["report_id"]

    detail = client.get(f"/api/v1/reports/{report_id}", headers=account["headers"]).json()
    assert detail["report"]["status"] == "processed", detail
    assert detail["processing"] is False
    assert detail["poll_after_seconds"] is None
    assert detail["file_available"] is True
    assert detail["extraction"]["engine"] == "pypdf_text_layer"
    tests = {value["test"].lower() for value in detail["extraction"]["values"]}
    assert any("hemoglobin" in test for test in tests)
    assert detail["extraction"]["summary_en"]

    listed = client.get("/api/v1/reports", headers=account["headers"]).json()["reports"]
    assert [row["id"] for row in listed] == [report_id]
    assert listed[0]["status"] == "processed"


def test_reprocess_reads_a_stored_report_again(client):
    account = _register(client)
    report_id = _upload(client, account)["report_id"]

    again = client.post(f"/api/v1/reports/{report_id}/process", headers=account["headers"])
    assert again.status_code == 202, again.text
    assert again.json()["status"] == "processing"

    detail = client.get(f"/api/v1/reports/{report_id}", headers=account["headers"]).json()
    assert detail["report"]["status"] == "processed"
    assert detail["extraction"]["values"]


def test_reprocess_is_owner_only(client):
    owner = _register(client, "Owner Account")
    other = _register(client, "Other Account")
    report_id = _upload(client, owner)["report_id"]

    response = client.post(f"/api/v1/reports/{report_id}/process", headers=other["headers"])
    assert response.status_code == 404
    assert client.get(f"/api/v1/reports/{report_id}", headers=other["headers"]).status_code == 404


def test_a_row_abandoned_mid_ocr_is_reported_honestly(client):
    """A restart during OCR must not leave the user watching a spinner forever.

    The bytes are stored (production keeps them in PostgreSQL), so the honest answer is
    "we could not read it — type the printed values", not a dead spinner and not a guess.
    """
    account = _register(client, "Restarted Account")
    report_id = uuid.uuid4().hex
    payload = _pdf_bytes(LAB_TEXT)
    session = SessionLocal()
    try:
        session.add(MedicalReport(
            id=report_id, user_id=account["id"], filename="photo.pdf",
            content_type="application/pdf", size_bytes=len(payload), storage_key="db/photo.pdf",
            status=report_service.STATUS_PROCESSING,
            # naive on purpose: SQLite hands timestamps back without a tzinfo
            created_at=datetime.now(timezone.utc) - timedelta(minutes=30),
        ))
        session.add(ReportFile(report_id=report_id, data=payload,
                               content_type="application/pdf", size_bytes=len(payload)))
        session.commit()
    finally:
        session.close()

    detail = client.get(f"/api/v1/reports/{report_id}", headers=account["headers"]).json()
    assert detail["report"]["status"] == "needs_manual_text"
    assert detail["processing"] is False
    assert detail["file_available"] is True
    assert "could not read values" in detail["message"].lower()
    assert "type the printed values" in detail["next_step"].lower()

    # Asking again keeps the settled status: the recovery is not a one-shot.
    second = client.get(f"/api/v1/reports/{report_id}", headers=account["headers"]).json()
    assert second["report"]["status"] == "needs_manual_text"

    # ... and the report can still be read again later, because the file was never lost.
    again = client.post(f"/api/v1/reports/{report_id}/process", headers=account["headers"])
    assert again.status_code == 202, again.text
    settled = client.get(f"/api/v1/reports/{report_id}", headers=account["headers"]).json()
    assert settled["report"]["status"] == "processed"
    assert settled["extraction"]["values"]

    session = SessionLocal()
    try:
        assert report_service.recover_stale_processing(
            session, session.get(MedicalReport, report_id)) is False
        _purge(session, report_id)
    finally:
        session.close()


def test_a_fresh_processing_row_is_left_alone(client):
    account = _register(client, "Fresh Account")
    report_id = uuid.uuid4().hex
    session = SessionLocal()
    try:
        session.add(MedicalReport(
            id=report_id, user_id=account["id"], filename="scan.pdf",
            content_type="application/pdf", size_bytes=12, storage_key="db/scan.pdf",
            status=report_service.STATUS_PROCESSING,
        ))
        session.commit()
    finally:
        session.close()

    detail = client.get(f"/api/v1/reports/{report_id}", headers=account["headers"]).json()
    assert detail["report"]["status"] == "processing"
    assert detail["processing"] is True
    assert detail["poll_after_seconds"] == 3

    session = SessionLocal()
    try:
        row = session.get(MedicalReport, report_id)
        session.delete(row)
        session.commit()
    finally:
        session.close()


@pytest.mark.parametrize("size", [(3200, 1200), (900, 700)])
def test_ocr_input_is_downscaled_but_never_upscaled(size):
    from PIL import Image
    import io

    buffer = io.BytesIO()
    Image.new("RGB", size, "white").save(buffer, format="PNG")
    data = buffer.getvalue()

    prepared = ocr_service._downscale_for_ocr(data)
    if max(size) <= ocr_service.MAX_OCR_SIDE:
        assert prepared == data, "small images must be passed through untouched"
        return
    with Image.open(io.BytesIO(prepared)) as image:
        assert max(image.size) == ocr_service.MAX_OCR_SIDE
        ratio = image.size[0] / image.size[1]
    assert abs(ratio - size[0] / size[1]) < 0.02


def test_downscale_falls_back_to_the_original_bytes():
    garbage = b"not an image"
    assert ocr_service._downscale_for_ocr(garbage) == garbage
