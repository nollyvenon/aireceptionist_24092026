"""Live connectivity checks for marketplace integrations."""

from typing import Callable, Dict, Tuple

import httpx

STRIPE_BALANCE_URL = "https://api.stripe.com/v1/balance"
CHECK_TIMEOUT_SECONDS = 10.0


class ConnectionCheckError(RuntimeError):
    """The provider could not be reached to run the connection check."""


def check_stripe(api_key: str) -> Tuple[bool, str]:
    """Verify a Stripe secret key by reading the account balance.

    Returns (connected, detail). A 401 means the key was rejected; any other
    unexpected status or a network failure raises ConnectionCheckError.
    """
    try:
        response = httpx.get(
            STRIPE_BALANCE_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=CHECK_TIMEOUT_SECONDS,
        )
    except httpx.HTTPError as exc:
        raise ConnectionCheckError(f"Could not reach Stripe: {exc}") from exc
    if response.status_code == 200:
        return True, "Stripe accepted the API key"
    if response.status_code == 401:
        return False, "Stripe rejected the API key"
    raise ConnectionCheckError(f"Stripe returned HTTP {response.status_code} during the connection test")


CONNECTION_TESTS: Dict[str, Callable[[str], Tuple[bool, str]]] = {
    "stripe": check_stripe,
}
