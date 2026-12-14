"""Sign in with Google: platform-administrator setup, the consent redirect, and the callback's account rules."""

from datetime import timedelta
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.models.models import AuditLog, PlatformSetting, Tenant, User
from app.services import google_oauth
from app.services.clock import utc_now
from tests.support import Seed, rows, update_row

CLIENT_ID = "123456789-abcdef.apps.googleusercontent.com"
CLIENT_SECRET = "GOCSPX-test-secret-value"
SETUP = "/api/v1/admin/platform/google-oauth"
START = "/api/v1/auth/google/start"
CALLBACK = "/api/v1/auth/google/callback"
PUBLIC = "https://voice.voicedesk.test"


def _admin(seed: Seed, slug: str) -> dict:
    owner = seed.owner(slug)
    email = seed.member(owner["tenant_id"], "super_admin", slug)
    return {"tenant_id": owner["tenant_id"], "headers": Seed.headers(seed.login(email)), "email": email}


def _configure(client: TestClient, admin: dict) -> None:
    response = client.put(
        SETUP, json={"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET}, headers=admin["headers"]
    )
    assert response.status_code == 200, response.text


def _google(monkeypatch, *, profile: dict | None = None, token_status: int = 200, network_error: bool = False):
    """Route Google's token and userinfo endpoints to a fake, through httpx's own transport layer."""
    info = profile if profile is not None else {
        "sub": "google-subject-1",
        "email": "ada@example.com",
        "email_verified": True,
        "given_name": "Ada",
        "family_name": "Lovelace",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if network_error:
            raise httpx.ConnectError("unreachable", request=request)
        if str(request.url) == google_oauth.TOKEN_URL:
            if token_status != 200:
                return httpx.Response(token_status, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": "ya29.fake"})
        if str(request.url) == google_oauth.USERINFO_URL:
            assert request.headers["Authorization"] == "Bearer ya29.fake"
            return httpx.Response(200, json=info)
        raise AssertionError(f"unexpected request to {request.url}")

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        google_oauth.httpx,
        "AsyncClient",
        lambda *args, **kwargs: real_client(*args, transport=httpx.MockTransport(handler), **kwargs),
    )


def _callback(client: TestClient, code: str = "auth-code", state: str | None = None):
    return client.get(
        CALLBACK,
        params={"code": code, "state": state or google_oauth.create_state()},
        follow_redirects=False,
    )


def _error_of(response) -> str:
    assert response.status_code == 302
    location = response.headers["location"]
    assert "/auth/login?" in location
    return parse_qs(urlparse(location).query)["google_error"][0]


# --- platform administrator setup -------------------------------------------------


def test_google_sign_in_starts_unconfigured(client: TestClient, seed: Seed) -> None:
    admin = _admin(seed, "acme-goog-status")

    response = client.get(SETUP, headers=admin["headers"])

    assert response.status_code == 200
    assert response.json() == {"configured": False, "client_id": None, "client_secret_set": False}


def test_an_administrator_saves_the_client_and_the_secret_is_never_returned(
    client: TestClient, seed: Seed
) -> None:
    admin = _admin(seed, "acme-goog-save")

    saved = client.put(
        SETUP, json={"client_id": f"  {CLIENT_ID}  ", "client_secret": CLIENT_SECRET}, headers=admin["headers"]
    )
    read = client.get(SETUP, headers=admin["headers"])

    assert saved.status_code == 200
    assert saved.json() == {"configured": True, "client_id": CLIENT_ID, "client_secret_set": True}
    assert read.json() == {"configured": True, "client_id": CLIENT_ID, "client_secret_set": True}
    assert CLIENT_SECRET not in saved.text and CLIENT_SECRET not in read.text
    (stored,) = rows(PlatformSetting, PlatformSetting.key == google_oauth.SETTING_KEY)
    assert CLIENT_SECRET not in stored.value_encrypted
    (entry,) = rows(AuditLog, AuditLog.action == "platform.google_oauth.update")
    assert CLIENT_SECRET not in str(entry.changes)


def test_a_saved_secret_is_replaced_by_a_newer_one(client: TestClient, seed: Seed) -> None:
    admin = _admin(seed, "acme-goog-replace")
    _configure(client, admin)

    client.put(
        SETUP, json={"client_id": CLIENT_ID, "client_secret": "GOCSPX-second-secret"}, headers=admin["headers"]
    )

    assert len(rows(PlatformSetting, PlatformSetting.key == google_oauth.SETTING_KEY)) == 1
    config = google_oauth.get_secret_box().open(
        rows(PlatformSetting, PlatformSetting.key == google_oauth.SETTING_KEY)[0].value_encrypted
    )
    assert config["client_secret"] == "GOCSPX-second-secret"


@pytest.mark.parametrize(
    ("client_id", "client_secret", "detail"),
    [
        ("not-a-google-id", CLIENT_SECRET, "must end with .apps.googleusercontent.com"),
        (CLIENT_ID, "has a space in it", "must not contain spaces"),
    ],
)
def test_malformed_credentials_are_refused(
    client: TestClient, seed: Seed, client_id: str, client_secret: str, detail: str
) -> None:
    admin = _admin(seed, f"acme-goog-bad-{len(client_id)}")

    response = client.put(
        SETUP, json={"client_id": client_id, "client_secret": client_secret}, headers=admin["headers"]
    )

    assert response.status_code == 422
    assert detail in response.json()["detail"]
    assert rows(PlatformSetting, PlatformSetting.key == google_oauth.SETTING_KEY) == []


def test_extra_fields_and_missing_fields_are_refused(client: TestClient, seed: Seed) -> None:
    admin = _admin(seed, "acme-goog-shape")

    extra = client.put(
        SETUP, json={"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET, "redirect": "x"}, headers=admin["headers"]
    )
    missing = client.put(SETUP, json={"client_id": CLIENT_ID}, headers=admin["headers"])

    assert extra.status_code == 422
    assert missing.status_code == 422


def test_only_a_platform_administrator_can_configure_google(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-goog-owner")
    manager = seed.login(seed.member(owner["tenant_id"], "manager", "acme-goog-owner"))

    read = client.get(SETUP, headers=Seed.headers(manager))
    write = client.put(
        SETUP, json={"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET}, headers=Seed.headers(manager)
    )

    assert read.status_code == 403
    assert write.status_code == 403
    assert rows(PlatformSetting) == []


# --- the consent redirect -------------------------------------------------------------


def test_sign_in_is_unavailable_until_google_is_configured(client: TestClient) -> None:
    response = client.get(START, follow_redirects=False)

    assert response.status_code == 503
    assert "not set up" in response.json()["detail"]


def test_sign_in_redirects_to_google_with_a_signed_state(client: TestClient, seed: Seed, monkeypatch) -> None:
    _configure(client, _admin(seed, "acme-goog-start"))

    response = client.get(START, follow_redirects=False)

    assert response.status_code == 302
    location = urlparse(response.headers["location"])
    query = parse_qs(location.query)
    assert location.netloc == "accounts.google.com"
    assert query["client_id"] == [CLIENT_ID]
    assert query["redirect_uri"] == [f"{PUBLIC}{google_oauth.CALLBACK_PATH}"]
    assert query["scope"] == [google_oauth.SCOPES]
    assert query["response_type"] == ["code"]
    state_claims = jwt.decode(query["state"][0], settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    assert state_claims["type"] == google_oauth.STATE_TYPE


def test_sign_in_needs_a_public_address_for_the_callback(client: TestClient, seed: Seed, monkeypatch) -> None:
    _configure(client, _admin(seed, "acme-goog-nourl"))
    monkeypatch.setattr(settings, "PUBLIC_BASE_URL", None)

    response = client.get(START, follow_redirects=False)

    assert response.status_code == 503
    assert "PUBLIC_BASE_URL" in response.json()["detail"]


# --- the callback ------------------------------------------------------------------------


def test_a_cancelled_sign_in_returns_to_the_login_page(client: TestClient) -> None:
    response = client.get(CALLBACK, params={"error": "access_denied"}, follow_redirects=False)

    assert _error_of(response) == "Google sign-in was cancelled."


def test_a_callback_without_a_code_is_refused(client: TestClient) -> None:
    response = client.get(CALLBACK, params={"state": google_oauth.create_state()}, follow_redirects=False)

    assert _error_of(response) == "Google sign-in was cancelled."


def test_a_callback_before_google_is_configured_is_refused(client: TestClient) -> None:
    response = _callback(client)

    assert "not set up" in _error_of(response)


def test_a_forged_or_expired_state_is_refused(client: TestClient, seed: Seed, monkeypatch) -> None:
    admin = _admin(seed, "acme-goog-forged")
    _configure(client, admin)
    _google(monkeypatch)
    expired = jwt.encode(
        {"type": google_oauth.STATE_TYPE, "exp": utc_now() - timedelta(minutes=1)},
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    wrong_type = jwt.encode(
        {"type": "access", "exp": utc_now() + timedelta(minutes=5)},
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )

    for state in ("not-a-token", expired, wrong_type):
        response = _callback(client, state=state)
        assert _error_of(response).startswith("The Google sign-in")
    assert rows(User, User.email == "ada@example.com") == []


def test_a_first_time_google_user_gets_a_new_verified_workspace(client: TestClient, seed: Seed, monkeypatch) -> None:
    _configure(client, _admin(seed, "acme-goog-new"))
    _google(monkeypatch, profile={
        "sub": "google-new-1", "email": "new.person@example.com", "email_verified": True,
        "given_name": "New", "family_name": "Person",
    })

    response = _callback(client)

    assert response.status_code == 302
    location = response.headers["location"]
    assert location.startswith(f"{settings.FRONTEND_URL}/auth/google/complete#")
    fragment = parse_qs(urlparse(location).fragment)
    assert fragment["access_token"][0] and fragment["refresh_token"][0]
    assert int(fragment["expires_in"][0]) == settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    (user,) = rows(User, User.email == "new.person@example.com")
    assert user.email_verified is True
    assert user.role == "tenant_owner"
    assert user.first_name == "New" and user.last_name == "Person"
    (tenant,) = rows(Tenant, Tenant.id == user.tenant_id)
    assert tenant.slug.startswith("new-person-")
    assert tenant.plan == "starter"
    assert rows(AuditLog, AuditLog.action == "auth.google.signup", AuditLog.user_id == user.id)


def test_the_issued_token_works_for_the_api(client: TestClient, seed: Seed, monkeypatch) -> None:
    _configure(client, _admin(seed, "acme-goog-token"))
    _google(monkeypatch, profile={
        "sub": "google-token-1", "email": "token.person@example.com", "email_verified": True,
    })
    fragment = parse_qs(urlparse(_callback(client).headers["location"]).fragment)

    me = client.get("/api/v1/auth/me", headers=Seed.headers(fragment["access_token"][0]))

    assert me.status_code == 200
    assert me.json()["email"] == "token.person@example.com"


def test_a_returning_google_user_signs_in_to_their_existing_workspace(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    admin = _admin(seed, "acme-goog-return")
    _configure(client, admin)
    owner = seed.owner("acme-goog-returning")
    email = seed.member(owner["tenant_id"], "manager", "acme-goog-returning")
    _google(monkeypatch, profile={"sub": "google-return-1", "email": email, "email_verified": True})

    response = _callback(client)

    assert response.status_code == 302
    assert "/auth/google/complete#" in response.headers["location"]
    (user,) = rows(User, User.email == email)
    assert user.tenant_id == owner["tenant_id"]
    assert user.last_login is not None
    assert rows(AuditLog, AuditLog.action == "auth.google.login", AuditLog.user_id == user.id)


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda rows_user: update_row(User, rows_user.id, email_verified=False), "Verify this email address"),
        (lambda rows_user: update_row(User, rows_user.id, two_factor_enabled=True), "two-factor sign-in"),
        (lambda rows_user: update_row(User, rows_user.id, is_active=False), "This account is inactive"),
    ],
)
def test_an_existing_account_that_cannot_use_google_is_refused(
    client: TestClient, seed: Seed, monkeypatch, mutate, expected: str
) -> None:
    admin = _admin(seed, f"acme-goog-refuse-{len(expected)}")
    _configure(client, admin)
    email = seed.member(admin["tenant_id"], "manager", f"acme-goog-refuse-{len(expected)}")
    (user,) = rows(User, User.email == email)
    mutate(user)
    _google(monkeypatch, profile={"sub": f"sub-{uuid4().hex}", "email": email, "email_verified": True})

    response = _callback(client)

    assert expected in _error_of(response)
    assert "/auth/google/complete" not in response.headers["location"]


def test_an_existing_account_in_an_inactive_workspace_is_refused(client: TestClient, seed: Seed, monkeypatch) -> None:
    _configure(client, _admin(seed, "acme-goog-tenant"))
    owner = seed.owner("acme-goog-inactive-tenant")
    email = seed.member(owner["tenant_id"], "manager", "acme-goog-inactive-tenant")
    update_row(Tenant, owner["tenant_id"], is_active=False)
    _google(monkeypatch, profile={"sub": "sub-inactive", "email": email, "email_verified": True})

    response = _callback(client)

    assert "This workspace is inactive" in _error_of(response)


def test_an_unverified_google_email_is_refused(client: TestClient, seed: Seed, monkeypatch) -> None:
    _configure(client, _admin(seed, "acme-goog-unverified"))
    _google(monkeypatch, profile={"sub": "sub-x", "email": "maybe@example.com", "email_verified": False})

    response = _callback(client)

    assert "Verify your email address with Google" in _error_of(response)
    assert rows(User, User.email == "maybe@example.com") == []


@pytest.mark.parametrize("profile", [{"sub": "", "email": "a@example.com", "email_verified": True},
                                     {"sub": "s1", "email": "", "email_verified": True}])
def test_a_profile_without_identity_is_refused(client: TestClient, seed: Seed, monkeypatch, profile: dict) -> None:
    _configure(client, _admin(seed, f"acme-goog-noid-{len(profile['sub'])}{len(profile['email'])}"))
    _google(monkeypatch, profile=profile)

    response = _callback(client)

    assert "did not return an email address" in _error_of(response)


def test_google_refusing_the_code_is_reported_without_detail(client: TestClient, seed: Seed, monkeypatch) -> None:
    _configure(client, _admin(seed, "acme-goog-badcode"))
    _google(monkeypatch, token_status=400)

    response = _callback(client)

    assert _error_of(response) == "Google did not accept the sign-in. Please try again."


def test_google_being_unreachable_is_reported(client: TestClient, seed: Seed, monkeypatch) -> None:
    _configure(client, _admin(seed, "acme-goog-down"))
    _google(monkeypatch, network_error=True)

    response = _callback(client)

    assert _error_of(response) == "Google could not be reached. Please try again."


def test_a_name_clash_gets_a_fresh_workspace_slug(client: TestClient, seed: Seed, monkeypatch) -> None:
    _configure(client, _admin(seed, "acme-goog-clash"))
    seed.owner("clash-person-aaaaaa")
    tokens = iter(["aaaaaa", "bbbbbb"])
    monkeypatch.setattr(google_oauth.secrets, "token_hex", lambda _n: next(tokens))
    _google(monkeypatch, profile={"sub": "sub-clash", "email": "clash.person@example.com", "email_verified": True})

    response = _callback(client)

    assert "/auth/google/complete#" in response.headers["location"]
    (user,) = rows(User, User.email == "clash.person@example.com")
    (tenant,) = rows(Tenant, Tenant.id == user.tenant_id)
    assert tenant.slug == "clash-person-bbbbbb"


def test_sign_in_says_so_when_the_stored_secret_cannot_be_opened(client: TestClient, seed: Seed, monkeypatch) -> None:
    _configure(client, _admin(seed, "acme-goog-keychange"))
    update_row(PlatformSetting, google_oauth.SETTING_KEY, value_encrypted="not-a-valid-token")
    _google(monkeypatch)

    response = _callback(client)

    assert "must enter them again" in _error_of(response)
    assert rows(User, User.email == "ada@example.com") == []


def test_the_admin_read_reports_an_unreadable_secret_as_unavailable(client: TestClient, seed: Seed) -> None:
    admin = _admin(seed, "acme-goog-readbad")
    _configure(client, admin)
    update_row(PlatformSetting, google_oauth.SETTING_KEY, value_encrypted="not-a-valid-token")

    response = client.get(SETUP, headers=admin["headers"])

    assert response.status_code == 503
    assert "must enter them again" in response.json()["detail"]


def test_a_public_address_is_required_for_the_callback_exchange(client: TestClient, seed: Seed, monkeypatch) -> None:
    _configure(client, _admin(seed, "acme-goog-cbnourl"))
    _google(monkeypatch)
    monkeypatch.setattr(settings, "PUBLIC_BASE_URL", None)

    response = _callback(client)

    assert "PUBLIC_BASE_URL" in _error_of(response)


# --- mobile sign-in -----------------------------------------------------------------


def _location(response) -> str:
    assert response.status_code == 302
    return response.headers["location"]


def test_mobile_sign_in_records_the_mobile_target_in_the_state(client: TestClient, seed: Seed) -> None:
    _configure(client, _admin(seed, "acme-goog-mobile-start"))

    response = client.get(START, params={"target": "mobile"}, follow_redirects=False)

    state = parse_qs(urlparse(_location(response)).query)["state"][0]
    assert google_oauth.verify_state(state) == google_oauth.TARGET_MOBILE


def test_an_unknown_sign_in_target_is_refused(client: TestClient, seed: Seed) -> None:
    _configure(client, _admin(seed, "acme-goog-bad-target"))

    response = client.get(START, params={"target": "desktop"}, follow_redirects=False)

    assert response.status_code == 422


def test_a_mobile_sign_in_returns_to_the_app_with_its_tokens(client: TestClient, seed: Seed, monkeypatch) -> None:
    _configure(client, _admin(seed, "acme-goog-mobile-ok"))
    _google(monkeypatch, profile={
        "sub": "google-mobile-1", "email": "mobile.person@example.com", "email_verified": True,
        "given_name": "Mobile", "family_name": "Person",
    })

    response = _callback(client, state=google_oauth.create_state(google_oauth.TARGET_MOBILE))

    location = _location(response)
    assert location.startswith(f"{google_oauth.MOBILE_RETURN_URL}#")
    fragment = parse_qs(urlparse(location).fragment)
    assert fragment["access_token"][0] and fragment["refresh_token"][0]
    assert rows(User, User.email == "mobile.person@example.com")


def test_a_mobile_sign_in_that_is_cancelled_returns_to_the_app_with_a_message(client: TestClient) -> None:
    state = google_oauth.create_state(google_oauth.TARGET_MOBILE)

    response = client.get(CALLBACK, params={"error": "access_denied", "state": state}, follow_redirects=False)

    location = _location(response)
    assert location.startswith(f"{google_oauth.MOBILE_RETURN_URL}?")
    assert parse_qs(urlparse(location).query)["google_error"] == ["Google sign-in was cancelled."]


def test_a_mobile_sign_in_that_fails_after_the_state_check_returns_to_the_app(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    _configure(client, _admin(seed, "acme-goog-mobile-fail"))
    _google(monkeypatch, profile={"sub": "g-unverified", "email": "nope@example.com", "email_verified": False})

    response = _callback(client, state=google_oauth.create_state(google_oauth.TARGET_MOBILE))

    location = _location(response)
    assert location.startswith(f"{google_oauth.MOBILE_RETURN_URL}?google_error=")
    assert "verify" in parse_qs(urlparse(location).query)["google_error"][0].lower()


def test_a_forged_state_never_returns_to_the_app(client: TestClient) -> None:
    response = client.get(CALLBACK, params={"code": "x", "state": "not-a-real-state"}, follow_redirects=False)

    location = _location(response)
    assert location.startswith(f"{settings.FRONTEND_URL}/auth/login?")
    assert not location.startswith(google_oauth.MOBILE_RETURN_URL)


def test_a_state_without_a_target_returns_to_the_web_app() -> None:
    now = utc_now()
    legacy = jwt.encode(
        {"type": google_oauth.STATE_TYPE, "nonce": "old", "iat": now, "exp": now + timedelta(minutes=5)},
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    unknown = jwt.encode(
        {"type": google_oauth.STATE_TYPE, "target": "desktop", "nonce": "x", "iat": now,
         "exp": now + timedelta(minutes=5)},
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )

    assert google_oauth.verify_state(legacy) == google_oauth.TARGET_WEB
    assert google_oauth.verify_state(unknown) == google_oauth.TARGET_WEB


def test_creating_a_state_for_an_unknown_target_is_refused() -> None:
    with pytest.raises(ValueError):
        google_oauth.create_state("desktop")


def test_the_return_address_depends_only_on_the_fixed_targets() -> None:
    assert google_oauth.return_base(google_oauth.TARGET_MOBILE, PUBLIC) == google_oauth.MOBILE_RETURN_URL
    assert google_oauth.return_base(google_oauth.TARGET_WEB, PUBLIC) == f"{PUBLIC}/auth/google/complete"
