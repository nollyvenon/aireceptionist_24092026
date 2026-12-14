"""Task API: filtering, links to other records, completion with timeline entries, and deletion rules."""

from datetime import timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

from app.models.models import Activity, RoleEnum, Task
from app.services.clock import utc_now
from tests.support import Seed, rows


def _create(client: TestClient, headers: dict, **body) -> dict:
    response = client.post("/api/v1/tasks", json={"title": "Call back", **body}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_a_task_is_created_with_its_links_and_read_back(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-task-create")
    headers = Seed.headers(owner["access_token"])
    contact = seed.contact(owner["tenant_id"], "Grace")
    company = seed.company(owner["tenant_id"], "Initech")

    task = _create(
        client,
        headers,
        title="  Send quote  ",
        due_at="2026-06-01T09:30:00+02:00",
        assignee_id=str(owner["user_id"]),
        contact_id=str(contact),
        company_id=str(company),
    )

    assert task["title"] == "Send quote"
    assert task["contact_id"] == str(contact)
    assert task["company_id"] == str(company)
    fetched = client.get(f"/api/v1/tasks/{task['id']}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["id"] == task["id"]
    stored = rows(Task, Task.id == task["id"])[0]
    assert stored.created_by == owner["user_id"]


def test_a_blank_title_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-task-blank")

    response = client.post("/api/v1/tasks", json={"title": "   "}, headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 422


def test_a_link_to_a_record_outside_the_workspace_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-task-link")
    other = seed.owner("cov-task-link-other")
    foreign_contact = seed.contact(other["tenant_id"], "Stranger")

    response = client.post(
        "/api/v1/tasks",
        json={"title": "Ring", "contact_id": str(foreign_contact)},
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "Referenced record was not found in this workspace"


def test_the_list_filters_by_status_assignee_contact_and_overdue(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-task-filter")
    headers = Seed.headers(owner["access_token"])
    contact = seed.contact(owner["tenant_id"], "Linus")
    past = (utc_now() - timedelta(days=2)).isoformat()
    future = (utc_now() + timedelta(days=2)).isoformat()
    overdue = _create(client, headers, title="Overdue", due_at=past, contact_id=str(contact))
    upcoming = _create(client, headers, title="Upcoming", due_at=future, assignee_id=str(owner["user_id"]))
    undated = _create(client, headers, title="Undated")
    finished = _create(client, headers, title="Finished", due_at=past)
    assert client.post(f"/api/v1/tasks/{finished['id']}/complete", headers=headers).status_code == 200

    def ids(**params) -> list[str]:
        response = client.get("/api/v1/tasks", params=params, headers=headers)
        assert response.status_code == 200, response.text
        return [item["id"] for item in response.json()["items"]]

    assert set(ids(status="open")) == {overdue["id"], upcoming["id"], undated["id"]}
    assert ids(status="done") == [finished["id"]]
    assert ids(assignee_id=str(owner["user_id"])) == [upcoming["id"]]
    assert ids(contact_id=str(contact)) == [overdue["id"]]
    assert ids(overdue="true") == [overdue["id"]]
    unknown = client.get("/api/v1/tasks", params={"status": "later"}, headers=headers)
    assert unknown.status_code == 422


def test_tasks_are_ordered_by_due_time_with_undated_last_and_paginated(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-task-order")
    headers = Seed.headers(owner["access_token"])
    late = _create(client, headers, title="Late", due_at=(utc_now() + timedelta(days=5)).isoformat())
    early = _create(client, headers, title="Early", due_at=(utc_now() + timedelta(days=1)).isoformat())
    _create(client, headers, title="No date")

    first = client.get("/api/v1/tasks", params={"page_size": 2}, headers=headers).json()
    second = client.get("/api/v1/tasks", params={"page_size": 2, "page": 2}, headers=headers).json()

    assert first["total"] == 3
    assert [item["id"] for item in first["items"]] == [early["id"], late["id"]]
    assert [item["title"] for item in second["items"]] == ["No date"]


def test_a_task_can_be_updated_and_an_empty_title_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-task-update")
    headers = Seed.headers(owner["access_token"])
    task = _create(client, headers, title="Draft")

    renamed = client.patch(f"/api/v1/tasks/{task['id']}", json={"title": "Final"}, headers=headers)
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["title"] == "Final"

    cleared = client.patch(f"/api/v1/tasks/{task['id']}", json={"title": None}, headers=headers)
    assert cleared.status_code == 422
    assert rows(Task, Task.id == task["id"])[0].title == "Final"

    missing = client.patch(f"/api/v1/tasks/{uuid4()}", json={"title": "x"}, headers=headers)
    assert missing.status_code == 404
    assert missing.json()["detail"] == "Task not found"


def test_completing_a_task_records_it_on_the_contact_timeline_once(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-task-complete")
    headers = Seed.headers(owner["access_token"])
    contact = seed.contact(owner["tenant_id"], "Margaret")
    task = _create(client, headers, title="Confirm booking", contact_id=str(contact))

    done = client.post(f"/api/v1/tasks/{task['id']}/complete", headers=headers)

    assert done.status_code == 200, done.text
    assert done.json()["status"] == "done"
    assert done.json()["completed_at"] is not None
    entries = rows(Activity, Activity.contact_id == contact)
    assert [entry.subject for entry in entries] == ["Task completed: Confirm booking"]

    again = client.post(f"/api/v1/tasks/{task['id']}/complete", headers=headers)
    assert again.status_code == 409
    assert again.json()["detail"] == "Task is already complete"
    assert len(rows(Activity, Activity.contact_id == contact)) == 1


def test_deleting_a_task_is_limited_to_managers_and_owners(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-task-delete")
    task = _create(client, Seed.headers(owner["access_token"]), title="Remove me")
    sales = Seed.headers(seed.login(seed.member(owner["tenant_id"], RoleEnum.SALES, "cov-task-delete")))

    refused = client.delete(f"/api/v1/tasks/{task['id']}", headers=sales)
    assert refused.status_code == 403
    assert len(rows(Task, Task.id == task["id"])) == 1

    removed = client.delete(f"/api/v1/tasks/{task['id']}", headers=Seed.headers(owner["access_token"]))
    assert removed.status_code == 200
    assert removed.json() == {"status": "deleted"}
    assert rows(Task, Task.id == task["id"]) == []

    gone = client.delete(f"/api/v1/tasks/{task['id']}", headers=Seed.headers(owner["access_token"]))
    assert gone.status_code == 404
