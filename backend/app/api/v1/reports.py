from __future__ import annotations

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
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
async def upload_report(file: UploadFile = File(...), language: str = Query(default="en"),
                        user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    report = await report_service.save_upload(db, user, file)
    result = report_service.process_report(db, report, language=language)
    return {"report": {"id": report.id, "filename": report.filename, "status": report.status}, **result}


@router.get("/{report_id}")
def get_report(report_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    report = report_service.get_for_user(db, report_id, user)
    extraction = report_service.latest_extraction(db, report.id)
    file_available = report_service.has_report_file(db, report)
    return {
        "report": {"id": report.id, "filename": report.filename, "status": report.status,
                   "content_type": report.content_type, "created_at": report.created_at.isoformat(),
                   "ocr_engine": report.ocr_engine},
        "file_available": file_available,
        "message": None if file_available else report_service.MISSING_FILE_MESSAGE,
        "extraction": {
            "values": (extraction.extracted or {}).get("values", []),
            "text_excerpt": (extraction.extracted or {}).get("text_excerpt"),
            "engine": (extraction.extracted or {}).get("engine"),
            "summary_en": extraction.summary_en,
            "summary_hi": extraction.summary_hi,
            "flags": extraction.flags,
        } if extraction else None,
        "disclaimer": "A report summary is a reading aid, not a diagnosis.",
    }


@router.post("/{report_id}/summarize")
def summarize(report_id: str, payload: ReportSummaryRequest, user: User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    report = report_service.get_for_user(db, report_id, user)
    extraction = report_service.latest_extraction(db, report.id)
    if not extraction:
        result = report_service.process_report(db, report, language=payload.language)
        return result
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
