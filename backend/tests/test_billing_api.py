from datetime import timedelta

from fastapi.testclient import TestClient

from tests.support import Seed, utc_now_naive


def test_subscription_falls_back_to_the_tenant_plan_when_none_exists(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-bill-none")

    body = client.get("/api/v1/billing/subscription", headers=Seed.headers(owner["access_token"])).json()

    assert body == {
        "plan": "starter",
        "status": "active",
        "billing_cycle_start": None,
        "billing_cycle_end": None,
    }


def test_subscription_returns_the_recorded_plan(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-bill-active")
    seed.subscription(owner["tenant_id"], plan="professional", status="active")

    body = client.get("/api/v1/billing/subscription", headers=Seed.headers(owner["access_token"])).json()

    assert body["plan"] == "professional"
    assert body["status"] == "active"
    assert body["stripe_subscription_id"] is None


def test_manager_can_read_the_subscription(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-bill-manager-read")
    manager = seed.login(seed.member(owner["tenant_id"], "manager", "acme-bill-manager-read"))

    response = client.get("/api/v1/billing/subscription", headers=Seed.headers(manager))

    assert response.status_code == 200


def test_upgrade_rejects_plans_outside_the_catalogue(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-bill-invalid")

    response = client.post(
        "/api/v1/billing/upgrade",
        params={"new_plan": "platinum"},
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid plan"}


def test_upgrade_without_a_subscription_points_to_checkout(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-bill-upgrade")
    headers = Seed.headers(owner["access_token"])

    response = client.post("/api/v1/billing/upgrade", params={"new_plan": "business"}, headers=headers)
    plan = client.get("/api/v1/billing/subscription", headers=headers).json()["plan"]

    # A paid plan is only reached through Stripe Checkout; changing the stored plan alone would skip payment.
    assert response.status_code == 409
    assert response.json() == {"detail": "No active subscription. Start checkout to choose a paid plan."}
    assert plan == "starter"


def test_usage_counts_only_calls_started_this_month(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-bill-usage")
    seed.call(owner["tenant_id"])
    seed.call(owner["tenant_id"])
    seed.call(owner["tenant_id"], started_at=utc_now_naive() - timedelta(days=60))

    body = client.get("/api/v1/billing/usage", headers=Seed.headers(owner["access_token"])).json()

    assert body["calls_this_month"] == 2
    assert body["calls_limit"] == 500  # the starter plan's monthly allowance
    assert body["storage_limit"] == 1.0


def test_cancel_without_a_subscription_returns_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-bill-cancel-404")

    response = client.post("/api/v1/billing/cancel", headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 404
    assert response.json() == {"detail": "Subscription not found"}


def test_owner_cancels_an_existing_subscription(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-bill-cancel")
    seed.subscription(owner["tenant_id"])
    headers = Seed.headers(owner["access_token"])

    response = client.post("/api/v1/billing/cancel", headers=headers)
    status = client.get("/api/v1/billing/subscription", headers=headers).json()["status"]

    assert response.json() == {"status": "cancelled"}
    assert status == "cancelled"
