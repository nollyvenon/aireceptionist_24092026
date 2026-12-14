"""Pipelines API: creating pipelines with default or custom stages, renaming, and stage changes that protect open deals."""

from uuid import uuid4

from fastapi.testclient import TestClient

from app.models.models import Deal, Pipeline
from tests.support import Seed, run_db, rows


def _deal(tenant_id, pipeline_id, stage_key: str, probability: int = 10) -> None:
    async def work(db):
        db.add(
            Deal(
                tenant_id=tenant_id,
                pipeline_id=pipeline_id,
                title="Kitchen refit",
                stage_key=stage_key,
                probability=probability,
            )
        )
        await db.commit()

    run_db(work)


def _stage(key: str, name: str, probability: int) -> dict:
    return {"key": key, "name": name, "probability": probability}


def test_a_pipeline_without_stages_gets_the_four_default_stages(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-pipe-default")
    headers = Seed.headers(owner["access_token"])

    response = client.post("/api/v1/pipelines", json={"name": "  Sales  "}, headers=headers)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["name"] == "Sales"
    assert [stage["key"] for stage in body["stages"]] == ["new", "qualified", "proposal", "negotiation"]


def test_a_pipeline_with_custom_stages_is_created_and_listed_oldest_first(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-pipe-custom")
    headers = Seed.headers(owner["access_token"])
    first = client.post(
        "/api/v1/pipelines",
        json={"name": "Renovations", "stages": [_stage("survey", "Survey", 20), _stage("won_job", "Won", 100)]},
        headers=headers,
    ).json()
    second = client.post("/api/v1/pipelines", json={"name": "Support"}, headers=headers).json()

    listed = client.get("/api/v1/pipelines", headers=headers)

    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [first["id"], second["id"]]
    assert listed.json()[0]["stages"][0] == _stage("survey", "Survey", 20)


def test_duplicate_stage_keys_and_bad_stage_keys_are_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-pipe-invalid")
    headers = Seed.headers(owner["access_token"])

    duplicate = client.post(
        "/api/v1/pipelines",
        json={"name": "Dup", "stages": [_stage("a", "A", 10), _stage("a", "Again", 20)]},
        headers=headers,
    )
    bad_key = client.post(
        "/api/v1/pipelines",
        json={"name": "Bad", "stages": [_stage("Bad Key", "Bad", 10)]},
        headers=headers,
    )

    assert duplicate.status_code == 422
    assert bad_key.status_code == 422


def test_a_pipeline_can_be_read_and_unknown_ones_are_not_found(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-pipe-get")
    other = seed.owner("cov-pipe-get-other")
    headers = Seed.headers(owner["access_token"])
    created = client.post("/api/v1/pipelines", json={"name": "Mine"}, headers=headers).json()
    foreign = client.post(
        "/api/v1/pipelines", json={"name": "Theirs"}, headers=Seed.headers(other["access_token"])
    ).json()

    found = client.get(f"/api/v1/pipelines/{created['id']}", headers=headers)
    hidden = client.get(f"/api/v1/pipelines/{foreign['id']}", headers=headers)
    missing = client.get(f"/api/v1/pipelines/{uuid4()}", headers=headers)

    assert found.status_code == 200
    assert found.json()["name"] == "Mine"
    assert hidden.status_code == 404
    assert missing.status_code == 404
    assert missing.json()["detail"] == "Pipeline not found"


def test_a_pipeline_is_renamed_without_touching_its_stages(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-pipe-rename")
    headers = Seed.headers(owner["access_token"])
    created = client.post("/api/v1/pipelines", json={"name": "Old"}, headers=headers).json()

    response = client.patch(f"/api/v1/pipelines/{created['id']}", json={"name": "  New name "}, headers=headers)

    assert response.status_code == 200, response.text
    assert response.json()["name"] == "New name"
    assert response.json()["stages"] == created["stages"]


def test_a_stage_cannot_be_removed_while_open_deals_are_in_it(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-pipe-blocked")
    headers = Seed.headers(owner["access_token"])
    created = client.post("/api/v1/pipelines", json={"name": "Blocked"}, headers=headers).json()
    _deal(owner["tenant_id"], created["id"], "proposal")

    response = client.patch(
        f"/api/v1/pipelines/{created['id']}",
        json={"stages": [_stage("new", "New", 5), _stage("qualified", "Qualified", 25)]},
        headers=headers,
    )

    assert response.status_code == 409
    assert "proposal" in response.json()["detail"]
    stored = rows(Pipeline, Pipeline.id == created["id"])[0]
    assert [s["key"] for s in stored.stages] == ["new", "qualified", "proposal", "negotiation"]


def test_changing_a_stage_probability_updates_only_open_deals_in_that_stage(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-pipe-prob")
    headers = Seed.headers(owner["access_token"])
    created = client.post("/api/v1/pipelines", json={"name": "Prob"}, headers=headers).json()
    _deal(owner["tenant_id"], created["id"], "proposal", probability=50)
    _deal(owner["tenant_id"], created["id"], "new", probability=5)
    new_stages = [
        _stage("new", "New", 5),
        _stage("qualified", "Qualified", 25),
        _stage("proposal", "Proposal", 60),
        _stage("negotiation", "Negotiation", 80),
    ]

    response = client.patch(f"/api/v1/pipelines/{created['id']}", json={"stages": new_stages}, headers=headers)

    assert response.status_code == 200, response.text
    assert response.json()["stages"] == new_stages
    probabilities = {deal.stage_key: deal.probability for deal in rows(Deal, Deal.pipeline_id == created["id"])}
    assert probabilities == {"proposal": 60, "new": 5}


def test_a_stage_can_be_removed_once_no_open_deal_is_in_it(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-pipe-remove")
    headers = Seed.headers(owner["access_token"])
    created = client.post("/api/v1/pipelines", json={"name": "Trim"}, headers=headers).json()
    trimmed = [_stage("new", "New", 5), _stage("qualified", "Qualified", 25)]

    response = client.patch(f"/api/v1/pipelines/{created['id']}", json={"stages": trimmed}, headers=headers)

    assert response.status_code == 200, response.text
    assert [stage["key"] for stage in response.json()["stages"]] == ["new", "qualified"]


def test_a_pipeline_change_by_a_viewer_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-pipe-viewer")
    created = client.post(
        "/api/v1/pipelines", json={"name": "Locked"}, headers=Seed.headers(owner["access_token"])
    ).json()
    viewer = Seed.headers(seed.login(seed.member(owner["tenant_id"], "viewer", "cov-pipe-viewer")))

    response = client.patch(f"/api/v1/pipelines/{created['id']}", json={"name": "Hacked"}, headers=viewer)

    assert response.status_code == 403
    assert rows(Pipeline, Pipeline.id == created["id"])[0].name == "Locked"
