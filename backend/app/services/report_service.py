from __future__ import annotations

import hashlib
import hmac
import time
import uuid
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import AppError, NotFound, UpstreamUnavailable
from app.models import MedicalReport, ReportExtraction, ReportFile, User
from app.services import ocr_service

settings = get_settings()

ALLOWED_TYPES = {"application/pdf", "image/jpeg", "image/png", "image/jpg"}
MAX_BYTES = settings.max_report_upload_mb * 1024 * 1024


def _sign(report_id: str, expires: int) -> str:
    payload = f"{report_id}:{expires}".encode()
    return hmac.new(settings.jwt_secret.encode(), payload, hashlib.sha256).hexdigest()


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


async def save_upload(db: Session, user: User, upload: UploadFile) -> MedicalReport:
    content_type = (upload.content_type or "").lower()
    if content_type not in ALLOWED_TYPES:
        raise AppError("Only PDF, JPG and PNG reports are accepted")
    data = await upload.read()
    if not data:
        raise AppError("The uploaded file is empty")
    if len(data) > MAX_BYTES:
        raise AppError(f"File is larger than {settings.max_report_upload_mb} MB")

    suffix = Path(upload.filename or "report").suffix.lower() or ".bin"
    # Render's web-service disk is ephemeral. The bytes live in PostgreSQL (Neon) so a
    # restart/redeploy cannot leave a medical_reports row pointing at a deleted file.
    report = MedicalReport(user_id=user.id, filename=(upload.filename or "report")[:255],
                           content_type=content_type, size_bytes=len(data),
                           storage_key=f"db/{uuid.uuid4().hex}{suffix}", status="uploaded")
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
        report.status = "file_missing"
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
        report.status = "needs_manual_text"
        db.commit()
        return {
            "report_id": report.id,
            "status": "needs_manual_text",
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
    report.status = "processed"
    report.ocr_engine = extracted.engine
    report.ocr_confidence = extracted.confidence
    db.commit()
    return {
        "report_id": report.id,
        "status": "processed",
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
