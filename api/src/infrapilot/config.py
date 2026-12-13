"""Runtime settings, read from environment variables prefixed with INFRAPILOT_."""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="INFRAPILOT_", env_file=".env", extra="ignore")

    localstack_url: str = "http://localhost:4566"
    terraform_bin: str = "terraform"
    terraform_timeout_s: float = 300.0
    # Shared provider cache so each request's `init` doesn't re-download the AWS
    # provider (~100 MB). Unset = no cache.
    terraform_plugin_cache_dir: str | None = None
    checkpoint_db: str = ".data/checkpoints.sqlite"
    # Every external call gets a timeout (see CLAUDE.md, safety requirements).
    health_check_timeout_s: float = 2.0

    # LLM access goes through LiteLLM, so the model is just a string (ADR 010).
    # Ordered: first is preferred, the rest are fallbacks (ADR 028). Env: a JSON list.
    llm_models: list[str] = ["gemini/gemini-flash-lite-latest", "groq/openai/gpt-oss-20b"]
    llm_timeout_s: float = 20.0
    llm_num_retries: int = 2  # per model, on transient errors only
    llm_backoff_base_s: float = 0.5
    llm_backoff_cap_s: float = 8.0
    terraform_init_retries: int = 2  # `init` only: it downloads providers

    # Observability (ADR 032). With no endpoint and no Langfuse keys, nothing is exported.
    otel_endpoint: str | None = None  # full OTLP/HTTP traces URL
    langfuse_host: str | None = None  # e.g. http://localhost:3000
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    metrics_db: str = ".data/metrics.sqlite"

    # Below this classifier confidence the graph asks the user instead of guessing.
    classify_threshold: float = 0.7
    # Fine-tuned intent model (ml/export.py). If the directory has no model files, the
    # graph falls back to the keyword classifier. Set to "" to force the stub.
    intent_model_dir: str | None = "../ml/artifacts/intent-onnx"


@lru_cache
def get_settings() -> Settings:
    return Settings()
