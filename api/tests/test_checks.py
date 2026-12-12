import httpx

from infrapilot.health import check_localstack, check_terraform


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_localstack_ok_on_200():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/_localstack/health"
        return httpx.Response(200, json={"services": {}})

    result = check_localstack("http://localstack:4566/", 1.0, client=_client(handler))
    assert result.ok


def test_localstack_not_ok_on_error_status():
    result = check_localstack(
        "http://localstack:4566", 1.0, client=_client(lambda r: httpx.Response(500))
    )
    assert not result.ok
    assert result.detail == "HTTP 500"


def test_localstack_not_ok_when_unreachable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    result = check_localstack("http://localstack:4566", 1.0, client=_client(handler))
    assert not result.ok
    assert "ConnectError" in result.detail


def test_terraform_missing_binary():
    result = check_terraform("definitely-not-terraform-xyz", 1.0)
    assert not result.ok
    assert "not found" in result.detail
