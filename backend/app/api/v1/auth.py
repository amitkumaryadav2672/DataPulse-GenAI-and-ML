import json
import shutil
from datetime import datetime, timezone
from typing import Any, Dict, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import rate_limit
from app.core.security import create_access_token, hash_password, verify_password
from app.models.analytics import AnalyticsQuery
from app.models.dataset import Dataset
from app.models.evaluation import Evaluation
from app.models.forecast import Forecast
from app.models.ml import ModelRun
from app.models.report import Report
from app.models.user import User
from app.schemas.auth import (
    AccountDeleteRequest,
    AccountDeleteResponse,
    AuthTokenResponse,
    LoginRequest,
    LogoutResponse,
    PasswordChangeRequest,
    ProfileUpdateRequest,
    SignupRequest,
    UserResponse,
)
from app.services.dataset_service import collect_user_storage_keys
from app.services.pdf_service import render_markdown_to_pdf
from app.services.storage_service import StorageService

router = APIRouter(prefix="/auth", tags=["Authentication"])

_auth_rate_limit = Depends(
    rate_limit("auth", lambda: get_settings().AUTH_RATE_LIMIT_PER_MINUTE)
)


@router.post(
    "/signup",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[_auth_rate_limit],
)
def signup(payload: SignupRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    existing = db.query(User).filter(User.email == payload.email).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(
        subject=str(user.id), extra_claims={"tv": user.token_version}
    )
    return AuthTokenResponse(
        access_token=token,
        user=UserResponse.model_validate(user),
    )


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    dependencies=[_auth_rate_limit],
)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    user = db.query(User).filter(User.email == payload.email).first()
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is inactive.",
        )

    token = create_access_token(
        subject=str(user.id), extra_claims={"tv": user.token_version}
    )
    return AuthTokenResponse(
        access_token=token,
        user=UserResponse.model_validate(user),
    )


@router.post("/logout", response_model=LogoutResponse)
def logout(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LogoutResponse:
    current_user.token_version += 1
    db.commit()
    return LogoutResponse(message="Logged out and active tokens revoked.")


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)) -> UserResponse:
    return UserResponse.model_validate(current_user)


@router.patch(
    "/me",
    response_model=UserResponse,
    dependencies=[_auth_rate_limit],
)
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserResponse:
    current_user.full_name = payload.full_name
    db.commit()
    db.refresh(current_user)
    return UserResponse.model_validate(current_user)


@router.post(
    "/change-password",
    response_model=AuthTokenResponse,
    dependencies=[_auth_rate_limit],
)
def change_password(
    payload: PasswordChangeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    if not verify_password(payload.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect.",
        )
    if payload.current_password == payload.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be different from your current password.",
        )

    current_user.hashed_password = hash_password(payload.new_password)
    current_user.token_version += 1
    db.commit()
    db.refresh(current_user)

    token = create_access_token(
        subject=str(current_user.id),
        extra_claims={"tv": current_user.token_version},
    )
    return AuthTokenResponse(
        access_token=token,
        user=UserResponse.model_validate(current_user),
    )


def _build_account_export_markdown(export_payload: Dict[str, Any]) -> str:
    profile = export_payload["profile"]
    datasets = export_payload["datasets"]
    model_runs = export_payload["model_runs"]
    forecasts = export_payload["forecasts"]
    queries = export_payload["analytics_queries"]
    reports = export_payload["reports"]
    evaluations = export_payload["evaluations"]

    lines = [
        "# DataPulse Account Data Export",
        "",
        "## 1. Account Profile",
        f"- **Full Name:** {profile.get('full_name') or 'N/A'}",
        f"- **Email Address:** {profile.get('email')}",
        f"- **User ID:** {profile.get('id')}",
        f"- **Account Status:** {'Active' if profile.get('is_active') else 'Inactive'}",
        f"- **Account Created:** {profile.get('created_at')}",
        f"- **Exported At (UTC):** {export_payload.get('exported_at')}",
        "",
        "## 2. Workspace Summary",
        f"- **Uploaded Datasets:** {len(datasets)}",
        f"- **ML Model Runs:** {len(model_runs)}",
        f"- **Forecasts:** {len(forecasts)}",
        f"- **AI Analytics Queries:** {len(queries)}",
        f"- **Generated Reports:** {len(reports)}",
        f"- **Evaluations:** {len(evaluations)}",
        "",
        f"## 3. Uploaded Datasets ({len(datasets)})",
    ]
    if datasets:
        for d in datasets:
            lines.append(
                f"- **{d['name']}** ({d['original_filename']}): {d['file_format'].upper()}, "
                f"{d['row_count']} rows x {d['column_count']} columns, status {d['status']} "
                f"(created {d['created_at']})"
            )
    else:
        lines.append("- No datasets uploaded.")

    lines.extend(["", f"## 4. Machine Learning Runs ({len(model_runs)})"])
    if model_runs:
        for m in model_runs:
            target = m["target_column"] or "unsupervised"
            best = m["best_model_name"] or "N/A"
            lines.append(
                f"- **{m['task_type'].capitalize()}** (target: {target}): best model {best}, "
                f"metric {m['selection_metric']}, status {m['status']} ({m['created_at']})"
            )
    else:
        lines.append("- No ML runs recorded.")

    lines.extend(["", f"## 5. Time-Series Forecasts ({len(forecasts)})"])
    if forecasts:
        for f in forecasts:
            lines.append(
                f"- **{f['target_column']}** over {f['date_column']}: {f['model_used']}, "
                f"frequency {f['detected_frequency']}, horizon {f['horizon']} ({f['created_at']})"
            )
    else:
        lines.append("- No forecasts recorded.")

    lines.extend(["", f"## 6. AI Analytics Queries ({len(queries)})"])
    if queries:
        for q in queries:
            summary = (q.get("explanation") or "").strip()
            suffix = f" -- {summary[:160]}" if summary else ""
            lines.append(f"- **{q['question']}** [{q['status']}]{suffix} ({q['created_at']})")
    else:
        lines.append("- No analytics queries recorded.")

    lines.extend(["", f"## 7. Generated Business Reports ({len(reports)})"])
    if reports:
        for r in reports:
            fact = "Passed" if r["factuality_passed"] else "Failed"
            lines.append(
                f"- **{r['title']}** ({str(r['format']).upper()}, Factuality: {fact}) "
                f"({r['created_at']})"
            )
    else:
        lines.append("- No reports generated.")

    lines.extend(["", f"## 8. Evaluation Benchmarks ({len(evaluations)})"])
    if evaluations:
        for e in evaluations:
            lines.append(
                f"- **{e['evaluation_type']}**: {e['passed_cases']}/{e['total_cases']} passed "
                f"({e['accuracy_pct']}%) ({e['created_at']})"
            )
    else:
        lines.append("- No evaluations recorded.")

    return "\n".join(lines) + "\n"


@router.get("/me/export", dependencies=[_auth_rate_limit])
def export_account_data(
    format: Literal["pdf", "json"] = Query(default="pdf"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    datasets = (
        db.query(Dataset)
        .filter(Dataset.user_id == current_user.id)
        .order_by(Dataset.created_at.desc())
        .all()
    )
    model_runs = (
        db.query(ModelRun)
        .filter(ModelRun.user_id == current_user.id)
        .order_by(ModelRun.created_at.desc())
        .all()
    )
    forecasts = (
        db.query(Forecast)
        .filter(Forecast.user_id == current_user.id)
        .order_by(Forecast.created_at.desc())
        .all()
    )
    analytics_queries = (
        db.query(AnalyticsQuery)
        .filter(AnalyticsQuery.user_id == current_user.id)
        .order_by(AnalyticsQuery.created_at.desc())
        .all()
    )
    reports = (
        db.query(Report)
        .filter(Report.user_id == current_user.id)
        .order_by(Report.created_at.desc())
        .all()
    )
    evaluations = (
        db.query(Evaluation)
        .filter(Evaluation.user_id == current_user.id)
        .order_by(Evaluation.created_at.desc())
        .all()
    )

    export_payload = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "profile": UserResponse.model_validate(current_user).model_dump(mode="json"),
        "datasets": [
            {
                "id": str(d.id),
                "name": d.name,
                "original_filename": d.original_filename,
                "file_format": d.file_format,
                "file_size_bytes": d.file_size_bytes,
                "row_count": d.row_count,
                "column_count": d.column_count,
                "status": d.status,
                "created_at": d.created_at.isoformat(),
            }
            for d in datasets
        ],
        "model_runs": [
            {
                "id": str(m.id),
                "dataset_id": str(m.dataset_id),
                "task_type": m.task_type,
                "target_column": m.target_column,
                "best_model_name": m.best_model_name,
                "selection_metric": m.selection_metric,
                "status": m.status,
                "created_at": m.created_at.isoformat(),
            }
            for m in model_runs
        ],
        "forecasts": [
            {
                "id": str(f.id),
                "dataset_id": str(f.dataset_id),
                "date_column": f.date_column,
                "target_column": f.target_column,
                "detected_frequency": f.detected_frequency,
                "horizon": f.horizon,
                "model_used": f.model_used,
                "created_at": f.created_at.isoformat(),
            }
            for f in forecasts
        ],
        "analytics_queries": [
            {
                "id": str(q.id),
                "dataset_id": str(q.dataset_id),
                "question": q.question,
                "status": q.status,
                "explanation": q.explanation,
                "created_at": q.created_at.isoformat(),
            }
            for q in analytics_queries
        ],
        "reports": [
            {
                "id": str(r.id),
                "dataset_id": str(r.dataset_id),
                "title": r.title,
                "format": r.format,
                "factuality_passed": r.factuality_passed,
                "created_at": r.created_at.isoformat(),
            }
            for r in reports
        ],
        "evaluations": [
            {
                "id": str(e.id),
                "dataset_id": str(e.dataset_id) if e.dataset_id else None,
                "evaluation_type": e.evaluation_type,
                "total_cases": e.total_cases,
                "passed_cases": e.passed_cases,
                "accuracy_pct": e.accuracy_pct,
                "created_at": e.created_at.isoformat(),
            }
            for e in evaluations
        ],
    }

    if format == "json":
        return Response(
            content=json.dumps(export_payload, indent=2),
            media_type="application/json",
            headers={
                "Content-Disposition": 'attachment; filename="datapulse-account-export.json"',
                "Cache-Control": "no-store",
            },
        )

    pdf_bytes = render_markdown_to_pdf(
        "DataPulse Account Data Export",
        _build_account_export_markdown(export_payload),
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'attachment; filename="datapulse-account-export.pdf"',
            "Cache-Control": "no-store",
        },
    )


@router.delete(
    "/me",
    response_model=AccountDeleteResponse,
    dependencies=[_auth_rate_limit],
)
def delete_account(
    payload: AccountDeleteRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AccountDeleteResponse:
    if not verify_password(payload.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect.",
        )

    storage_svc = StorageService()
    keys_to_delete = collect_user_storage_keys(db, current_user.id)
    user_dir = (storage_svc.base_dir / str(current_user.id)).resolve()

    db.delete(current_user)
    db.commit()

    for key in keys_to_delete:
        storage_svc.delete_file(key)

    if user_dir.exists() and user_dir.is_relative_to(storage_svc.base_dir):
        shutil.rmtree(user_dir, ignore_errors=True)

    return AccountDeleteResponse(
        message="Account and all associated workspace data have been permanently deleted."
    )
