"""Pipelines, stages, deals, stage moves, closing, and the forecast."""

from uuid import uuid4

from fastapi.testclient import TestClient

from tests.support import Seed

DEFAULT_KEYS = ["new", "qualified", "proposal", "negotiation"]


def _pipeline(client: TestClient, token: str, **fields) -> dict:
    response = client.post("/api/v1/pipelines", json={"name": "Sales", **fields}, headers=Seed.headers(token))
    assert response.status_code == 201, response.text
    return response.json()


def _deal(client: TestClient, token: str, pipeline_id: str, **fields) -> dict:
    body = {"pipeline_id": pipeline_id, "title": "Renewal", **fields}
    response = client.post("/api/v1/deals", json=body, headers=Seed.headers(token))
    assert response.status_code == 201, response.text
    return response.json()


def test_a_new_pipeline_gets_the_four_default_stages(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-pipe-default")

    pipeline = _pipeline(client, owner["access_token"])

    assert [s["key"] for s in pipeline["stages"]] == DEFAULT_KEYS
    assert pipeline["stages"][0]["probability"] == 10


def test_stage_keys_must_be_unique_and_well_formed(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-pipe-keys")
    headers = Seed.headers(owner["access_token"])

    duplicate = client.post(
        "/api/v1/pipelines",
        json={"name": "X", "stages": [{"key": "a", "name": "A", "probability": 1}, {"key": "a", "name": "B", "probability": 2}]},
        headers=headers,
    )
    malformed = client.post(
        "/api/v1/pipelines",
        json={"name": "X", "stages": [{"key": "Bad Key", "name": "A", "probability": 1}]},
        headers=headers,
    )
    out_of_range = client.post(
        "/api/v1/pipelines",
        json={"name": "X", "stages": [{"key": "ok", "name": "A", "probability": 101}]},
        headers=headers,
    )

    assert duplicate.status_code == 422
    assert malformed.status_code == 422
    assert out_of_range.status_code == 422


def test_pipeline_can_be_renamed_and_listed(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-pipe-rename")
    token = owner["access_token"]
    pipeline = _pipeline(client, token)

    renamed = client.patch(f"/api/v1/pipelines/{pipeline['id']}", json={"name": "Enterprise"}, headers=Seed.headers(token))
    listed = client.get("/api/v1/pipelines", headers=Seed.headers(token)).json()

    assert renamed.json()["name"] == "Enterprise"
    assert [p["name"] for p in listed] == ["Enterprise"]


def test_removing_a_stage_with_open_deals_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-pipe-block")
    token = owner["access_token"]
    pipeline = _pipeline(client, token)
    _deal(client, token, pipeline["id"], stage_key="proposal")

    trimmed = [s for s in pipeline["stages"] if s["key"] != "proposal"]
    response = client.patch(f"/api/v1/pipelines/{pipeline['id']}", json={"stages": trimmed}, headers=Seed.headers(token))

    assert response.status_code == 409
    assert "proposal" in response.json()["detail"]


def test_changing_a_stage_probability_updates_open_deals_in_it(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-pipe-prob")
    token = owner["access_token"]
    pipeline = _pipeline(client, token)
    deal = _deal(client, token, pipeline["id"], stage_key="proposal")
    assert deal["probability"] == 50

    stages = [dict(s, probability=60) if s["key"] == "proposal" else s for s in pipeline["stages"]]
    client.patch(f"/api/v1/pipelines/{pipeline['id']}", json={"stages": stages}, headers=Seed.headers(token))

    refreshed = client.get(f"/api/v1/deals/{deal['id']}", headers=Seed.headers(token)).json()
    assert refreshed["probability"] == 60


def test_deal_starts_in_the_first_stage_when_none_is_given(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-deal-default")
    token = owner["access_token"]
    pipeline = _pipeline(client, token)

    deal = _deal(client, token, pipeline["id"], amount="1500.50")

    assert deal["stage_key"] == "new"
    assert deal["probability"] == 10
    assert deal["status"] == "open"
    assert deal["amount"] == "1500.50"
    assert deal["stage_history"][0]["from"] is None
    assert deal["stage_history"][0]["to"] == "new"


def test_deal_rejects_a_stage_that_is_not_in_its_pipeline(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-deal-badstage")
    token = owner["access_token"]
    pipeline = _pipeline(client, token)

    response = client.post(
        "/api/v1/deals",
        json={"pipeline_id": pipeline["id"], "title": "X", "stage_key": "nowhere"},
        headers=Seed.headers(token),
    )

    assert response.status_code == 422


def test_deal_rejects_a_pipeline_from_another_workspace(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme-deal-pipe")
    globex = seed.owner("globex-deal-pipe")
    foreign = _pipeline(client, globex["access_token"])

    response = client.post(
        "/api/v1/deals",
        json={"pipeline_id": foreign["id"], "title": "X"},
        headers=Seed.headers(acme["access_token"]),
    )

    assert response.status_code == 404


def test_deal_rejects_a_contact_from_another_workspace(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme-deal-contact")
    globex = seed.owner("globex-deal-contact")
    pipeline = _pipeline(client, acme["access_token"])
    foreign_contact = seed.contact(globex["tenant_id"])

    response = client.post(
        "/api/v1/deals",
        json={"pipeline_id": pipeline["id"], "title": "X", "contact_id": str(foreign_contact)},
        headers=Seed.headers(acme["access_token"]),
    )

    assert response.status_code == 422


def test_moving_a_stage_records_history_probability_and_timeline(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-deal-move")
    token = owner["access_token"]
    pipeline = _pipeline(client, token)
    deal = _deal(client, token, pipeline["id"])

    moved = client.post(f"/api/v1/deals/{deal['id']}/stage", json={"stage_key": "negotiation"}, headers=Seed.headers(token))

    assert moved.status_code == 200
    body = moved.json()
    assert body["stage_key"] == "negotiation"
    assert body["probability"] == 75
    assert [h["to"] for h in body["stage_history"]] == ["new", "negotiation"]
    assert body["stage_history"][1]["from"] == "new"
    timeline = client.get(f"/api/v1/activities?deal_id={deal['id']}", headers=Seed.headers(token)).json()
    assert timeline["items"][0]["subject"] == "Deal moved from new to negotiation"


def test_moving_to_the_same_stage_changes_nothing(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-deal-same")
    token = owner["access_token"]
    pipeline = _pipeline(client, token)
    deal = _deal(client, token, pipeline["id"])

    body = client.post(f"/api/v1/deals/{deal['id']}/stage", json={"stage_key": "new"}, headers=Seed.headers(token)).json()

    assert len(body["stage_history"]) == 1


def test_moving_to_an_unknown_stage_is_rejected(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-deal-unknown")
    token = owner["access_token"]
    pipeline = _pipeline(client, token)
    deal = _deal(client, token, pipeline["id"])

    response = client.post(f"/api/v1/deals/{deal['id']}/stage", json={"stage_key": "ghost"}, headers=Seed.headers(token))

    assert response.status_code == 422


def test_won_deal_is_closed_at_full_probability_and_cannot_move(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-deal-won")
    token = owner["access_token"]
    pipeline = _pipeline(client, token)
    deal = _deal(client, token, pipeline["id"], amount="200")

    won = client.post(f"/api/v1/deals/{deal['id']}/won", headers=Seed.headers(token)).json()
    moved = client.post(f"/api/v1/deals/{deal['id']}/stage", json={"stage_key": "new"}, headers=Seed.headers(token))
    again = client.post(f"/api/v1/deals/{deal['id']}/won", headers=Seed.headers(token))

    assert won["status"] == "won"
    assert won["probability"] == 100
    assert won["closed_at"] is not None
    assert moved.status_code == 409
    assert again.status_code == 409


def test_lost_deal_needs_a_reason_and_has_zero_probability(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-deal-lost")
    token = owner["access_token"]
    pipeline = _pipeline(client, token)
    deal = _deal(client, token, pipeline["id"])

    blank = client.post(f"/api/v1/deals/{deal['id']}/lost", json={"reason": "   "}, headers=Seed.headers(token))
    lost = client.post(f"/api/v1/deals/{deal['id']}/lost", json={"reason": "Chose a competitor"}, headers=Seed.headers(token))

    assert blank.status_code == 422
    assert lost.json()["status"] == "lost"
    assert lost.json()["probability"] == 0
    assert lost.json()["lost_reason"] == "Chose a competitor"


def test_deal_list_filters_by_status_and_stage(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-deal-list")
    token = owner["access_token"]
    pipeline = _pipeline(client, token)
    open_deal = _deal(client, token, pipeline["id"], stage_key="proposal")
    closed = _deal(client, token, pipeline["id"])
    client.post(f"/api/v1/deals/{closed['id']}/won", headers=Seed.headers(token))

    open_only = client.get("/api/v1/deals?status=open", headers=Seed.headers(token)).json()
    proposal = client.get("/api/v1/deals?stage_key=proposal", headers=Seed.headers(token)).json()
    bad = client.get("/api/v1/deals?status=maybe", headers=Seed.headers(token))

    assert [d["id"] for d in open_only["items"]] == [open_deal["id"]]
    assert [d["id"] for d in proposal["items"]] == [open_deal["id"]]
    assert bad.status_code == 422


def test_deal_details_can_be_updated_but_stage_cannot_be_sneaked_in(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-deal-patch")
    token = owner["access_token"]
    pipeline = _pipeline(client, token)
    deal = _deal(client, token, pipeline["id"])

    response = client.patch(
        f"/api/v1/deals/{deal['id']}",
        json={"title": "Bigger renewal", "amount": "999.99", "expected_close_date": "2027-01-31", "stage_key": "negotiation"},
        headers=Seed.headers(token),
    )

    body = response.json()
    assert body["title"] == "Bigger renewal"
    assert body["amount"] == "999.99"
    assert body["expected_close_date"] == "2027-01-31"
    assert body["stage_key"] == "new"


def test_patching_a_deal_to_another_workspace_contact_is_rejected(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme-deal-patchref")
    globex = seed.owner("globex-deal-patchref")
    token = acme["access_token"]
    pipeline = _pipeline(client, token)
    deal = _deal(client, token, pipeline["id"])
    foreign_contact = seed.contact(globex["tenant_id"])

    response = client.patch(
        f"/api/v1/deals/{deal['id']}",
        json={"contact_id": str(foreign_contact)},
        headers=Seed.headers(token),
    )

    assert response.status_code == 422


def test_forecast_sums_open_weighted_and_closed_amounts(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-forecast")
    token = owner["access_token"]
    pipeline = _pipeline(client, token)
    _deal(client, token, pipeline["id"], amount="1000", stage_key="proposal")  # 50% -> 500.00
    _deal(client, token, pipeline["id"], amount="400", stage_key="negotiation")  # 75% -> 300.00
    _deal(client, token, pipeline["id"], title="No amount yet")  # 0 amount, 10%
    winner = _deal(client, token, pipeline["id"], amount="250")
    loser = _deal(client, token, pipeline["id"], amount="100")
    client.post(f"/api/v1/deals/{winner['id']}/won", headers=Seed.headers(token))
    client.post(f"/api/v1/deals/{loser['id']}/lost", json={"reason": "Budget"}, headers=Seed.headers(token))

    body = client.get(f"/api/v1/deals/forecast?pipeline_id={pipeline['id']}", headers=Seed.headers(token)).json()

    assert body["currency"] == "USD"
    assert body["open_deals"] == 3
    assert body["open_amount"] == "1400.00"
    assert body["weighted_open_amount"] == "800.00"
    assert body["won_deals"] == 1
    assert body["won_amount"] == "250.00"
    assert body["lost_deals"] == 1
    assert body["lost_amount"] == "100.00"
    assert body["win_rate_percent"] == "50.0"
    stages = {s["stage_key"]: s for s in body["by_stage"]}
    assert stages["proposal"]["amount"] == "1000.00"
    assert stages["proposal"]["weighted_amount"] == "500.00"
    assert stages["negotiation"]["weighted_amount"] == "300.00"
    assert stages["qualified"]["open_deals"] == 0


def test_forecast_for_an_empty_pipeline_has_no_win_rate(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-forecast-empty")
    pipeline = _pipeline(client, owner["access_token"])

    body = client.get(f"/api/v1/deals/forecast?pipeline_id={pipeline['id']}", headers=Seed.headers(owner["access_token"])).json()

    assert body["open_amount"] == "0.00"
    assert body["win_rate_percent"] is None
    assert body["currency"] == "USD"


def test_forecast_refuses_mixed_currencies_until_one_is_chosen(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-forecast-fx")
    token = owner["access_token"]
    pipeline = _pipeline(client, token)
    _deal(client, token, pipeline["id"], amount="100", currency="USD")
    _deal(client, token, pipeline["id"], amount="90", currency="EUR")

    mixed = client.get(f"/api/v1/deals/forecast?pipeline_id={pipeline['id']}", headers=Seed.headers(token))
    eur = client.get(f"/api/v1/deals/forecast?pipeline_id={pipeline['id']}&currency=EUR", headers=Seed.headers(token)).json()

    assert mixed.status_code == 422
    assert eur["currency"] == "EUR"
    assert eur["open_amount"] == "90.00"


def test_forecast_rejects_a_bad_currency_code(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-forecast-code")
    pipeline = _pipeline(client, owner["access_token"])

    response = client.get(
        f"/api/v1/deals/forecast?pipeline_id={pipeline['id']}&currency=usd",
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 422


def test_forecast_for_an_unknown_pipeline_is_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-forecast-404")

    response = client.get(f"/api/v1/deals/forecast?pipeline_id={uuid4()}", headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 404


def test_deal_from_another_workspace_is_not_found(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme-deal-isolation")
    globex = seed.owner("globex-deal-isolation")
    deal = _deal(client, acme["access_token"], _pipeline(client, acme["access_token"])["id"])
    headers = Seed.headers(globex["access_token"])

    assert client.get(f"/api/v1/deals/{deal['id']}", headers=headers).status_code == 404
    assert client.post(f"/api/v1/deals/{deal['id']}/won", headers=headers).status_code == 404
    assert client.delete(f"/api/v1/deals/{deal['id']}", headers=headers).status_code == 404


def test_only_managers_delete_deals(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-deal-delete")
    sales = seed.login(seed.member(owner["tenant_id"], "sales", "acme-deal-delete"))
    deal = _deal(client, owner["access_token"], _pipeline(client, owner["access_token"])["id"])

    denied = client.delete(f"/api/v1/deals/{deal['id']}", headers=Seed.headers(sales))
    allowed = client.delete(f"/api/v1/deals/{deal['id']}", headers=Seed.headers(owner["access_token"]))

    assert denied.status_code == 403
    assert allowed.status_code == 200
