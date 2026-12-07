import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.logging import configure_logging

settings = get_settings()
logger = configure_logging("DEBUG" if settings.DEBUG else "INFO")

app = FastAPI(
    title=settings.APP_NAME,
    version="0.3.0",
    description="DataPulse AI-Powered Data Analytics, ML & Forecasting Workbench",
    docs_url="/docs" if settings.ENVIRONMENT != "production" else None,
    redoc_url=None,
)


@app.middleware("http")
async def request_monitoring_and_security_headers(request: Request, call_next):
    request_id = str(uuid.uuid4())
    t0 = time.perf_counter()
    response = await call_next(request)
    duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; frame-ancestors 'none'; object-src 'none'"
    )

    logger.info(
        "HTTP request completed",
        extra={
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": duration_ms,
        },
    )
    return response


# Register CORS last so it wraps responses from inner middlewares and exception handlers.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.exception_handler(OperationalError)
async def database_operational_error_handler(request: Request, exc: OperationalError):
    logger.error(
        "Database operational error on %s %s (%s)",
        request.method,
        request.url.path,
        type(exc).__name__,
    )
    return JSONResponse(
        status_code=503,
        content={
            "detail": (
                "Database connection unavailable. Please verify PostgreSQL is running "
                "and DATABASE_URL credentials in backend/.env are valid."
            )
        },
    )


@app.exception_handler(FileNotFoundError)
async def stored_file_missing_handler(request: Request, exc: FileNotFoundError):
    logger.warning(
        "Stored dataset file missing on %s %s: %s",
        request.method,
        request.url.path,
        exc,
    )
    return JSONResponse(
        status_code=404,
        content={
            "detail": (
                "Dataset file is missing from server storage (temporary free-tier "
                "storage resets on redeploy). Please delete and re-upload this dataset."
            )
        },
    )


@app.exception_handler(Exception)
async def safe_unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "An internal server error occurred. Please try again."},
    )


app.include_router(api_router)


@app.get("/", tags=["Health"])
def root_status() -> dict[str, str]:
    return {"status": "ok", "message": "DataPulse API server is running."}
