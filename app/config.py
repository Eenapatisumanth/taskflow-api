from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./taskflow.db"
    jwt_secret: str = "dev-only-secret-change-me-in-production"  # set JWT_SECRET in prod
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 30
    rate_limit_per_minute: int = 120
    login_rate_limit_per_minute: int = 10


@lru_cache
def get_settings() -> Settings:
    return Settings()
