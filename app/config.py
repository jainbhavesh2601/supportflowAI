from functools import lru_cache

from pydantic import Field, SecretStr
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
    embedding_request_dimensions: int | None = Field(default=None, ge=1536, le=1536)
    answer_model: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
