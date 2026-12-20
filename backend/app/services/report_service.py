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
from app.models import MedicalReport, ReportExtraction, User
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

    key = f"{user.id}/{uuid.uuid4().hex}{Path(upload.filename or 'report').suffix.lower() or '.bin'}"
    path = settings.storage_dir / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)

    report = MedicalReport(user_id=user.id, filename=(upload.filename or "report")[:255],
                           content_type=content_type, size_bytes=len(data), storage_key=key,
                           status="uploaded")
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


def report_path(report: MedicalReport) -> Path:
    return settings.storage_dir / report.storage_key


def get_for_user(db: Session, report_id: str, user: User) -> MedicalReport:
    report = db.get(MedicalReport, report_id)
    if not report or (report.user_id != user.id and user.role != "admin"):
        raise NotFound("Report not found")
    return report


def user_reports(db: Session, user_id: str) -> list[MedicalReport]:
    return db.scalars(select(MedicalReport).where(MedicalReport.user_id == user_id)).all()


def delete_file(report: MedicalReport) -> None:
    path = report_path(report)
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def latest_extraction(db: Session, report_id: str) -> ReportExtraction | None:
    return db.scalar(select(ReportExtraction).where(ReportExtraction.report_id == report_id)
                     .order_by(ReportExtraction.created_at.desc()))


def process_report(db: Session, report: MedicalReport, *, language: str = "en") -> dict:
    """Extract text and values, then produce a reading-aid summary."""
    path = report_path(report)
    if not path.exists():
        raise NotFound("Stored file is missing")
    data = path.read_bytes()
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
