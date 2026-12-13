"""FastAPI entrypoint.

/health is liveness: the process is up. It never touches dependencies, so a slow
LocalStack can't make the orchestrator restart a healthy API.
/ready is readiness: can this instance do real work right now?
"""

from collections.abc import Callable
from functools import cache

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from infrapilot import __version__, telemetry
from infrapilot.config import Settings, get_settings
from infrapilot.health import CheckResult, check_localstack, check_terraform
from infrapilot.logging_setup import configure_logging
from infrapilot.metrics import MetricsSpanProcessor, MetricsStore, make_metrics_router
from infrapilot.requests_api import GraphFactory, make_router
from infrapilot.telemetry import build_exporter

ReadinessCheck = Callable[[], CheckResult]


def default_checks(settings: Settings) -> list[ReadinessCheck]:
    timeout = settings.health_check_timeout_s
    return [
        lambda: check_localstack(settings.localstack_url, timeout),
        lambda: check_terraform(settings.terraform_bin, timeout),
    ]


def default_graph_factory(settings: Settings) -> GraphFactory:
    """Build the real graph on first use, not at import: importing the app (tests,
    /health) shouldn't open the SQLite file or load LiteLLM."""

    @cache
    def get_graph():
        from infrapilot.graph.build import build_graph
        from infrapilot.graph.checkpoint import open_checkpointer
        from infrapilot.intent import load_intent_classifier
        from infrapilot.llm import LiteLLMClient
        from infrapilot.terraform import TerraformRunner

        return build_graph(
            LiteLLMClient(
                settings.llm_models,
                settings.llm_timeout_s,
                settings.llm_num_retries,
                backoff_base_s=settings.llm_backoff_base_s,
                backoff_cap_s=settings.llm_backoff_cap_s,
            ),
            TerraformRunner(
                settings.terraform_bin,
                settings.terraform_timeout_s,
                settings.terraform_plugin_cache_dir,
                localstack_url=settings.localstack_url,
                init_retries=settings.terraform_init_retries,
            ),
            settings.classify_threshold,
            checkpointer=open_checkpointer(settings.checkpoint_db),
            intent=load_intent_classifier(settings.intent_model_dir),
        )

    return get_graph


def setup_observability(settings: Settings, store: MetricsStore) -> None:
    configure_logging()
    exporter = build_exporter(
        settings.otel_endpoint,
        settings.langfuse_host,
        settings.langfuse_public_key,
        settings.langfuse_secret_key.get_secret_value() if settings.langfuse_secret_key else None,
    )
    telemetry.configure(processors=[MetricsSpanProcessor(store)], exporter=exporter)


def create_app(
    checks: list[ReadinessCheck] | None = None,
    graph_factory: GraphFactory | None = None,
    metrics_store: MetricsStore | None = None,
) -> FastAPI:
    settings = get_settings()
    store = metrics_store or MetricsStore(settings.metrics_db)
    setup_observability(settings, store)
    readiness_checks = checks if checks is not None else default_checks(settings)

    app = FastAPI(title="InfraPilot API", version=__version__)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3001", "http://localhost:3000"],
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/ready")
    def ready() -> JSONResponse:
        results = [check() for check in readiness_checks]
        all_ok = all(r.ok for r in results)
        body = {
            "status": "ready" if all_ok else "not_ready",
            "checks": {r.name: {"ok": r.ok, "detail": r.detail} for r in results},
        }
        return JSONResponse(body, status_code=200 if all_ok else 503)

    app.include_router(make_metrics_router(lambda: store))
    app.include_router(make_router(graph_factory or default_graph_factory(settings)))

    return app


app = create_app()
