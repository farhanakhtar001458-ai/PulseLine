from __future__ import annotations

import hashlib
import hmac
import logging
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import AppError, NotFound, UpstreamUnavailable
from app.models import MedicalReport, ReportExtraction, ReportFile, User
from app.services import ocr_service

settings = get_settings()
logger = logging.getLogger(__name__)

ALLOWED_TYPES = {"application/pdf", "image/jpeg", "image/png", "image/jpg"}
MAX_BYTES = settings.max_report_upload_mb * 1024 * 1024

# A photo of a lab report is a full-page OCR job: RapidOCR needs seconds, and on a small
# Render instance it can be slow enough that the browser sees the proxy give up. The upload
# therefore stores the bytes, answers 201 immediately, and reads the values afterwards.
STATUS_UPLOADED = "uploaded"
STATUS_PROCESSING = "processing"
STATUS_PROCESSED = "processed"
STATUS_NEEDS_MANUAL_TEXT = "needs_manual_text"
STATUS_FILE_MISSING = "file_missing"

TERMINAL_STATUSES = {STATUS_PROCESSED, STATUS_NEEDS_MANUAL_TEXT, STATUS_FILE_MISSING}

# If the instance is restarted while OCR runs, the row would stay "processing" forever.
# After this long the API reports the honest state instead of leaving the user waiting.
STALE_PROCESSING_SECONDS = 180

# One reader at a time: two ONNX sessions on a 512 MB instance is how the process gets killed.
_PROCESSING_LOCK = threading.Lock()
_PROCESSING_STARTED: dict[str, datetime] = {}


def _download_signing_key() -> bytes:
    return hmac.new(settings.jwt_secret.encode(), b"pulseline-report-download-v1", hashlib.sha256).digest()


def _sign(report_id: str, expires: int) -> str:
    payload = f"{report_id}:{expires}".encode()
    return hmac.new(_download_signing_key(), payload, hashlib.sha256).hexdigest()


def signed_download_token(report_id: str) -> dict:
    expires = int(time.time()) + settings.signed_url_ttl_seconds
    return {"token": f"{expires}.{_sign(report_id, expires)}",
            "expires_at": expires, "ttl_seconds": settings.signed_url_ttl_seconds}


def verify_download_token(report_id: str, token: str) -> bool:
    try:
        expires_str, signature = token.split(".", 1)
        expires = int(expires_str)
    except (ValueError, AttributeError):
        return False
    if expires < int(time.time()):
        return False
    return hmac.compare_digest(_sign(report_id, expires), signature)


def _matches_magic(content_type: str, data: bytes) -> bool:
    if content_type == "application/pdf":
        return data.startswith(b"%PDF-")
    if content_type in ("image/jpeg", "image/jpg"):
        return data.startswith(b"\xff\xd8\xff")
    if content_type == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    return False


async def save_upload(db: Session, user: User, upload: UploadFile) -> MedicalReport:
    content_type = (upload.content_type or "").lower()
    if content_type not in ALLOWED_TYPES:
        raise AppError("Only PDF, JPG and PNG reports are accepted")
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(64 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_BYTES:
            raise AppError(f"File is larger than {settings.max_report_upload_mb} MB")
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise AppError("The uploaded file is empty")
    if not _matches_magic(content_type, data):
        raise AppError("The file contents do not match the declared PDF, JPG or PNG format")

    suffix = Path(upload.filename or "report").suffix.lower() or ".bin"
    # Render's web-service disk is ephemeral. The bytes live in PostgreSQL (Neon) so a
    # restart/redeploy cannot leave a medical_reports row pointing at a deleted file.
    report = MedicalReport(user_id=user.id, filename=(upload.filename or "report")[:255],
                           content_type=content_type, size_bytes=len(data),
                           storage_key=f"db/{uuid.uuid4().hex}{suffix}", status=STATUS_UPLOADED)
    db.add(report)
    db.flush()
    db.add(ReportFile(report_id=report.id, data=data, content_type=content_type,
                      size_bytes=len(data)))
    db.commit()
    db.refresh(report)
    return report


MISSING_FILE_MESSAGE = (
    "The stored copy of this report is no longer available because the server restarted. "
    "The database entry is intact, but the original bytes were on local disk. Please upload "
    "the file again; you can delete this old entry."
)

PROCESSING_MESSAGE = (
    "Report saved. Reading the printed values now — a photo can take 10-40 seconds. "
    "This page keeps checking by itself; you can leave it open."
)

NEEDS_MANUAL_MESSAGE = (
    "PulseLine could not read values from this file automatically — the scan was unclear, or the "
    "server restarted while the OCR engine was working. Nothing was guessed. The uploaded file is "
    "still stored: type the printed values below, or send it to be read again."
)


def processing_response(report: MedicalReport, *, scheduled: bool) -> dict:
    """The 201 body of an upload / re-read request.

    The shape stays the same as the old synchronous response (``report``, ``status``, ``ocr``,
    ``values``, ``summary``) so existing clients keep working; ``status`` is now
    ``processing`` and the client polls ``GET /reports/{id}`` for the result.
    """
    return {
        "report": {"id": report.id, "filename": report.filename, "status": report.status},
        "report_id": report.id,
        "status": report.status,
        "ocr": {"engine": None, "available": None if scheduled else True},
        "values": [],
        "summary": None,
        "message": PROCESSING_MESSAGE,
        "next_step": ("Poll GET /api/v1/reports/{id} until status is processed, "
                      "needs_manual_text or file_missing."),
        "poll_after_seconds": 3,
    }


def start_processing(db: Session, report: MedicalReport, background, *, language: str = "en") -> dict:
    """Mark the report as processing, queue the OCR work, and return the 201 body.

    The response leaves the browser before the engine starts, so a cold Render instance or a
    slow photo can no longer turn a completed upload into a 502. Because ``save_upload`` already
    committed, the row and its bytes are safe even if the request that follows fails.
    """
    report.status = STATUS_PROCESSING
    _PROCESSING_STARTED[report.id] = datetime.now(timezone.utc)
    db.commit()
    background.add_task(process_report_task, report.id, language)
    return processing_response(report, scheduled=True)


def process_report_task(report_id: str, language: str = "en") -> None:
    """Run OCR outside the request lifecycle, with a session of its own.

    The request's session is closed once the response is sent, so the task opens its own and
    always releases it. Failures are recorded as ``needs_manual_text`` — PulseLine never leaves
    a report silently stuck and never invents a value it could not read.
    """
    from app.core.database import SessionLocal  # local import: avoids a cycle at import time

    session = SessionLocal()
    try:
        report = session.get(MedicalReport, report_id)
        if report is None:
            return
        if report.status != STATUS_PROCESSING:
            return
        with _PROCESSING_LOCK:
            process_report(session, report, language=language)
    except Exception:  # pragma: no cover - defensive: the engine or the DB can die mid-read
        logger.exception("report OCR failed for %s", report_id)
        try:
            session.rollback()
            report = session.get(MedicalReport, report_id)
            if report is not None and report.status not in TERMINAL_STATUSES:
                report.status = STATUS_NEEDS_MANUAL_TEXT
                session.commit()
        except Exception:
            logger.exception("could not record the OCR failure for %s", report_id)
    finally:
        _PROCESSING_STARTED.pop(report_id, None)
        session.close()


def _created_at_utc(report: MedicalReport) -> datetime | None:
    created = report.created_at
    if created is None:
        return None
    if created.tzinfo is None:
        return created.replace(tzinfo=timezone.utc)
    return created


def recover_stale_processing(db: Session, report: MedicalReport) -> bool:
    """A ``processing`` row older than the limit means the worker died; say so honestly."""
    if report.status != STATUS_PROCESSING:
        return False
    started = _PROCESSING_STARTED.get(report.id) or _created_at_utc(report)
    if started is None:
        return False
    if datetime.now(timezone.utc) - started <= timedelta(seconds=STALE_PROCESSING_SECONDS):
        return False
    _PROCESSING_STARTED.pop(report.id, None)
    report.status = STATUS_NEEDS_MANUAL_TEXT
    db.commit()
    return True


def report_path(report: MedicalReport) -> Path:
    return settings.storage_dir / report.storage_key


def _legacy_path(report: MedicalReport) -> Path | None:
    path = report_path(report)
    try:
        if path.exists() and path.is_file():
            return path
    except OSError:
        pass
    return None


def read_report_bytes(db: Session, report: MedicalReport) -> bytes:
    """Prefer the database copy; lazily migrate old local-disk uploads when they still exist."""
    record = db.scalar(select(ReportFile).where(ReportFile.report_id == report.id))
    if record is not None and record.data:
        return bytes(record.data)
    legacy = _legacy_path(report)
    if legacy is not None:
        data = legacy.read_bytes()
        db.add(ReportFile(report_id=report.id, data=data, content_type=report.content_type,
                          size_bytes=len(data)))
        db.commit()
        return data
    raise NotFound(MISSING_FILE_MESSAGE)


def has_report_file(db: Session, report: MedicalReport) -> bool:
    if db.scalar(select(ReportFile.id).where(ReportFile.report_id == report.id)):
        return True
    return _legacy_path(report) is not None


def store_report_file(db: Session, report: MedicalReport, data: bytes) -> None:
    record = db.scalar(select(ReportFile).where(ReportFile.report_id == report.id))
    if record is None:
        db.add(ReportFile(report_id=report.id, data=data, content_type=report.content_type,
                          size_bytes=len(data)))
    else:
        record.data = data
        record.size_bytes = len(data)
    db.commit()


def delete_file(db: Session, report: MedicalReport) -> None:
    record = db.scalar(select(ReportFile).where(ReportFile.report_id == report.id))
    if record is not None:
        db.delete(record)
    legacy = _legacy_path(report)
    if legacy is not None:
        try:
            legacy.unlink(missing_ok=True)
        except OSError:
            pass


def get_for_user(db: Session, report_id: str, user: User) -> MedicalReport:
    report = db.get(MedicalReport, report_id)
    if not report or (report.user_id != user.id and user.role != "admin"):
        raise NotFound("Report not found")
    return report


def user_reports(db: Session, user_id: str) -> list[MedicalReport]:
    return db.scalars(select(MedicalReport).where(MedicalReport.user_id == user_id)).all()


def latest_extraction(db: Session, report_id: str) -> ReportExtraction | None:
    return db.scalar(select(ReportExtraction).where(ReportExtraction.report_id == report_id)
                     .order_by(ReportExtraction.created_at.desc()))


def process_report(db: Session, report: MedicalReport, *, language: str = "en") -> dict:
    """Extract text and values, then produce a reading-aid summary."""
    try:
        data = read_report_bytes(db, report)
    except NotFound:
        report.status = STATUS_FILE_MISSING
        db.commit()
        return {
            "report_id": report.id,
            "status": "file_missing",
            "message": MISSING_FILE_MESSAGE,
            "next_step": "Upload the original file again, or type the printed values manually.",
        }
    try:
        extracted = ocr_service.extract_text(data, report.content_type, report.filename)
    except UpstreamUnavailable as exc:
        report.status = STATUS_NEEDS_MANUAL_TEXT
        db.commit()
        return {
            "report_id": report.id,
            "status": STATUS_NEEDS_MANUAL_TEXT,
            "ocr": {"engine": None, "available": False},
            "message": exc.message,
            "next_step": "POST the printed values as text to /reports/{id}/extract-text, or type them in.",
        }

    values = ocr_service.parse_lab_values(extracted.text)
    summary = ocr_service.summarize(values, language=language, filename=report.filename)
    record = ReportExtraction(
        report_id=report.id,
        extracted={
            "values": values,
            "text_excerpt": extracted.text[:8000],
            "engine": extracted.engine,
            "value_count": len(values),
            "ocr_uncertainty": ("Text was read automatically; digits and decimal points can be misread. "
                                "Verify against the original document."),
        },
        summary_en=summary["summary"] if language == "en" else None,
        summary_hi=summary["summary"] if language == "hi" else None,
        flags={"abnormal_count": summary["abnormal_count"],
               "unknown_reference_count": summary["unknown_reference_count"],
               "is_diagnosis": False},
    )
    db.add(record)
    report.status = STATUS_PROCESSED
    report.ocr_engine = extracted.engine
    report.ocr_confidence = extracted.confidence
    db.commit()
    return {
        "report_id": report.id,
        "status": STATUS_PROCESSED,
        "ocr": {"engine": extracted.engine, "available": True, "confidence": extracted.confidence},
        "values": values,
        "summary": summary,
        "glossary": summary["glossary"],
        "disclaimer": ("This is a reading aid, not a diagnosis. Verify every value against the original "
                       "report and discuss the findings with a qualified clinician."),
    }


def process_manual_text(db: Session, report: MedicalReport, text: str, *, language: str = "en") -> dict:
    values = ocr_service.parse_lab_values(text)
    summary = ocr_service.summarize(values, language=language, filename=report.filename)
    record = ReportExtraction(
        report_id=report.id,
        extracted={"values": values, "text_excerpt": text[:8000], "engine": "manual_entry",
                   "value_count": len(values)},
        summary_en=summary["summary"] if language == "en" else None,
        summary_hi=summary["summary"] if language == "hi" else None,
        flags={"abnormal_count": summary["abnormal_count"], "is_diagnosis": False, "manual": True},
    )
    db.add(record)
    report.status = "processed_manual"
    report.ocr_engine = "manual_entry"
    db.commit()
    return {"report_id": report.id, "status": "processed_manual", "values": values,
            "summary": summary, "glossary": summary["glossary"],
            "disclaimer": summary["safety"]["note"]}
