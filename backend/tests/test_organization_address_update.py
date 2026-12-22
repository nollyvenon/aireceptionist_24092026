"""Organization address: saved through the organization update endpoint and returned with the organization."""

from uuid import UUID

from fastapi.testclient import TestClient

from app.models.organization import Organization

ADDRESS = {
    "address_1": "20 Wenlock Road",
    "address_2": None,
    "city": "London",
    "state": None,
    "postal_code": "N1 7GU",
    "country": "GB",
}


def test_the_address_is_saved_and_returned(client: TestClient, test_token: str, test_organization: Organization):
    response = client.put(
        f"/api/v1/organizations/{test_organization.id}",
        params={"token": test_token},
        json=ADDRESS,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    for key, value in ADDRESS.items():
        assert body[key] == value

    fetched = client.get(
        f"/api/v1/organizations/{test_organization.id}", params={"token": test_token}
    ).json()
    assert fetched["address_1"] == "20 Wenlock Road"
    assert fetched["country"] == "GB"


def test_a_country_must_be_a_two_letter_code(client: TestClient, test_token: str, test_organization: Organization):
    response = client.put(
        f"/api/v1/organizations/{test_organization.id}",
        params={"token": test_token},
        json={"country": "United Kingdom"},
    )

    assert response.status_code == 422


def test_an_address_line_over_its_limit_is_rejected(client: TestClient, test_token: str, test_organization: Organization):
    response = client.put(
        f"/api/v1/organizations/{test_organization.id}",
        params={"token": test_token},
        json={"address_1": "x" * 256},
    )

    assert response.status_code == 422


def test_an_organization_can_only_be_changed_by_its_own_members(
    client: TestClient, test_token: str, test_organization: Organization
):
    other = UUID("00000000-0000-0000-0000-000000000001")
    response = client.put(
        f"/api/v1/organizations/{other}",
        params={"token": test_token},
        json=ADDRESS,
    )

    assert response.status_code in (403, 404)
