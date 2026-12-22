"""Organization settings: read and update through the settings routes, with business hours kept on the organization."""

from fastapi.testclient import TestClient

from app.models.organization import Organization

BUSINESS_HOURS = {"monday": {"open": "09:00", "close": "17:00"}}


def test_get_organization_settings(client: TestClient, test_token: str, test_user, test_organization: Organization):
    """The settings read returns the AI settings, the organization's timezone and business hours."""
    test_organization.business_hours = BUSINESS_HOURS
    response = client.get("/api/v1/settings", params={"token": test_token})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["timezone"] == test_organization.timezone
    assert body["business_hours"] == BUSINESS_HOURS
    assert "ai_model" in body


def test_update_organization_settings(client: TestClient, test_token: str, test_user, test_organization: Organization):
    """Business hours are saved on the organization and returned by the next read."""
    response = client.put(
        "/api/v1/settings",
        params={"token": test_token},
        json={"business_hours": BUSINESS_HOURS, "ai_temperature": 0.3},
    )

    assert response.status_code == 200, response.text
    # The column stores the temperature as text, so the value comes back as a string.
    assert float(response.json()["ai_temperature"]) == 0.3

    read_back = client.get("/api/v1/settings", params={"token": test_token}).json()
    assert read_back["business_hours"] == BUSINESS_HOURS
