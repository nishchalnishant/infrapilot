import pytest

from infrapilot.config import get_settings


@pytest.fixture(autouse=True)
def isolated_metrics_db(tmp_path, monkeypatch):
    """Never write .data/metrics.sqlite from tests, and never export spans."""
    monkeypatch.setenv("INFRAPILOT_METRICS_DB", str(tmp_path / "metrics.sqlite"))
    for var in ("OTEL_ENDPOINT", "LANGFUSE_HOST", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
        monkeypatch.delenv(f"INFRAPILOT_{var}", raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
