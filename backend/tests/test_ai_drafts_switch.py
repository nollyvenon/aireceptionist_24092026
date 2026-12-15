"""The AI drafting switch: a platform administrator turns it on or off in the admin panel, and it fails closed."""

from fastapi.testclient import TestClient

from app.config import settings
from app.models.models import AuditLog, PlatformSetting
from app.security.secret_box import get_secret_box
from app.services import platform_flags
from tests.support import Seed, rows, update_row
from tests.test_campaign_tools import FakeAI, _draft, _use_ai

SWITCH = "/api/v1/admin/platform/ai-drafts"


def _admin(seed: Seed, slug: str) -> dict:
    owner = seed.owner(slug)
    email = seed.member(owner["tenant_id"], "super_admin", slug)
    return {"tenant_id": owner["tenant_id"], "headers": Seed.headers(seed.login(email))}


def test_switch_reports_the_environment_default_until_an_admin_saves(client: TestClient, seed: Seed, monkeypatch) -> None:
    admin = _admin(seed, "acme-switch-default")
    monkeypatch.setattr(settings, "AI_FEATURES_ENABLED", True)

    response = client.get(SWITCH, headers=admin["headers"])

    assert response.status_code == 200
    assert response.json() == {"enabled": True, "source": "environment_default"}


def test_admin_turns_drafting_off_and_on_and_the_choice_is_audited(client: TestClient, seed: Seed, monkeypatch) -> None:
    admin = _admin(seed, "acme-switch-toggle")
    monkeypatch.setattr(settings, "AI_FEATURES_ENABLED", True)

    off = client.put(SWITCH, json={"enabled": False}, headers=admin["headers"])
    assert off.status_code == 200
    assert off.json() == {"enabled": False, "source": "admin_panel"}
    assert client.get(SWITCH, headers=admin["headers"]).json() == {"enabled": False, "source": "admin_panel"}

    on = client.put(SWITCH, json={"enabled": True}, headers=admin["headers"])
    assert on.json() == {"enabled": True, "source": "admin_panel"}
    actions = [row for row in rows(AuditLog) if row.action == "platform.ai_drafts.update"]
    assert len(actions) == 2


def test_stored_choice_is_encrypted_at_rest(client: TestClient, seed: Seed) -> None:
    admin = _admin(seed, "acme-switch-encrypted")

    client.put(SWITCH, json={"enabled": True}, headers=admin["headers"])

    stored = rows(PlatformSetting, PlatformSetting.key == platform_flags.AI_DRAFTS_KEY)
    assert len(stored) == 1
    assert "true" not in stored[0].value_encrypted
    assert get_secret_box().open(stored[0].value_encrypted) == {"enabled": "true"}


def test_switch_rejects_non_admins_and_unknown_fields(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-switch-denied")
    headers = Seed.headers(owner["access_token"])
    assert client.get(SWITCH, headers=headers).status_code == 403  # only super_admin reads the switch
    response = client.put(SWITCH, json={"enabled": True}, headers=headers)
    assert response.status_code == 403

    admin = _admin(seed, "acme-switch-extra")
    extra = client.put(SWITCH, json={"enabled": True, "other": 1}, headers=admin["headers"])
    assert extra.status_code == 422


def test_admin_switch_overrides_environment_for_drafting(client: TestClient, seed: Seed, monkeypatch) -> None:
    admin = _admin(seed, "acme-switch-drafts")
    owner = seed.owner("acme-switch-drafts-owner")
    fake = FakeAI(reply='{"subject": "", "body": "Hi"}')
    _use_ai(monkeypatch, fake)
    monkeypatch.setattr(settings, "AI_FEATURES_ENABLED", True)

    client.put(SWITCH, json={"enabled": False}, headers=admin["headers"])
    blocked = _draft(client, Seed.headers(owner["access_token"]))
    assert blocked.status_code == 503
    assert fake.calls == []

    client.put(SWITCH, json={"enabled": True}, headers=admin["headers"])
    allowed = _draft(client, Seed.headers(owner["access_token"]))
    assert allowed.status_code == 200
    assert len(fake.calls) == 1


def test_unreadable_saved_switch_fails_closed(client: TestClient, seed: Seed, monkeypatch) -> None:
    admin = _admin(seed, "acme-switch-corrupt")
    owner = seed.owner("acme-switch-corrupt-owner")
    fake = FakeAI(reply='{"subject": "", "body": "Hi"}')
    _use_ai(monkeypatch, fake)
    monkeypatch.setattr(settings, "AI_FEATURES_ENABLED", True)
    client.put(SWITCH, json={"enabled": True}, headers=admin["headers"])

    # Simulate a stored value that the current key cannot open.
    stored = rows(PlatformSetting, PlatformSetting.key == platform_flags.AI_DRAFTS_KEY)[0]
    update_row(PlatformSetting, stored.key, value_encrypted="not-a-valid-token")

    read = client.get(SWITCH, headers=admin["headers"])
    assert read.status_code == 503
    blocked = _draft(client, Seed.headers(owner["access_token"]))
    assert blocked.status_code == 503
    assert fake.calls == []
