"""Runtime settings, read from environment variables prefixed with INFRAPILOT_."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="INFRAPILOT_", env_file=".env", extra="ignore")

    localstack_url: str = "http://localhost:4566"
    terraform_bin: str = "terraform"
    # Every external call gets a timeout (see CLAUDE.md, safety requirements).
    health_check_timeout_s: float = 2.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
