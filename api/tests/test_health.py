from fastapi.testclient import TestClient

from infrapilot import __version__
from infrapilot.health import CheckResult
from infrapilot.main import create_app


def _client(*results: CheckResult) -> TestClient:
    return TestClient(create_app(checks=[lambda r=r: r for r in results]))


def test_health_is_ok_without_touching_dependencies():
    # A failing dependency must not affect liveness.
    client = _client(CheckResult("localstack", False, "down"))
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


def test_ready_returns_200_when_all_checks_pass():
    client = _client(CheckResult("localstack", True, "ok"), CheckResult("terraform", True, "ok"))
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


def test_ready_returns_503_and_names_the_failing_check():
    client = _client(
        CheckResult("localstack", False, "unreachable: ConnectError"),
        CheckResult("terraform", True, "ok"),
    )
    response = client.get("/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["localstack"] == {"ok": False, "detail": "unreachable: ConnectError"}
    assert body["checks"]["terraform"]["ok"] is True
