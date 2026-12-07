from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.v1 import (
    analytics,
    auth,
    datasets,
    evaluations,
    forecasts,
    models,
    profiling,
    reports,
)
from app.core.database import get_db

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(datasets.router)
api_router.include_router(profiling.router)
api_router.include_router(models.router)
api_router.include_router(forecasts.router)
api_router.include_router(analytics.router)
api_router.include_router(reports.router)
api_router.include_router(evaluations.router)


@api_router.get("", tags=["Health"])
def api_root_status() -> dict[str, str]:
    return {"status": "ok", "message": "DataPulse API server is running."}


@api_router.get("/health", tags=["Health"])
def health_check(db: Session = Depends(get_db)) -> dict[str, str]:
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection failed.",
        ) from exc
    return {"status": "ok", "database": "connected"}
