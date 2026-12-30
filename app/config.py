from functools import lru_cache

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    jwt_secret: SecretStr = Field(min_length=32)
    jwt_expiry_minutes: int = Field(default=30, ge=1, le=1440)
    redis_url: str = "redis://localhost:6379/0"
    ai_api_key: SecretStr | None = None
    ai_base_url: str | None = None
    embedding_model: str | None = None
    embedding_dimensions: int = Field(default=1536)
    embedding_request_dimensions: int | None = None
    answer_model: str | None = None
    auto_analyze_new_tickets: bool = False
    escalate_high_priority: bool = True
    escalate_negative_sentiment: bool = True
    rate_limit_enabled: bool = True
    rate_limit_key_prefix: str = Field(
        default="supportflow:rate-limit:v1",
        min_length=1,
        max_length=100,
        pattern=r"^[A-Za-z0-9:_-]+$",
    )
    rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)
    rate_limit_login: int = Field(default=10, ge=1, le=10000)
    rate_limit_registration: int = Field(default=5, ge=1, le=10000)
    rate_limit_ai: int = Field(default=20, ge=1, le=10000)
    rate_limit_default: int = Field(default=300, ge=1, le=10000)
    rate_limit_upload: int = Field(default=10, ge=1, le=10000)
    job_recovery_stale_seconds: int = Field(default=3600, ge=60, le=86400)
    auto_recovery_enabled: bool = False
    auto_recovery_max_attempts: int = Field(default=3, ge=1, le=10)

    @model_validator(mode="after")
    def validate_embedding_dimensions(self):
        if self.embedding_dimensions not in (768, 1536):
            raise ValueError("embedding_dimensions must be 768 or 1536")
        if self.embedding_request_dimensions not in (None, self.embedding_dimensions):
            raise ValueError("requested dimensions must match embedding_dimensions")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
