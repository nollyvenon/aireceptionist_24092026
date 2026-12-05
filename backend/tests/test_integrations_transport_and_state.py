"""Unit tests for the provider transport seam and the signed OAuth state."""

import asyncio
import base64
import json
import socket
from datetime import datetime, timedelta
from uuid import uuid4

import httpx
import pytest

from app.services.integrations import oauth_state, transport
from app.services.integrations.oauth_state import (
    STATE_TTL_SECONDS,
    InvalidOAuthStateError,
    OAuthState,
    issue_state,
    verify_state,
)
from app.services.integrations.transport import (
    HTTP_TIMEOUT_SECONDS,
    AccessExpiredError,
    AuthorizationRevokedError,
    IntegrationError,
    RemoteNotFoundError,
    client,
    error_for_status,
    is_public_address,
    override_transport,
    resolve_addresses,
    send,
)

NOW = datetime(2027, 1, 1, 12, 0, 0)


@pytest.fixture(autouse=True)
def _restore_transport():
    yield
    override_transport(None, None)


def _response(status: int) -> httpx.Response:
    return httpx.Response(status, json={})


# ---------------------------------------------------------------- addresses


@pytest.mark.parametrize(
    "address",
    [
        "10.0.0.1",
        "127.0.0.1",
        "169.254.1.1",
        "100.64.0.1",
        "192.168.1.5",
        "::1",
        "::ffff:10.0.0.1",
        "fe80::1",
    ],
)
def test_private_loopback_link_local_and_shared_addresses_are_refused(
    address: str,
) -> None:
    assert is_public_address(address) is False


@pytest.mark.parametrize(
    "address", ["8.8.8.8", "93.184.216.34", "2001:4860:4860::8888", "::ffff:8.8.8.8"]
)
def test_globally_routable_addresses_are_accepted(address: str) -> None:
    assert is_public_address(address) is True


def test_resolver_override_is_used_for_every_host() -> None:
    override_transport(None, resolver=lambda host: ["93.184.216.34", "93.184.216.35"])
    assert resolve_addresses("anything.example.test") == [
        "93.184.216.34",
        "93.184.216.35",
    ]


def test_system_resolution_returns_sorted_unique_addresses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    override_transport(None, None)
    infos = [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 0)),
    ]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: infos)
    assert resolve_addresses("example.test") == ["8.8.8.8", "93.184.216.34"]


def test_unresolvable_host_has_no_addresses(monkeypatch: pytest.MonkeyPatch) -> None:
    override_transport(None, None)

    def fail(*args, **kwargs):
        raise socket.gaierror("no such host")

    monkeypatch.setattr(socket, "getaddrinfo", fail)
    assert resolve_addresses("nowhere.invalid") == []


# ---------------------------------------------------------------- status mapping


def test_unauthorized_maps_to_access_expired() -> None:
    error = error_for_status(_response(401))
    assert isinstance(error, AccessExpiredError)
    assert error.status_code == 401 and error.retryable is False


def test_not_found_maps_to_remote_not_found() -> None:
    error = error_for_status(_response(404))
    assert isinstance(error, RemoteNotFoundError)
    assert error.status_code == 404 and error.retryable is False


@pytest.mark.parametrize("status", [429, 500, 503])
def test_rate_limit_and_server_errors_are_retryable(status: int) -> None:
    error = error_for_status(_response(status))
    assert type(error) is IntegrationError
    assert error.retryable is True
    assert error.status_code == status
    assert str(error) == f"The provider returned HTTP {status}."


@pytest.mark.parametrize("status", [400, 403, 409, 422])
def test_other_client_errors_are_not_retryable(status: int) -> None:
    error = error_for_status(_response(status))
    assert error.retryable is False and error.status_code == status


def test_authorization_revoked_error_carries_its_defaults() -> None:
    error = AuthorizationRevokedError()
    assert error.status_code == 400 and error.retryable is False
    assert "revoked" in str(error)


def test_remote_not_found_and_expired_messages_have_defaults() -> None:
    assert "not found" in str(RemoteNotFoundError())
    assert "rejected the access token" in str(AccessExpiredError())


# ---------------------------------------------------------------- send and client


def test_send_returns_the_response_when_the_status_is_expected() -> None:
    override_transport(
        httpx.MockTransport(lambda request: httpx.Response(201, json={"id": "x"}))
    )
    response = _run_send(expected=(201,))
    assert response.json() == {"id": "x"}


def test_send_raises_when_the_status_is_not_expected() -> None:
    override_transport(
        httpx.MockTransport(lambda request: httpx.Response(500, json={}))
    )
    with pytest.raises(IntegrationError) as excinfo:
        _run_send(expected=(200,))
    assert excinfo.value.retryable is True and excinfo.value.status_code == 500


def test_a_network_failure_is_retryable() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    override_transport(httpx.MockTransport(refuse))
    with pytest.raises(IntegrationError) as excinfo:
        _run_send(expected=(200,))
    assert excinfo.value.retryable is True
    assert "ConnectError" in str(excinfo.value)


def test_send_passes_form_params_content_and_headers_through() -> None:
    seen: dict = {}

    def capture(request: httpx.Request) -> httpx.Response:
        seen["body"] = request.content
        seen["query"] = dict(request.url.params)
        seen["header"] = request.headers["X-Test"]
        return httpx.Response(200, json={})

    override_transport(httpx.MockTransport(capture))
    asyncio.run(
        send(
            "POST",
            "https://example.test/items",
            expected=(200,),
            headers={"X-Test": "yes"},
            content=b"raw-bytes",
            params={"page": "2"},
        )
    )
    assert seen == {"body": b"raw-bytes", "query": {"page": "2"}, "header": "yes"}


def test_client_never_follows_redirects_and_uses_the_timeout() -> None:
    http = client()
    assert http.follow_redirects is False
    assert http.timeout.read == HTTP_TIMEOUT_SECONDS
    assert http.headers["User-Agent"] == transport.USER_AGENT


def _run_send(**kwargs):
    return asyncio.run(send("GET", "https://example.test/resource", **kwargs))


# ---------------------------------------------------------------- OAuth state


def _issue(provider: str = "google_calendar") -> tuple[str, object, object]:
    tenant_id, user_id = uuid4(), uuid4()
    return (
        issue_state(tenant_id=tenant_id, user_id=user_id, provider=provider, now=NOW),
        tenant_id,
        user_id,
    )


def test_a_state_verifies_for_its_provider_and_returns_its_claims() -> None:
    state, tenant_id, user_id = _issue("outlook_calendar")
    verified = verify_state(
        state, now=NOW + timedelta(seconds=60), provider="outlook_calendar"
    )
    assert verified == OAuthState(
        tenant_id=tenant_id, user_id=user_id, provider="outlook_calendar"
    )


def test_a_state_verifies_without_a_provider_check() -> None:
    state, _, _ = _issue("hubspot")
    assert verify_state(state, now=NOW).provider == "hubspot"


def test_a_state_issued_for_another_provider_is_refused() -> None:
    state, _, _ = _issue("salesforce")
    with pytest.raises(InvalidOAuthStateError, match="another provider"):
        verify_state(state, now=NOW, provider="hubspot")


def test_an_expired_state_is_refused() -> None:
    state, _, _ = _issue()
    with pytest.raises(InvalidOAuthStateError, match="expired"):
        verify_state(state, now=NOW + timedelta(seconds=STATE_TTL_SECONDS))


def test_a_tampered_state_fails_the_signature_check() -> None:
    state, _, _ = _issue()
    body, signature = state.split(".")
    forged = _replace_claim(body, "p", "hubspot")
    with pytest.raises(InvalidOAuthStateError, match="bad signature"):
        verify_state(f"{forged}.{signature}", now=NOW)


def test_a_state_with_the_wrong_shape_is_refused() -> None:
    for malformed in ["no-dot-here", "one.two.three", ""]:
        with pytest.raises(InvalidOAuthStateError, match="malformed state"):
            verify_state(malformed, now=NOW)


def test_a_signed_state_with_unreadable_claims_is_refused() -> None:
    body = _b64(b"this is not json")
    with pytest.raises(InvalidOAuthStateError, match="malformed claims"):
        verify_state(f"{body}.{oauth_state._sign(body)}", now=NOW)


def test_a_signed_state_missing_claims_is_refused() -> None:
    body = _b64(b'{"t": "not-a-uuid"}')
    with pytest.raises(InvalidOAuthStateError, match="malformed claims"):
        verify_state(f"{body}.{oauth_state._sign(body)}", now=NOW)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _replace_claim(body: str, key: str, value: str) -> str:
    padded = body + "=" * (-len(body) % 4)
    claims = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
    claims[key] = value
    return _b64(
        json.dumps(claims, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
