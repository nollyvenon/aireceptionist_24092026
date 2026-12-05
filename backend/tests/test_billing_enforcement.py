"""Plan limits enforced on the API: outbound calls, inbound calls, team seats and plan features."""

import dataclasses
from uuid import uuid4

from fastapi.testclient import TestClient

from app.models.models import Call, Tenant
from app.services.billing import enforcement
from app.services.billing.enforcement import PlanLimitExceeded
from app.services.billing.plans import FEATURE_CRM, PLANS, STARTER
from app.services.clock import utc_now
from app.services.voice_receptionist import not_in_service
from tests.support import Seed, connect_twilio, rows, run_db, update_row
from tests.telephony_signing import CALL_SID, TOKEN, VOICE, post_signed


def _outbound(client: TestClient, owner: dict, *, contact_id, number_id):
    return client.post(
        "/api/v1/calls/outbound",
        json={
            "contact_id": str(contact_id),
            "phone_number_id": str(number_id),
            "purpose": "Confirm your visit",
        },
        headers=Seed.headers(owner["access_token"]),
    )


def _set_plan(owner: dict, plan: str) -> None:
    update_row(Tenant, owner["tenant_id"], plan=plan)


def test_outbound_calls_are_refused_on_the_starter_plan(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-outbound-starter")
    contact_id = seed.contact(owner["tenant_id"], phone="+15550199")
    number_id = seed.phone_number(owner["tenant_id"])

    response = _outbound(client, owner, contact_id=contact_id, number_id=number_id)

    assert response.status_code == 402
    assert response.json() == {
        "detail": "Outbound calling is not included in the Starter plan. Upgrade the plan to use it."
    }


def test_outbound_calls_stop_when_the_monthly_call_allowance_is_used(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner = seed.owner("acme-outbound-calls")
    _set_plan(owner, "professional")
    monkeypatch.setitem(
        PLANS, "professional", _with(PLANS["professional"], calls_per_month=2)
    )
    seed.call(owner["tenant_id"])
    seed.call(owner["tenant_id"])
    contact_id = seed.contact(owner["tenant_id"], phone="+15550199")
    number_id = seed.phone_number(owner["tenant_id"])

    response = _outbound(client, owner, contact_id=contact_id, number_id=number_id)

    assert response.status_code == 402
    assert "2 calls per month" in response.json()["detail"]


def test_outbound_calls_stop_when_the_monthly_minutes_are_used(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner = seed.owner("acme-outbound-minutes")
    _set_plan(owner, "professional")
    monkeypatch.setitem(
        PLANS, "professional", _with(PLANS["professional"], minutes_per_month=1)
    )
    call_id = seed.call(owner["tenant_id"])
    update_row(Call, call_id, duration_seconds=90)
    contact_id = seed.contact(owner["tenant_id"], phone="+15550199")
    number_id = seed.phone_number(owner["tenant_id"])

    response = _outbound(client, owner, contact_id=contact_id, number_id=number_id)

    assert response.status_code == 402
    assert "1 call minutes per month" in response.json()["detail"]


def test_an_outbound_call_passes_the_plan_checks_on_business(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-outbound-business")
    _set_plan(owner, "business")
    contact_id = seed.contact(owner["tenant_id"], phone="+15550199")
    number_id = seed.phone_number(owner["tenant_id"])

    response = _outbound(client, owner, contact_id=contact_id, number_id=number_id)

    # The plan allows the call. Without recorded consent the call is refused for that reason, not the plan's.
    assert response.status_code != 402
    assert response.status_code == 409


def test_an_inbound_call_over_the_plan_limit_hears_not_in_service_and_is_not_recorded(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner = seed.owner("acme-inbound-limit")
    connect_twilio(client, owner, auth_token=TOKEN)
    seed.phone_number(owner["tenant_id"], "+15550100")
    monkeypatch.setitem(PLANS, STARTER, _with(PLANS[STARTER], calls_per_month=1))
    seed.call(owner["tenant_id"])

    response = post_signed(
        client, VOICE, {"To": "+15550100", "From": "+15550123", "CallSid": CALL_SID}
    )

    assert response.status_code == 200
    assert response.text == not_in_service()
    assert rows(Call, Call.call_sid == CALL_SID) == []


def test_an_inbound_call_within_the_plan_is_answered(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-inbound-open")
    connect_twilio(client, owner, auth_token=TOKEN)
    seed.phone_number(owner["tenant_id"], "+15550100")

    response = post_signed(
        client, VOICE, {"To": "+15550100", "From": "+15550123", "CallSid": CALL_SID}
    )

    assert response.status_code == 200
    assert response.text != not_in_service()
    assert len(rows(Call, Call.call_sid == CALL_SID)) == 1


def test_a_team_invitation_past_the_seat_limit_is_refused(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-seats-starter")
    headers = Seed.headers(owner["access_token"])
    for index in (1, 2):
        created = client.post(
            "/api/v1/users/invitations",
            json={
                "email": f"person{index}@acme-seats-starter.example.com",
                "role": "viewer",
            },
            headers=headers,
        )
        assert created.status_code == 201, created.text

    response = client.post(
        "/api/v1/users/invitations",
        json={"email": "person3@acme-seats-starter.example.com", "role": "viewer"},
        headers=headers,
    )

    assert response.status_code == 402
    assert response.json() == {
        "detail": "The Starter plan includes 3 seats and all of them are in use. "
        "Remove a member or upgrade the plan to invite more people."
    }


def test_a_plan_without_a_seat_cap_accepts_more_invitations(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-seats-enterprise")
    _set_plan(owner, "enterprise")
    headers = Seed.headers(owner["access_token"])

    for index in range(4):
        response = client.post(
            "/api/v1/users/invitations",
            json={
                "email": f"guest{index}@acme-seats-enterprise.example.com",
                "role": "viewer",
            },
            headers=headers,
        )
        assert response.status_code == 201, response.text


def test_a_workspace_with_an_unknown_plan_key_gets_the_free_plan_limits(
    seed: Seed,
) -> None:
    owner = seed.owner("acme-unknown-plan")
    update_row(Tenant, owner["tenant_id"], plan="legacy-2019")

    plan = run_db(lambda db: enforcement.effective_plan(db, owner["tenant_id"]))

    assert plan.key == STARTER


def test_a_missing_tenant_gets_the_free_plan_limits(seed: Seed) -> None:
    plan = run_db(lambda db: enforcement.effective_plan(db, uuid4()))

    assert plan.key == STARTER


def test_a_feature_the_plan_lacks_is_refused_with_its_label(seed: Seed) -> None:
    owner = seed.owner("acme-feature-crm")

    async def check(db):
        try:
            await enforcement.assert_feature(db, owner["tenant_id"], FEATURE_CRM)
        except PlanLimitExceeded as exc:
            return exc.message
        return None

    assert (
        run_db(check)
        == "The CRM is not included in the Starter plan. Upgrade the plan to use it."
    )


def test_a_feature_the_plan_includes_is_allowed(seed: Seed) -> None:
    owner = seed.owner("acme-feature-business")
    update_row(Tenant, owner["tenant_id"], plan="business")

    plan = run_db(
        lambda db: enforcement.assert_feature(db, owner["tenant_id"], FEATURE_CRM)
    )

    assert plan.key == "business"


def test_the_call_check_returns_the_plan_when_it_has_no_caps(seed: Seed) -> None:
    owner = seed.owner("acme-call-caps-none")
    update_row(Tenant, owner["tenant_id"], plan="enterprise")

    plan = run_db(
        lambda db: enforcement.assert_call_capacity(db, owner["tenant_id"], utc_now())
    )

    assert plan.key == "enterprise"


def _with(plan, **changes):
    return dataclasses.replace(plan, **changes)
