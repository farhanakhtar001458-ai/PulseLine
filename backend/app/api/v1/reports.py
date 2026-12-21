from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, Response, UploadFile
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.errors import Forbidden, NotFound
from app.models import MedicalReport, User
from app.schemas.api import ManualExtractionRequest, ReportSummaryRequest
from app.services import report_service

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("")
def list_reports(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    reports = report_service.user_reports(db, user.id)
    return {
        "reports": [
            {"id": r.id, "filename": r.filename, "status": r.status, "created_at": r.created_at.isoformat(),
             "content_type": r.content_type, "ocr_engine": r.ocr_engine}
            for r in reports
        ]
    }


@router.post("/upload", status_code=201)
async def upload_report(background: BackgroundTasks, file: UploadFile = File(...),
                        language: str = Query(default="en"),
                        user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Store the bytes, answer 201, then read the values in the background.

    OCR used to run inside this request. On a sleeping Render instance a photo could push the
    response past the proxy's limit: the browser showed a 502 while the row was already
    committed, so a retry produced a duplicate report with no values. The upload now returns
    as soon as the file is safe; the client polls ``GET /reports/{id}``.
    """
    report = await report_service.save_upload(db, user, file)
    return report_service.start_processing(db, report, background, language=language)


@router.post("/{report_id}/process", status_code=202)
def reprocess_report(report_id: str, background: BackgroundTasks, language: str = Query(default="en"),
                     user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Read an uploaded report again — used by the Retry button and after a stale row."""
    report = report_service.get_for_user(db, report_id, user)
    report_service.recover_stale_processing(db, report)
    if report.status == report_service.STATUS_PROCESSING:
        return report_service.processing_response(report, scheduled=False)
    return report_service.start_processing(db, report, background, language=language)


@router.get("/{report_id}")
def get_report(report_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    report = report_service.get_for_user(db, report_id, user)
    report_service.recover_stale_processing(db, report)
    extraction = report_service.latest_extraction(db, report.id)
    file_available = report_service.has_report_file(db, report)
    processing = report.status == report_service.STATUS_PROCESSING
    return {
        "report": {"id": report.id, "filename": report.filename, "status": report.status,
                   "content_type": report.content_type, "created_at": report.created_at.isoformat(),
                   "ocr_engine": report.ocr_engine},
        "file_available": file_available,
        "message": (
            report_service.PROCESSING_MESSAGE if processing
            else report_service.NEEDS_MANUAL_MESSAGE
            if report.status == report_service.STATUS_NEEDS_MANUAL_TEXT and not extraction and file_available
            else None if file_available else report_service.MISSING_FILE_MESSAGE
        ),
        "processing": processing,
        "poll_after_seconds": 3 if processing else None,
        "extraction": {
            "values": (extraction.extracted or {}).get("values", []),
            "text_excerpt": (extraction.extracted or {}).get("text_excerpt"),
            "engine": (extraction.extracted or {}).get("engine"),
            "summary_en": extraction.summary_en,
            "summary_hi": extraction.summary_hi,
            "flags": extraction.flags,
        } if extraction else None,
        "next_step": (
            "Reading is still running. Keep this page open; the status updates by itself."
            if processing else
            "Type the printed values below, or send the report to be read again."
            if not extraction else None
        ),
        "disclaimer": "A report summary is a reading aid, not a diagnosis.",
    }


@router.post("/{report_id}/summarize")
def summarize(report_id: str, payload: ReportSummaryRequest, background: BackgroundTasks,
              user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    report = report_service.get_for_user(db, report_id, user)
    report_service.recover_stale_processing(db, report)
    extraction = report_service.latest_extraction(db, report.id)
    if not extraction:
        # Reading is the slow part; never make this request wait for the OCR engine.
        if report.status == report_service.STATUS_PROCESSING:
            return report_service.processing_response(report, scheduled=False)
        return report_service.start_processing(db, report, background, language=payload.language)
    from app.services import ocr_service

    values = (extraction.extracted or {}).get("values", [])
    summary = ocr_service.summarize(values, language=payload.language, filename=report.filename)
    if payload.language == "hi":
        extraction.summary_hi = summary["summary"]
    else:
        extraction.summary_en = summary["summary"]
    db.commit()
    return {"report_id": report.id, "summary": summary, "values": values}


@router.post("/{report_id}/extract-text")
def extract_from_text(report_id: str, payload: ManualExtractionRequest,
                      user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    report = report_service.get_for_user(db, report_id, user)
    return report_service.process_manual_text(db, report, payload.text, language=payload.language)


@router.get("/{report_id}/download-token")
def download_token(report_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    report = report_service.get_for_user(db, report_id, user)
    return {"report_id": report.id, **report_service.signed_download_token(report.id)}


@router.get("/{report_id}/download")
def download(report_id: str, token: str, db: Session = Depends(get_db)):
    if not report_service.verify_download_token(report_id, token):
        raise Forbidden("This download link is invalid or has expired")
    report = db.get(MedicalReport, report_id)
    if not report:
        raise NotFound("Report not found")
    data = report_service.read_report_bytes(db, report)
    safe_name = report.filename.replace('"', "").replace("\n", " ").replace("\r", " ")
    return Response(content=data, media_type=report.content_type,
                    headers={"Content-Disposition": f'attachment; filename="{safe_name}"'})


@router.delete("/{report_id}", status_code=204)
def delete_report(report_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    report = report_service.get_for_user(db, report_id, user)
    report_service.delete_file(db, report)
    db.flush()
    db.delete(report)
    db.commit()
    return None
