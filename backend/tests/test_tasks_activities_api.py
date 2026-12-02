"""Tasks, the timeline of activities, and how they link to contacts, companies and deals."""

from datetime import timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

from tests.support import Seed, utc_now_naive


def _task(client: TestClient, token: str, **fields) -> dict:
    response = client.post("/api/v1/tasks", json={"title": "Call back", **fields}, headers=Seed.headers(token))
    assert response.status_code == 201, response.text
    return response.json()


def _activity(client: TestClient, token: str, **fields) -> dict:
    body = {"kind": "note", "subject": "Spoke today", **fields}
    response = client.post("/api/v1/activities", json=body, headers=Seed.headers(token))
    assert response.status_code == 201, response.text
    return response.json()


def test_task_is_created_and_completed_with_a_timeline_entry(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-task-complete")
    token = owner["access_token"]
    contact = seed.contact(owner["tenant_id"], "Ada")
    task = _task(client, token, contact_id=str(contact))

    done = client.post(f"/api/v1/tasks/{task['id']}/complete", headers=Seed.headers(token))
    again = client.post(f"/api/v1/tasks/{task['id']}/complete", headers=Seed.headers(token))

    assert done.status_code == 200
    assert done.json()["status"] == "done"
    assert done.json()["completed_at"] is not None
    assert again.status_code == 409
    timeline = client.get(f"/api/v1/activities?contact_id={contact}", headers=Seed.headers(token)).json()
    assert timeline["items"][0]["subject"] == "Task completed: Call back"


def test_task_title_is_required_and_trimmed(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-task-title")
    headers = Seed.headers(owner["access_token"])

    blank = client.post("/api/v1/tasks", json={"title": "   "}, headers=headers)
    trimmed = _task(client, owner["access_token"], title="  Send quote  ")

    assert blank.status_code == 422
    assert trimmed["title"] == "Send quote"


def test_task_due_time_with_an_offset_is_stored_as_utc(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-task-utc")

    task = _task(client, owner["access_token"], due_at="2027-03-01T12:00:00+02:00")

    assert task["due_at"].startswith("2027-03-01T10:00:00")


def test_overdue_filter_returns_open_tasks_whose_time_has_passed(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-task-overdue")
    token = owner["access_token"]
    past = (utc_now_naive() - timedelta(days=2)).isoformat()
    future = (utc_now_naive() + timedelta(days=2)).isoformat()
    late = _task(client, token, title="Late", due_at=past)
    _task(client, token, title="Later", due_at=future)
    _task(client, token, title="No date")
    finished = _task(client, token, title="Finished late", due_at=past)
    client.post(f"/api/v1/tasks/{finished['id']}/complete", headers=Seed.headers(token))

    overdue = client.get("/api/v1/tasks?overdue=true", headers=Seed.headers(token)).json()

    assert [t["id"] for t in overdue["items"]] == [late["id"]]


def test_task_list_orders_by_due_date_with_undated_tasks_last(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-task-order")
    token = owner["access_token"]
    undated = _task(client, token, title="Undated")
    later = _task(client, token, title="Later", due_at=(utc_now_naive() + timedelta(days=5)).isoformat())
    sooner = _task(client, token, title="Sooner", due_at=(utc_now_naive() + timedelta(days=1)).isoformat())

    items = client.get("/api/v1/tasks", headers=Seed.headers(token)).json()["items"]

    assert [t["id"] for t in items] == [sooner["id"], later["id"], undated["id"]]


def test_task_can_be_assigned_to_a_member_and_reassigned(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-task-assign")
    token = owner["access_token"]
    rec = seed.member(owner["tenant_id"], "receptionist", "acme-task-assign")
    task = _task(client, token)
    members = client.get("/api/v1/users", headers=Seed.headers(token)).json()
    rec_id = next(u["id"] for u in members if u["email"] == rec)

    patched = client.patch(f"/api/v1/tasks/{task['id']}", json={"assignee_id": rec_id}, headers=Seed.headers(token))
    filtered = client.get(f"/api/v1/tasks?assignee_id={rec_id}", headers=Seed.headers(token)).json()

    assert patched.json()["assignee_id"] == rec_id
    assert [t["id"] for t in filtered["items"]] == [task["id"]]


def test_task_cannot_link_a_record_from_another_workspace(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme-task-link")
    globex = seed.owner("globex-task-link")
    foreign_contact = seed.contact(globex["tenant_id"])

    response = client.post(
        "/api/v1/tasks",
        json={"title": "Call", "contact_id": str(foreign_contact)},
        headers=Seed.headers(acme["access_token"]),
    )

    assert response.status_code == 422


def test_patch_cannot_clear_the_title(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-task-clear")
    task = _task(client, owner["access_token"])

    response = client.patch(f"/api/v1/tasks/{task['id']}", json={"title": None}, headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 422


def test_viewer_reads_tasks_but_cannot_create_them(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-task-viewer")
    viewer = seed.login(seed.member(owner["tenant_id"], "viewer", "acme-task-viewer"))
    task = _task(client, owner["access_token"])

    read = client.get(f"/api/v1/tasks/{task['id']}", headers=Seed.headers(viewer))
    created = client.post("/api/v1/tasks", json={"title": "x"}, headers=Seed.headers(viewer))

    assert read.status_code == 200
    assert created.status_code == 403


def test_task_from_another_workspace_is_not_found(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme-task-isolation")
    globex = seed.owner("globex-task-isolation")
    task = _task(client, acme["access_token"])
    headers = Seed.headers(globex["access_token"])

    assert client.get(f"/api/v1/tasks/{task['id']}", headers=headers).status_code == 404
    assert client.post(f"/api/v1/tasks/{task['id']}/complete", headers=headers).status_code == 404
    assert client.delete(f"/api/v1/tasks/{task['id']}", headers=headers).status_code == 404


def test_task_delete_needs_manager_rights(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-task-delete")
    support = seed.login(seed.member(owner["tenant_id"], "support", "acme-task-delete"))
    task = _task(client, owner["access_token"])

    denied = client.delete(f"/api/v1/tasks/{task['id']}", headers=Seed.headers(support))
    allowed = client.delete(f"/api/v1/tasks/{task['id']}", headers=Seed.headers(owner["access_token"]))

    assert denied.status_code == 403
    assert allowed.status_code == 200


def test_activity_needs_a_subject_or_a_body(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-activity-empty")

    response = client.post(
        "/api/v1/activities",
        json={"kind": "note", "subject": "  "},
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 422


def test_system_kind_cannot_be_recorded_by_hand(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-activity-system")

    response = client.post(
        "/api/v1/activities",
        json={"kind": "system", "subject": "Faked event"},
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 422


def test_notes_calls_emails_and_meetings_are_recorded_and_filterable(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-activity-kinds")
    token = owner["access_token"]
    contact = seed.contact(owner["tenant_id"])
    company = seed.company(owner["tenant_id"], "Hooli")
    _activity(client, token, kind="call", contact_id=str(contact))
    _activity(client, token, kind="email", body="Sent the deck", contact_id=str(contact))
    _activity(client, token, kind="meeting", subject="Demo", company_id=str(company))

    by_contact = client.get(f"/api/v1/activities?contact_id={contact}", headers=Seed.headers(token)).json()
    by_company = client.get(f"/api/v1/activities?company_id={company}", headers=Seed.headers(token)).json()

    assert by_contact["total"] == 2
    assert {a["kind"] for a in by_contact["items"]} == {"call", "email"}
    assert by_company["total"] == 1


def test_manual_activity_can_be_deleted_but_system_events_cannot(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-activity-delete")
    token = owner["access_token"]
    manual = _activity(client, token)
    task = _task(client, token)
    client.post(f"/api/v1/tasks/{task['id']}/complete", headers=Seed.headers(token))
    system_event = client.get("/api/v1/activities?page_size=1", headers=Seed.headers(token)).json()["items"][0]

    deleted = client.delete(f"/api/v1/activities/{manual['id']}", headers=Seed.headers(token))
    refused = client.delete(f"/api/v1/activities/{system_event['id']}", headers=Seed.headers(token))

    assert deleted.status_code == 200
    assert refused.status_code == 409


def test_activity_for_a_missing_id_is_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-activity-missing")

    response = client.delete(f"/api/v1/activities/{uuid4()}", headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 404


def test_activities_from_another_workspace_are_invisible(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme-activity-isolation")
    globex = seed.owner("globex-activity-isolation")
    _activity(client, acme["access_token"])

    listed = client.get("/api/v1/activities", headers=Seed.headers(globex["access_token"])).json()

    assert listed["total"] == 0
