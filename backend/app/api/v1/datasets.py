import os
from pathlib import Path
import tempfile
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_dataset
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import rate_limit_user
from app.models.dataset import Dataset
from app.models.user import User
from app.schemas.dataset import (
    DatasetColumnResponse,
    DatasetDetailResponse,
    DatasetListResponse,
    DatasetSummaryResponse,
    MessageResponse,
)
from app.services.dataset_service import (
    create_dataset_from_upload,
    dataframe_preview_rows,
    delete_dataset_record,
    load_dataset_dataframe,
    resolve_dataset_version,
    sanitize_dataframe_for_csv_export,
)

router = APIRouter(prefix="/datasets", tags=["Datasets"])

_UPLOAD_CHUNK_SIZE = 65_536
_upload_limit = Depends(
    rate_limit_user("upload", lambda: get_settings().UPLOAD_RATE_LIMIT_PER_MINUTE)
)


@router.post(
    "/upload",
    response_model=DatasetSummaryResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[_upload_limit],
)
async def upload_dataset(
    file: UploadFile = File(...),
    name: Optional[str] = Form(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DatasetSummaryResponse:
    settings = get_settings()
    max_bytes = settings.max_upload_size_bytes
    total_read = 0
    tmp_path: Optional[Path] = None
    raw_ext = (file.filename or "").rsplit(".", 1)[-1].lower() if "." in (file.filename or "") else ""
    safe_suffix = f".{raw_ext}" if raw_ext in {"csv", "xlsx"} else ".upload"

    try:
        with tempfile.NamedTemporaryFile(
            prefix="dp_upload_", suffix=safe_suffix, delete=False
        ) as tmp_fh:
            tmp_path = Path(tmp_fh.name)
            while True:
                chunk = await file.read(_UPLOAD_CHUNK_SIZE)
                if not chunk:
                    break
                total_read += len(chunk)
                if total_read > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
                    )
                tmp_fh.write(chunk)

        dataset = await run_in_threadpool(
            create_dataset_from_upload,
            db=db,
            user=current_user,
            filename=file.filename or "",
            raw_bytes=None,
            dataset_name=name,
            file_path=tmp_path,
        )
        return DatasetSummaryResponse.model_validate(dataset)
    finally:
        if tmp_path is not None and tmp_path.exists():
            os.unlink(tmp_path)


@router.get("", response_model=DatasetListResponse)
def list_datasets(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DatasetListResponse:
    base_query = db.query(Dataset).filter(Dataset.user_id == current_user.id)
    total = base_query.count()
    items = (
        base_query.order_by(Dataset.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return DatasetListResponse(
        items=[DatasetSummaryResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{dataset_id}", response_model=DatasetDetailResponse)
def get_dataset_detail(
    dataset: Dataset = Depends(get_owned_dataset),
    db: Session = Depends(get_db),
) -> DatasetDetailResponse:
    active_version = resolve_dataset_version(db, dataset)
    df = load_dataset_dataframe(dataset, version=active_version, nrows=10)
    preview = dataframe_preview_rows(df, limit=10)
    return DatasetDetailResponse(
        id=dataset.id,
        parent_dataset_id=dataset.parent_dataset_id,
        name=dataset.name,
        original_filename=dataset.original_filename,
        file_format=dataset.file_format,
        file_size_bytes=dataset.file_size_bytes,
        row_count=dataset.row_count,
        column_count=dataset.column_count,
        status=dataset.status,
        created_at=dataset.created_at,
        columns=[DatasetColumnResponse.model_validate(c) for c in dataset.columns],
        preview_rows=preview,
    )


@router.get("/{dataset_id}/download")
def download_dataset_csv(
    version_id: Optional[uuid.UUID] = Query(default=None),
    dataset: Dataset = Depends(get_owned_dataset),
    db: Session = Depends(get_db),
) -> Response:
    """Download the active or selected dataset version as a formula-sanitized CSV."""
    version = resolve_dataset_version(db, dataset, version_id=version_id)
    df = load_dataset_dataframe(dataset, version=version)
    safe_df = sanitize_dataframe_for_csv_export(df)
    csv_bytes = safe_df.to_csv(index=False).encode("utf-8")
    safe_filename = f"datapulse-dataset-{dataset.id}-v{version.version_number}.csv"
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/{dataset_id}", response_model=MessageResponse)
def delete_dataset(
    dataset: Dataset = Depends(get_owned_dataset),
    db: Session = Depends(get_db),
) -> MessageResponse:
    delete_dataset_record(db=db, dataset=dataset)
    return MessageResponse(message="Dataset deleted successfully.")
