"""Live connection checks: one read-only request per provider, made with the workspace's credentials.

Messages describe the outcome in plain words. They never include a credential value.
"""

from dataclasses import dataclass

import httpx

from app.services.provider_catalog import PROVIDERS, detect_mode

CHECK_TIMEOUT_SECONDS = 10.0


@dataclass(frozen=True)
class CheckOutcome:
    ok: bool
    message: str


def _request_for(provider: str, credentials: dict[str, str]):
    """The read-only endpoint, headers and basic-auth pair used to check one provider."""
    if provider == "twilio":
        sid = credentials["account_sid"]
        url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}.json"
        return url, {}, (sid, credentials["auth_token"])
    if provider == "openai":
        return "https://api.openai.com/v1/models", {"Authorization": f"Bearer {credentials['api_key']}"}, None
    if provider == "elevenlabs":
        return "https://api.elevenlabs.io/v1/user", {"xi-api-key": credentials["api_key"]}, None
    return "https://api.stripe.com/v1/balance", {"Authorization": f"Bearer {credentials['secret_key']}"}, None


async def check_provider(
    provider: str,
    credentials: dict[str, str],
    transport: httpx.AsyncBaseTransport | None = None,
) -> CheckOutcome:
    """Call the provider once and report whether the credentials were accepted."""
    label = PROVIDERS[provider].label
    url, headers, auth = _request_for(provider, credentials)
    try:
        async with httpx.AsyncClient(
            transport=transport, timeout=CHECK_TIMEOUT_SECONDS, follow_redirects=False
        ) as client:
            response = await client.get(url, headers=headers, auth=auth)
    except httpx.HTTPError:
        return CheckOutcome(False, f"Could not reach {label}. Check the network and try again.")

    if response.status_code == 200:
        mode = detect_mode(provider, credentials)
        suffix = f" in {mode} mode" if mode else ""
        return CheckOutcome(True, f"Connected to {label}{suffix}.")
    if response.status_code in (401, 403):
        return CheckOutcome(False, f"{label} rejected these credentials.")
    return CheckOutcome(False, f"{label} returned HTTP {response.status_code}.")
