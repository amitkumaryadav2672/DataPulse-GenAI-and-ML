from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "DataPulse"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False

    DATABASE_URL: str = "postgresql+psycopg://postgres:postgres@localhost:5432/datapulse"

    JWT_SECRET_KEY: str = "dev-only-insecure-secret-key-change-before-production-32bytes"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    STORAGE_DIR: str = "./storage"
    MAX_UPLOAD_SIZE_MB: int = 100
    MAX_XLSX_UNCOMPRESSED_MB: int = 500
    MAX_ROWS: int = 250_000_000
    MAX_COLUMNS: int = 500_000

    RATE_LIMIT_ENABLED: bool = True
    AUTH_RATE_LIMIT_PER_MINUTE: int = 20
    UPLOAD_RATE_LIMIT_PER_MINUTE: int = 15
    REPORT_RATE_LIMIT_PER_MINUTE: int = 15
    COMPUTE_RATE_LIMIT_PER_MINUTE: int = 30
    TRUSTED_PROXIES: str = ""

    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_TIMEOUT_SECONDS: float = 30.0
    MAX_ML_ROWS: int = 50_000

    @field_validator("DATABASE_URL")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        if value.startswith("postgres://"):
            return "postgresql+psycopg://" + value[len("postgres://") :]
        if value.startswith("postgresql://"):
            return "postgresql+psycopg://" + value[len("postgresql://") :]
        return value

    @property
    def trusted_proxies_list(self) -> List[str]:
        return [p.strip() for p in self.TRUSTED_PROXIES.split(",") if p.strip()]

    @field_validator("JWT_SECRET_KEY")
    @classmethod
    def validate_jwt_secret(cls, value: str, info) -> str:
        env = info.data.get("ENVIRONMENT", "development").lower()
        if env == "production" and (
            not value or "dev-only-insecure" in value or len(value) < 32
        ):
            raise ValueError(
                "A strong JWT_SECRET_KEY (at least 32 chars) must be set in production."
            )
        return value

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def max_upload_size_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    @property
    def storage_path(self) -> Path:
        return Path(self.STORAGE_DIR).resolve()


@lru_cache
def get_settings() -> Settings:
    return Settings()
