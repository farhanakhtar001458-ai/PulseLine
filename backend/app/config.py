from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "app" / "data"


class Settings(BaseSettings):
    """Runtime configuration.

    Secrets are read from the server environment only. Nothing here is ever sent to
    the browser or bundled into the web/mobile clients.
    """

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "PulseLine — AI-Powered Smart Healthcare Navigator"
    environment: str = Field(default="development")
    api_v1_prefix: str = "/api/v1"
    debug: bool = False

    # Database. SQLite is used for local development; set DATABASE_URL to a
    # PostgreSQL URL (Neon/Supabase/Render) in production.
    database_url: str = f"sqlite:///{BASE_DIR / 'pulseline.db'}"

    # Auth
    jwt_secret: str = "dev-only-insecure-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60
    refresh_token_days: int = 14

    # CORS — only these origins may call the API from a browser.
    cors_origins: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8081",
    ]

    # Rate limiting (in-process token bucket; swap for Redis in production)
    rate_limit_per_minute: int = 120
    auth_rate_limit_per_minute: int = 20

    # AI providers (all optional — the app degrades explicitly when absent)
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.0-flash"
    gemini_embedding_model: str = "text-embedding-004"
    sarvam_api_key: str | None = None
    sarvam_stt_model: str = "saaras:v4"
    sarvam_tts_model: str = "bulbul:v4-flash"
    # Must belong to sarvam_tts_model. Empty = safe default for the model
    # (persona ID for v4-flash, "meera" for v3).
    sarvam_tts_speaker: str | None = None
    google_maps_api_key: str | None = None

    # Storage: local private dir by default; S3-compatible config for production
    storage_dir: Path = BASE_DIR / "storage" / "private"
    storage_access_key: str | None = None
    storage_secret_key: str | None = None
    storage_bucket: str | None = None
    storage_endpoint: str | None = None
    signed_url_ttl_seconds: int = 300

    # Firebase Cloud Messaging (server-side only)
    firebase_service_account_json: str | None = None

    # Pricing engine policy
    min_providers_for_range: int = 3
    price_freshness_days: int = 180
    max_report_upload_mb: int = 10

    @model_validator(mode="after")
    def validate_production_settings(self) -> "Settings":
        if self.environment.lower() == "production":
            if self.jwt_secret == "dev-only-insecure-secret-change-me" or len(self.jwt_secret) < 32:
                raise ValueError(
                    "JWT_SECRET must be explicitly set to a strong random secret (>=32 chars) in production."
                )
            if self.database_url.startswith("sqlite"):
                raise ValueError(
                    "DATABASE_URL must point to PostgreSQL in production (SQLite is for local development)."
                )
        return self

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    def ai_status(self) -> dict:
        return {
            "gemini_configured": bool(self.gemini_api_key),
            "sarvam_configured": bool(self.sarvam_api_key),
            "google_maps_configured": bool(self.google_maps_api_key),
            "storage_bucket_configured": bool(self.storage_bucket),
            "fcm_configured": bool(self.firebase_service_account_json),
        }


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    return settings
