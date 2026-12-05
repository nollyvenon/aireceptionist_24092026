"""OAuth 2.0 authorization-code flows for Google Calendar, Outlook Calendar, Salesforce and HubSpot.

Each function encodes one provider's documented endpoints and parameters. The platform operator
registers one OAuth app per provider (client ID and secret in settings). Each workspace then
authorizes its own account against that app. Client secrets are sent only to the provider's own
token endpoint and are never logged.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import quote, urlencode

from app.config import settings
from app.services.call_lifecycle import public_url
from app.services.clock import utc_now
from app.services.integrations.catalog import get_integration
from app.services.integrations.transport import (
    AccessExpiredError,
    AuthorizationRevokedError,
    IntegrationError,
    RemoteNotFoundError,
    send,
)

CALLBACK_PATH = "/api/v1/integrations/oauth/callback"
GOOGLE_SCOPES = "https://www.googleapis.com/auth/calendar.events https://www.googleapis.com/auth/userinfo.email"
MICROSOFT_SCOPES = "offline_access Calendars.ReadWrite User.Read"
HUBSPOT_SCOPES = "crm.objects.contacts.read crm.objects.contacts.write"
SALESFORCE_SCOPES = "api refresh_token"
# Salesforce does not report an access token lifetime. One hour is the shortest default session
# length, so refreshing at that age keeps the token valid. A 401 still triggers a refresh.
SALESFORCE_ASSUMED_TOKEN_SECONDS = 3600
OAUTH_PROVIDERS = ("google_calendar", "outlook_calendar", "salesforce", "hubspot")
JSON_HEADERS = {"Accept": "application/json"}


class OAuthNotConfiguredError(RuntimeError):
    """The platform operator has not registered an OAuth app for this provider."""


class UnsupportedOAuthProviderError(ValueError):
    """The provider does not connect by OAuth."""


@dataclass(frozen=True)
class OAuthApp:
    client_id: str
    client_secret: str


@dataclass(frozen=True)
class TokenSet:
    access_token: str
    refresh_token: str | None
    expires_at: datetime
    instance_url: str | None = None


def _check_provider(provider: str) -> None:
    if provider not in OAUTH_PROVIDERS:
        raise UnsupportedOAuthProviderError(provider)


def oauth_app(provider: str) -> OAuthApp:
    _check_provider(provider)
    credentials = {
        "google_calendar": (
            settings.GOOGLE_OAUTH_CLIENT_ID,
            settings.GOOGLE_OAUTH_CLIENT_SECRET,
        ),
        "outlook_calendar": (
            settings.MICROSOFT_OAUTH_CLIENT_ID,
            settings.MICROSOFT_OAUTH_CLIENT_SECRET,
        ),
        "salesforce": (
            settings.SALESFORCE_OAUTH_CLIENT_ID,
            settings.SALESFORCE_OAUTH_CLIENT_SECRET,
        ),
        "hubspot": (
            settings.HUBSPOT_OAUTH_CLIENT_ID,
            settings.HUBSPOT_OAUTH_CLIENT_SECRET,
        ),
    }[provider]
    client_id, client_secret = credentials
    if not client_id or not client_secret:
        raise OAuthNotConfiguredError(
            f"{get_integration(provider).label} is not configured on this server. "
            "Ask the platform operator to register its OAuth app."
        )
    return OAuthApp(client_id=client_id, client_secret=client_secret)


def callback_url() -> str:
    """The redirect URI registered with every provider. It is PUBLIC_BASE_URL plus the callback path."""
    return public_url(CALLBACK_PATH)


def _salesforce_login() -> str:
    return settings.SALESFORCE_LOGIN_URL.rstrip("/")


def authorization_url(provider: str, state: str) -> str:
    """The provider consent page. The state is returned to the callback unchanged."""
    app = oauth_app(provider)
    params = {
        "client_id": app.client_id,
        "redirect_uri": callback_url(),
        "response_type": "code",
        "state": state,
    }
    if provider == "google_calendar":
        base = "https://accounts.google.com/o/oauth2/v2/auth"
        # offline access and a forced consent prompt make Google issue a refresh token every time.
        params.update(
            scope=GOOGLE_SCOPES,
            access_type="offline",
            prompt="consent",
            include_granted_scopes="true",
        )
    elif provider == "outlook_calendar":
        base = f"https://login.microsoftonline.com/{quote(settings.MICROSOFT_OAUTH_TENANT, safe='')}/oauth2/v2.0/authorize"
        params.update(scope=MICROSOFT_SCOPES, response_mode="query")
    elif provider == "salesforce":
        base = f"{_salesforce_login()}/services/oauth2/authorize"
        params.update(scope=SALESFORCE_SCOPES)
    else:
        base = "https://app.hubspot.com/oauth/authorize"
        params.update(scope=HUBSPOT_SCOPES)
    return f"{base}?{urlencode(params)}"


def _token_url(provider: str) -> str:
    if provider == "google_calendar":
        return "https://oauth2.googleapis.com/token"
    if provider == "outlook_calendar":
        return f"https://login.microsoftonline.com/{quote(settings.MICROSOFT_OAUTH_TENANT, safe='')}/oauth2/v2.0/token"
    if provider == "salesforce":
        return f"{_salesforce_login()}/services/oauth2/token"
    return "https://api.hubapi.com/oauth/v1/token"


def _token_set(provider: str, payload: dict, previous_refresh: str | None) -> TokenSet:
    access_token = payload.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise IntegrationError(
            "The provider did not return an access token.", retryable=False
        )
    # A refresh response may omit the refresh token. Keep the one we already hold in that case.
    refresh_token = payload.get("refresh_token") or previous_refresh
    lifetime = payload.get("expires_in")
    if lifetime is None and provider == "salesforce":
        lifetime = SALESFORCE_ASSUMED_TOKEN_SECONDS
    try:
        seconds = int(lifetime)
    except (TypeError, ValueError) as exc:
        raise IntegrationError(
            "The provider returned an unreadable token lifetime.", retryable=False
        ) from exc
    instance_url = payload.get("instance_url") if provider == "salesforce" else None
    return TokenSet(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_at=utc_now() + timedelta(seconds=seconds),
        instance_url=instance_url,
    )


async def _post_token(provider: str, form: dict[str, str]) -> dict:
    response = await send(
        "POST", _token_url(provider), expected=(200,), form=form, headers=JSON_HEADERS
    )
    return response.json()


async def exchange_code(provider: str, code: str) -> TokenSet:
    """Trade the one-time authorization code for tokens."""
    app = oauth_app(provider)
    form = {
        "client_id": app.client_id,
        "client_secret": app.client_secret,
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": callback_url(),
    }
    try:
        payload = await _post_token(provider, form)
    except AccessExpiredError as exc:
        raise IntegrationError(
            "The provider rejected the authorization code.",
            retryable=False,
            status_code=401,
        ) from exc
    tokens = _token_set(provider, payload, previous_refresh=None)
    if not tokens.refresh_token:
        raise IntegrationError(
            "The provider did not issue a refresh token. Connect again and approve offline access.",
            retryable=False,
        )
    return tokens


async def refresh(provider: str, refresh_token: str) -> TokenSet:
    """Exchange a refresh token for a new access token. A refusal means the authorization is gone."""
    app = oauth_app(provider)
    form = {
        "client_id": app.client_id,
        "client_secret": app.client_secret,
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
    }
    try:
        payload = await _post_token(provider, form)
    except IntegrationError as exc:
        if exc.status_code in (400, 401):
            raise AuthorizationRevokedError() from exc
        raise
    return _token_set(provider, payload, previous_refresh=refresh_token)


async def revoke(provider: str, refresh_token: str | None, access_token: str) -> bool:
    """Revoke the authorization at the provider. Returns False when the provider has no revocation endpoint.

    Microsoft identity has no token revocation endpoint. For Microsoft the local tokens are the only
    thing this service can remove, so the caller reports that the grant was not revoked remotely.
    """
    if provider == "google_calendar":
        token = refresh_token or access_token
        try:
            await send(
                "POST",
                "https://oauth2.googleapis.com/revoke",
                expected=(200,),
                form={"token": token},
                headers=JSON_HEADERS,
            )
        except IntegrationError as exc:
            # Google answers 400 for a token it already considers invalid; that is a revoked state too.
            if exc.status_code == 400:
                return True
            raise
        return True
    if provider == "outlook_calendar":
        return False
    if provider == "salesforce":
        await send(
            "POST",
            f"{_salesforce_login()}/services/oauth2/revoke",
            expected=(200,),
            form={"token": refresh_token or access_token},
            headers=JSON_HEADERS,
        )
        return True
    if not refresh_token:
        return False
    try:
        await send(
            "DELETE",
            f"https://api.hubapi.com/oauth/v1/refresh-tokens/{quote(refresh_token, safe='')}",
            expected=(204,),
        )
    except RemoteNotFoundError:
        return True
    return True


async def account_label(
    provider: str, access_token: str, instance_url: str | None
) -> str:
    """A readable name for the connected account, such as the mailbox address."""
    bearer = {"Authorization": f"Bearer {access_token}", "Accept": "application/json"}
    if provider == "google_calendar":
        response = await send(
            "GET",
            "https://openidconnect.googleapis.com/v1/userinfo",
            expected=(200,),
            headers=bearer,
        )
        return _text(response.json().get("email"), provider)
    if provider == "outlook_calendar":
        response = await send(
            "GET",
            "https://graph.microsoft.com/v1.0/me",
            expected=(200,),
            headers=bearer,
            params={"$select": "mail,userPrincipalName"},
        )
        body = response.json()
        return _text(body.get("mail") or body.get("userPrincipalName"), provider)
    if provider == "salesforce":
        if not instance_url:
            raise IntegrationError(
                "Salesforce did not return an instance URL.", retryable=False
            )
        response = await send(
            "GET",
            f"{instance_url}/services/oauth2/userinfo",
            expected=(200,),
            headers=bearer,
        )
        return _text(response.json().get("preferred_username"), provider)
    response = await send(
        "GET",
        "https://api.hubapi.com/account-info/v3/details",
        expected=(200,),
        headers=bearer,
    )
    return f"HubSpot portal {_text(str(response.json().get('portalId', '')), provider)}"


def _text(value: object, provider: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise IntegrationError(
            f"{get_integration(provider).label} did not return an account name.",
            retryable=False,
        )
    return value.strip()[:255]
