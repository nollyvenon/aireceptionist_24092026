"""HTTP access to third-party providers: one client factory, address checks, and the error types.

Every provider call goes through send(). A failure is an IntegrationError that says whether the
job queue should retry it, so a rejected request is never retried forever and a timeout is never
dropped. Error messages name the HTTP status only. They never include a response body or a token.

override_transport() exists for the test suite: contract tests pass a recorded-contract transport
through it. Production code never sets it.
"""

import ipaddress
import socket
from collections.abc import Callable, Iterable
from typing import Any

import httpx

HTTP_TIMEOUT_SECONDS = 15.0
USER_AGENT = "VoiceDesk-Integrations/1.0"

_transport: httpx.AsyncBaseTransport | None = None
_resolver: Callable[[str], Iterable[str]] | None = None


class IntegrationError(Exception):
    """A provider call failed. `retryable` tells the job queue whether trying again can help."""

    def __init__(
        self, message: str, *, retryable: bool, status_code: int | None = None
    ) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.status_code = status_code


class AccessExpiredError(IntegrationError):
    """The provider rejected the access token (HTTP 401). A refresh and one retry can fix it."""

    def __init__(
        self, message: str = "The provider rejected the access token."
    ) -> None:
        super().__init__(message, retryable=False, status_code=401)


class AuthorizationRevokedError(IntegrationError):
    """The provider refused the refresh token. The workspace must connect again."""

    def __init__(
        self, message: str = "The authorization was revoked or has expired."
    ) -> None:
        super().__init__(message, retryable=False, status_code=400)


class RemoteNotFoundError(IntegrationError):
    """The record no longer exists at the provider."""

    def __init__(
        self, message: str = "The record was not found at the provider."
    ) -> None:
        super().__init__(message, retryable=False, status_code=404)


def override_transport(
    transport: httpx.AsyncBaseTransport | None,
    resolver: Callable[[str], Iterable[str]] | None = None,
) -> None:
    """Test seam: route provider calls through a transport, and resolve names with a fixed resolver."""
    global _transport, _resolver
    _transport = transport
    _resolver = resolver


def client() -> httpx.AsyncClient:
    """A client with timeouts that never follows redirects, so credentials stay with the first host."""
    return httpx.AsyncClient(
        transport=_transport,
        timeout=HTTP_TIMEOUT_SECONDS,
        follow_redirects=False,
        headers={"User-Agent": USER_AGENT},
    )


def resolve_addresses(host: str) -> list[str]:
    """Every address a host name resolves to. An unresolvable name has none."""
    if _resolver is not None:
        return list(_resolver(host))
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return []
    return sorted({info[4][0] for info in infos})


def is_public_address(address: str) -> bool:
    """True only for globally routable addresses. Private, loopback, link-local and shared ranges are refused."""
    ip = ipaddress.ip_address(address)
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global


def error_for_status(response: httpx.Response) -> IntegrationError:
    code = response.status_code
    if code == 401:
        return AccessExpiredError()
    if code == 404:
        return RemoteNotFoundError()
    retryable = code == 429 or code >= 500
    return IntegrationError(
        f"The provider returned HTTP {code}.", retryable=retryable, status_code=code
    )


async def send(
    method: str,
    url: str,
    *,
    expected: tuple[int, ...],
    headers: dict[str, str] | None = None,
    json_body: Any = None,
    form: dict[str, str] | None = None,
    params: dict[str, str] | None = None,
    content: bytes | None = None,
) -> httpx.Response:
    """Send one request. Any status outside `expected` raises an IntegrationError.

    `content` sends the exact bytes given, which a signed webhook body needs. Other callers pass
    json_body or form and let httpx encode them.
    """
    try:
        async with client() as http:
            response = await http.request(
                method,
                url,
                headers=headers,
                json=json_body,
                data=form,
                params=params,
                content=content,
            )
    except httpx.HTTPError as exc:
        raise IntegrationError(
            f"Could not reach the provider ({type(exc).__name__}).", retryable=True
        ) from exc
    if response.status_code in expected:
        return response
    raise error_for_status(response)
