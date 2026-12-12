"""FastAPI entrypoint.

/health is liveness: the process is up. It never touches dependencies, so a slow
LocalStack can't make the orchestrator restart a healthy API.
/ready is readiness: can this instance do real work right now?
"""

from collections.abc import Callable

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from infrapilot import __version__
from infrapilot.config import Settings, get_settings
from infrapilot.health import CheckResult, check_localstack, check_terraform

ReadinessCheck = Callable[[], CheckResult]


def default_checks(settings: Settings) -> list[ReadinessCheck]:
    timeout = settings.health_check_timeout_s
    return [
        lambda: check_localstack(settings.localstack_url, timeout),
        lambda: check_terraform(settings.terraform_bin, timeout),
    ]


def create_app(checks: list[ReadinessCheck] | None = None) -> FastAPI:
    settings = get_settings()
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

    return app


app = create_app()
