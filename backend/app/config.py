from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ModelPilot AI"
    app_version: str = "0.1.0"
    app_env: str = "development"

    gemini_api_key: str | None = None
    modelpilot_api_key: str | None = None
    database_url: str = "sqlite+aiosqlite:///./modelpilot.db"

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    configured_gemini_models: str = "gemini-3.5-flash-lite,gemini-3.5-flash,gemini-3.1-pro-preview"
    compiler_model: str = "gemini-3.5-flash-lite"
    default_timeout_seconds: float = 60.0
    rate_limit_requests_per_minute: int = 60
    max_request_body_bytes: int = 1_048_576

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def configured_model_list(self) -> List[str]:
        return [
            model_id.strip()
            for model_id in self.configured_gemini_models.split(",")
            if model_id.strip()
        ]

    @property
    def gemini_configured(self) -> bool:
        return bool(
            self.gemini_api_key
            and self.gemini_api_key.strip()
            and self.gemini_api_key.strip() != "your_gemini_api_key"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
