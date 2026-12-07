import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_dataset, get_owned_record
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import rate_limit_user
from app.models.report import Report
from app.models.user import User
from app.schemas.report import ReportGenerateRequest, ReportResponse
from app.services.report_service import generate_and_save_report
from app.services.storage_service import StorageService

router = APIRouter(prefix="/reports", tags=["Reports"])

_report_limit = Depends(
    rate_limit_user("report", lambda: get_settings().REPORT_RATE_LIMIT_PER_MINUTE)
)


@router.post(
    "/generate",
    response_model=ReportResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[_report_limit],
)
def generate_report(
    payload: ReportGenerateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportResponse:
    dataset = get_owned_dataset(
        dataset_id=payload.dataset_id, current_user=current_user, db=db
    )
    report = generate_and_save_report(
        db=db,
        user=current_user,
        dataset=dataset,
        title=payload.title,
        report_format=payload.format,
        version_id=payload.version_id,
        model_run_id=payload.model_run_id,
        forecast_id=payload.forecast_id,
    )
    return ReportResponse.model_validate(report)


@router.get("", response_model=List[ReportResponse])
def list_reports(
    dataset_id: Optional[uuid.UUID] = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ReportResponse]:
    query = db.query(Report).filter(Report.user_id == current_user.id)
    if dataset_id is not None:
        query = query.filter(Report.dataset_id == dataset_id)
    rows = query.order_by(Report.created_at.desc()).offset(offset).limit(limit).all()
    return [ReportResponse.model_validate(r) for r in rows]


@router.get("/{report_id}/download")
def download_report(
    report_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    report = get_owned_record(
        db=db,
        model_cls=Report,
        record_id=report_id,
        user_id=current_user.id,
        detail="Report not found.",
    )

    storage = StorageService()
    try:
        content = storage.read_bytes(report.storage_key)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Report file is missing from storage.",
        ) from exc

    if report.format == "pdf":
        ext = "pdf"
        media_type = "application/pdf"
    elif report.format == "json":
        ext = "json"
        media_type = "application/json"
    else:
        ext = "md"
        media_type = "text/markdown; charset=utf-8"
    safe_filename = f"datapulse-report-{report.id}.{ext}"

    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{safe_filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
