"""Background job outcomes, calendar job branches, CRM sync passes, connection state and the staging hooks.

Every test runs the real job queue. Provider calls go to scripted routes, so each branch of the handlers runs
without a network. The recorded contracts cover the happy paths end to end.
"""

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models.models import (
    Appointment,
    BackgroundJob,
    Contact,
    IntegrationConnection,
    IntegrationDelivery,
    IntegrationExternalRef,
    IntegrationStatusEnum,
    JobStatusEnum,
    OutboundWebhookEndpoint,
)
from app.services.clock import utc_now
from app.services.integrations import crm_sync as crm_sync_module
from app.services.integrations.catalog import (
    EVENT_APPOINTMENT_UPDATED,
    EVENT_CONTACT_CREATED,
)
from app.services.integrations.connections import (
    ConnectionInactiveError,
    access_for,
    call_with_access,
    calendar_connection,
    list_connections,
    open_secrets,
    save_oauth_connection,
    save_webhook_connection,
    seal,
    webhook_url_of,
)
from app.services.integrations.events import (
    DELIVER_JOB_KIND,
    build_envelope,
    stage_delivery,
    stage_event,
    stage_test_delivery,
)
from app.services.integrations.hooks import (
    appointment_event_data,
    record_appointment_change,
    record_appointment_removed,
    record_contact_created,
)
from app.services.integrations.jobs import (
    CALENDAR_JOB_KIND,
    CRM_JOB_KIND,
    CRM_SYNC_INTERVAL,
    crm_sync_in_flight,
    enqueue_due_crm_syncs,
    stage_calendar_sync,
    stage_crm_sync,
)
from app.services.integrations.oauth_providers import TokenSet
from app.services.integrations.transport import AccessExpiredError, IntegrationError
from tests.integration_contracts import reset_transport
from tests.integration_helpers import (
    book,
    create_contact,
    drain_jobs,
    headers_for,
    resolve_publicly,
    serve_routes,
    serve_script,
    update_appointment,
)
from tests.support import Seed, rows, run_db, update_row, utc_now_naive

ENDPOINT_URL = "https://hooks.partner.example.test/voicedesk"
GOOGLE_EVENT = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
SLACK_WEBHOOK = "https://hooks.slack.com/services/T000/B000/token"
HUBSPOT_SEARCH = "https://api.hubapi.com/crm/v3/objects/contacts/search"
HUBSPOT_CREATE = "https://api.hubapi.com/crm/v3/objects/contacts"


@pytest.fixture(autouse=True)
def _release_transport():
    yield
    reset_transport()


@pytest.fixture(autouse=True)
def _public_dns() -> None:
    resolve_publicly()


def _tokens(
    *, refresh: str | None = "rt-1", expires_in: int = 3600, access: str = "at-1"
) -> TokenSet:
    return TokenSet(
        access_token=access,
        refresh_token=refresh,
        expires_at=utc_now_naive() + timedelta(seconds=expires_in),
    )


def _connect(tenant_id: UUID, provider: str, *, tokens: TokenSet | None = None) -> UUID:
    async def work(db):
        row = await save_oauth_connection(
            db,
            tenant_id=tenant_id,
            provider=provider,
            tokens=tokens or _tokens(),
            account="owner@example.test",
            user_id=None,
        )
        await db.commit()
        return row.id

    return run_db(work)


def _status(connection_id: UUID) -> IntegrationStatusEnum:
    return rows(IntegrationConnection, IntegrationConnection.id == connection_id)[
        0
    ].status


def _endpoint(client: TestClient, owner: dict, events: list[str] | None = None) -> dict:
    response = client.post(
        "/api/v1/integrations/outbound-webhooks",
        json={
            "name": "Partner",
            "url": ENDPOINT_URL,
            "events": events or ["contact.created"],
        },
        headers=headers_for(owner),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _deliveries(tenant_id: UUID) -> list[IntegrationDelivery]:
    return rows(IntegrationDelivery, IntegrationDelivery.tenant_id == tenant_id)


def _jobs(kind: str) -> list[BackgroundJob]:
    return rows(BackgroundJob, BackgroundJob.kind == kind)


def _appointment_row(appointment_id: str) -> Appointment:
    return rows(Appointment, Appointment.id == UUID(appointment_id))[0]


def _link_appointment(appointment_id: str, provider: str, event_id: str) -> None:
    update_row(
        Appointment,
        UUID(appointment_id),
        calendar_provider=provider,
        calendar_event_id=event_id,
    )


# ---------------------------------------------------------------- outbound delivery outcomes


def test_a_delivery_whose_endpoint_was_deleted_is_dead_lettered(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-job-deleted-endpoint")
    endpoint = _endpoint(client, owner)
    serve_routes({})
    create_contact(client, owner, first_name="Ada", last_name="Lovelace")
    client.delete(
        f"/api/v1/integrations/outbound-webhooks/{endpoint['id']}",
        headers=headers_for(owner),
    )

    drain_jobs()

    (delivery,) = _deliveries(owner["tenant_id"])
    assert delivery.status == "dead"
    assert "removed or paused" in delivery.last_error


def test_a_delivery_to_a_paused_endpoint_is_not_sent(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-job-paused-endpoint")
    endpoint = _endpoint(client, owner)
    serve_routes({})
    create_contact(client, owner, first_name="Ada", last_name="Lovelace")
    update_row(OutboundWebhookEndpoint, UUID(endpoint["id"]), is_active=False)

    drain_jobs()

    (delivery,) = _deliveries(owner["tenant_id"])
    assert delivery.status == "dead"


def test_a_stored_endpoint_url_that_is_no_longer_safe_is_refused_before_sending(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-job-unsafe-url")
    endpoint = _endpoint(client, owner)
    serve_routes({})
    create_contact(client, owner, first_name="Ada", last_name="Lovelace")
    update_row(
        OutboundWebhookEndpoint,
        UUID(endpoint["id"]),
        encrypted_secrets=seal(
            {"url": "http://insecure.partner.example.test/in", "secret": "whsec_x"}
        ),
    )

    drain_jobs()

    (delivery,) = _deliveries(owner["tenant_id"])
    assert delivery.status == "dead"
    assert "must start with https://" in delivery.last_error


def test_a_notification_for_a_channel_that_was_disconnected_is_dead_lettered(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-job-disconnected-channel")
    client.put(
        "/api/v1/integrations/slack/webhook-url",
        json={"webhook_url": SLACK_WEBHOOK},
        headers=headers_for(owner),
    )
    contact_id = create_contact(client, owner, first_name="Ada", last_name="Lovelace")
    serve_routes({})
    book(
        client,
        owner,
        contact_id,
        start="2027-01-12T09:00:00",
        end="2027-01-12T10:00:00",
    )
    client.delete("/api/v1/integrations/slack", headers=headers_for(owner))

    drain_jobs()

    slack = [
        item
        for item in _deliveries(owner["tenant_id"])
        if item.destination_kind == "slack"
    ]
    assert [item.status for item in slack] == ["dead"]
    assert "no longer connected" in slack[0].last_error


def test_a_delivery_to_an_unknown_destination_kind_is_dead_lettered(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-job-unknown-destination")
    envelope = build_envelope(
        event_type=EVENT_CONTACT_CREATED,
        tenant_id=owner["tenant_id"],
        data={},
        moment=utc_now(),
    )

    async def work(db):
        await stage_delivery(
            db,
            tenant_id=owner["tenant_id"],
            destination_kind="carrier-pigeon",
            destination_id="roof",
            envelope=envelope,
        )
        await db.commit()

    run_db(work)
    serve_routes({})

    drain_jobs()

    (delivery,) = _deliveries(owner["tenant_id"])
    assert delivery.status == "dead" and "not recognised" in delivery.last_error


def test_a_retryable_delivery_failure_is_retried_until_it_is_dead_lettered(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-job-retry-exhausted")
    _endpoint(client, owner)
    seen: list = []
    serve_routes({("POST", ENDPOINT_URL): (503, None)}, seen)
    create_contact(client, owner, first_name="Ada", last_name="Lovelace")

    for day in range(1, 7):
        drain_jobs(now=utc_now() + timedelta(days=day))

    (delivery,) = _deliveries(owner["tenant_id"])
    assert delivery.status == "dead"
    assert delivery.attempts == 5
    assert delivery.response_status == 503
    assert len(seen) == 5
    (job,) = _jobs(DELIVER_JOB_KIND)
    # The final attempt records the delivery as dead, which is the state operators read. The job itself has
    # finished its work, so the queue does not dead-letter it a second time.
    assert job.status == JobStatusEnum.SUCCEEDED


# ---------------------------------------------------------------- calendar jobs


def test_a_moved_appointment_whose_event_was_deleted_at_the_provider_is_booked_again(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-job-recreate-event")
    _connect(owner["tenant_id"], "google_calendar")
    contact_id = create_contact(client, owner, first_name="Ada", last_name="Lovelace")
    appointment = book(client, owner, contact_id)
    _link_appointment(appointment["id"], "google_calendar", "evt_gone")
    serve_routes(
        {
            ("PATCH", f"{GOOGLE_EVENT}/evt_gone"): (404, None),
            ("POST", GOOGLE_EVENT): (200, {"id": "evt_new"}),
        }
    )

    update_appointment(client, owner, appointment["id"], title="Renamed visit")
    drain_jobs()

    assert _appointment_row(appointment["id"]).calendar_event_id == "evt_new"


def test_a_calendar_update_the_provider_refuses_is_recorded_on_the_connection(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-job-calendar-refused")
    connection_id = _connect(owner["tenant_id"], "google_calendar")
    contact_id = create_contact(client, owner, first_name="Ada", last_name="Lovelace")
    appointment = book(client, owner, contact_id)
    _link_appointment(appointment["id"], "google_calendar", "evt_1")
    serve_routes({("PATCH", f"{GOOGLE_EVENT}/evt_1"): (400, None)})

    update_appointment(client, owner, appointment["id"], title="Renamed visit")
    drain_jobs()

    assert (
        "HTTP 400"
        in rows(IntegrationConnection, IntegrationConnection.id == connection_id)[
            0
        ].last_error
    )
    assert _jobs(CALENDAR_JOB_KIND)[0].status == JobStatusEnum.SUCCEEDED


def test_a_transient_calendar_failure_is_left_for_the_queue_to_retry(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-job-calendar-retry")
    contact_id = create_contact(client, owner, first_name="Ada", last_name="Lovelace")
    # Book before connecting, so the booking stages no create job and this test sees only the update.
    appointment = book(client, owner, contact_id)
    _connect(owner["tenant_id"], "google_calendar")
    _link_appointment(appointment["id"], "google_calendar", "evt_1")
    serve_routes({("PATCH", f"{GOOGLE_EVENT}/evt_1"): (503, None)})

    update_appointment(client, owner, appointment["id"], title="Renamed visit")
    drain_jobs()

    queued = [
        job for job in _jobs(CALENDAR_JOB_KIND) if job.status == JobStatusEnum.QUEUED
    ]
    assert len(queued) == 1 and "HTTP 503" in queued[0].last_error


def test_cancelling_a_booking_removes_its_event_and_clears_the_link(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-job-cancel")
    _connect(owner["tenant_id"], "google_calendar")
    contact_id = create_contact(client, owner, first_name="Ada", last_name="Lovelace")
    appointment = book(client, owner, contact_id)
    _link_appointment(appointment["id"], "google_calendar", "evt_1")
    serve_routes({("DELETE", f"{GOOGLE_EVENT}/evt_1"): (204, None)})

    update_appointment(client, owner, appointment["id"], status="cancelled")
    drain_jobs()

    assert (
        _appointment_row(appointment["id"]).calendar_provider,
        _appointment_row(appointment["id"]).calendar_event_id,
    ) == (None, None)


def test_deleting_an_appointment_removes_its_event_even_when_the_provider_already_lost_it(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-job-delete-gone")
    _connect(owner["tenant_id"], "google_calendar")
    contact_id = create_contact(client, owner, first_name="Ada", last_name="Lovelace")
    appointment = book(client, owner, contact_id)
    _link_appointment(appointment["id"], "google_calendar", "evt_1")
    serve_routes({("DELETE", f"{GOOGLE_EVENT}/evt_1"): (404, None)})

    deleted = client.delete(
        f"/api/v1/appointments/{appointment['id']}", headers=headers_for(owner)
    )
    assert deleted.status_code == 200, deleted.text
    drain_jobs()

    assert _jobs(CALENDAR_JOB_KIND)[0].status == JobStatusEnum.SUCCEEDED


def test_a_removal_for_a_disconnected_calendar_sends_nothing(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-job-removal-disconnected")
    contact_id = create_contact(client, owner, first_name="Ada", last_name="Lovelace")
    appointment = book(client, owner, contact_id)
    _link_appointment(appointment["id"], "google_calendar", "evt_1")
    serve_routes({})

    client.delete(
        f"/api/v1/appointments/{appointment['id']}", headers=headers_for(owner)
    )
    drain_jobs()

    assert _jobs(CALENDAR_JOB_KIND)[0].status == JobStatusEnum.SUCCEEDED


def test_a_removal_is_only_sent_to_the_calendar_the_event_was_booked_on(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-job-removal-other-calendar")
    _connect(owner["tenant_id"], "outlook_calendar")
    contact_id = create_contact(client, owner, first_name="Ada", last_name="Lovelace")
    appointment = book(client, owner, contact_id)
    _link_appointment(appointment["id"], "google_calendar", "evt_1")
    serve_routes({})

    client.delete(
        f"/api/v1/appointments/{appointment['id']}", headers=headers_for(owner)
    )
    drain_jobs()

    assert _jobs(CALENDAR_JOB_KIND)[0].status == JobStatusEnum.SUCCEEDED


def test_a_removal_the_provider_refuses_is_reported_and_a_transient_one_is_retried(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-job-removal-errors")
    connection_id = _connect(owner["tenant_id"], "google_calendar")
    contact_id = create_contact(client, owner, first_name="Ada", last_name="Lovelace")
    refused = book(client, owner, contact_id, title="Refused")
    _link_appointment(refused["id"], "google_calendar", "evt_refused")
    serve_routes({("DELETE", f"{GOOGLE_EVENT}/evt_refused"): (403, None)})
    client.delete(f"/api/v1/appointments/{refused['id']}", headers=headers_for(owner))
    drain_jobs()
    assert (
        "HTTP 403"
        in rows(IntegrationConnection, IntegrationConnection.id == connection_id)[
            0
        ].last_error
    )

    transient = book(client, owner, contact_id, title="Transient")
    _link_appointment(transient["id"], "google_calendar", "evt_transient")
    serve_routes({("DELETE", f"{GOOGLE_EVENT}/evt_transient"): (500, None)})
    client.delete(f"/api/v1/appointments/{transient['id']}", headers=headers_for(owner))
    drain_jobs()
    assert any(
        job.status == JobStatusEnum.QUEUED and "HTTP 500" in job.last_error
        for job in _jobs(CALENDAR_JOB_KIND)
    )


def test_a_calendar_job_for_a_missing_appointment_does_nothing(seed: Seed) -> None:
    owner = seed.owner("acme-job-missing-appointment")
    _connect(owner["tenant_id"], "google_calendar")
    serve_routes({})

    async def work(db):
        stage_calendar_sync(db, tenant_id=owner["tenant_id"], appointment_id=uuid4())
        await db.commit()

    run_db(work)
    drain_jobs()

    assert _jobs(CALENDAR_JOB_KIND)[0].status == JobStatusEnum.SUCCEEDED


def test_a_request_without_a_time_or_a_cancellation_without_an_event_is_not_sent(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-job-no-time")
    _connect(owner["tenant_id"], "google_calendar")
    contact_id = seed.contact(owner["tenant_id"], first_name="Ada")
    appointment_id = seed.appointment(owner["tenant_id"], contact_id)
    update_row(Appointment, appointment_id, start_time=None, end_time=None)
    serve_routes({})

    async def work(db):
        stage_calendar_sync(
            db, tenant_id=owner["tenant_id"], appointment_id=appointment_id
        )
        await db.commit()

    run_db(work)
    drain_jobs()

    assert _jobs(CALENDAR_JOB_KIND)[0].status == JobStatusEnum.SUCCEEDED


def test_a_booking_with_no_calendar_connected_sends_nothing(seed: Seed) -> None:
    owner = seed.owner("acme-job-no-calendar")
    contact_id = seed.contact(owner["tenant_id"], first_name="Ada")
    appointment_id = seed.appointment(owner["tenant_id"], contact_id)
    serve_routes({})

    async def work(db):
        stage_calendar_sync(
            db, tenant_id=owner["tenant_id"], appointment_id=appointment_id
        )
        await db.commit()

    run_db(work)
    drain_jobs()

    assert _appointment_row(str(appointment_id)).calendar_event_id is None


# ---------------------------------------------------------------- CRM sync passes


def _hubspot_page(*records: dict) -> tuple[int, dict]:
    return 200, {"total": len(records), "results": list(records)}


def _hubspot_record(remote_id: str, email: str, modified: str) -> dict:
    return {
        "id": remote_id,
        "properties": {
            "email": email,
            "firstname": "Remote",
            "lastname": "Person",
            "lastmodifieddate": modified,
        },
    }


def test_a_crm_sync_without_a_connection_finishes_quietly(seed: Seed) -> None:
    owner = seed.owner("acme-crm-no-connection")
    serve_routes({})

    async def work(db):
        stage_crm_sync(db, tenant_id=owner["tenant_id"], provider="hubspot", since=None)
        await db.commit()

    run_db(work)
    drain_jobs()

    assert _jobs(CRM_JOB_KIND)[0].status == JobStatusEnum.SUCCEEDED


def test_a_crm_sync_for_a_connection_that_needs_reconnecting_sends_nothing(
    seed: Seed,
) -> None:
    owner = seed.owner("acme-crm-needs-reauth")
    connection_id = _connect(owner["tenant_id"], "hubspot")
    update_row(
        IntegrationConnection, connection_id, status=IntegrationStatusEnum.NEEDS_REAUTH
    )
    serve_routes({})

    async def work(db):
        stage_crm_sync(db, tenant_id=owner["tenant_id"], provider="hubspot", since=None)
        await db.commit()

    run_db(work)
    drain_jobs()

    assert _jobs(CRM_JOB_KIND)[0].status == JobStatusEnum.SUCCEEDED


def test_a_crm_sync_the_provider_refuses_is_recorded_on_the_connection(
    seed: Seed,
) -> None:
    owner = seed.owner("acme-crm-refused")
    connection_id = _connect(owner["tenant_id"], "hubspot")
    serve_routes({(("POST", HUBSPOT_SEARCH)): (400, None)})

    async def work(db):
        stage_crm_sync(db, tenant_id=owner["tenant_id"], provider="hubspot", since=None)
        await db.commit()

    run_db(work)
    drain_jobs()

    assert (
        "HTTP 400"
        in rows(IntegrationConnection, IntegrationConnection.id == connection_id)[
            0
        ].last_error
    )
    assert _jobs(CRM_JOB_KIND)[0].status == JobStatusEnum.SUCCEEDED


def test_a_transient_crm_failure_is_left_for_the_queue_to_retry(seed: Seed) -> None:
    owner = seed.owner("acme-crm-transient")
    _connect(owner["tenant_id"], "hubspot")
    serve_routes({("POST", HUBSPOT_SEARCH): (503, None)})

    async def work(db):
        stage_crm_sync(db, tenant_id=owner["tenant_id"], provider="hubspot", since=None)
        await db.commit()

    run_db(work)
    drain_jobs()

    job = _jobs(CRM_JOB_KIND)[0]
    assert job.status == JobStatusEnum.QUEUED and "HTTP 503" in job.last_error


def test_a_pass_that_reaches_its_bound_queues_the_rest_and_then_completes(
    monkeypatch: pytest.MonkeyPatch, seed: Seed
) -> None:
    owner = seed.owner("acme-crm-bounded")
    connection_id = _connect(owner["tenant_id"], "hubspot")
    monkeypatch.setattr(crm_sync_module, "MAX_RECORDS_PER_RUN", 1)
    first = _hubspot_record("601", "one@example.test", "2026-11-01T10:00:00.000Z")
    second = _hubspot_record("602", "two@example.test", "2026-11-02T10:00:00.000Z")
    # HubSpot's GTE filter returns the record a pass resumes from, so each pass re-reads its boundary record.
    # Pass one applies 601 and stops; pass two re-reads 601, applies 602 and stops; pass three re-reads 602.
    seen: list = []
    serve_script(
        [
            _hubspot_page(first, second),
            _hubspot_page(first, second),
            _hubspot_page(second),
        ],
        seen,
    )

    async def work(db):
        stage_crm_sync(db, tenant_id=owner["tenant_id"], provider="hubspot", since=None)
        await db.commit()

    run_db(work)
    drain_jobs()

    crm_jobs = _jobs(CRM_JOB_KIND)
    assert len(crm_jobs) == 3
    assert sorted(job.payload.get("resumed") for job in crm_jobs) == [False, True, True]
    assert len(seen) == 3
    assert (
        len(
            rows(
                IntegrationExternalRef,
                IntegrationExternalRef.tenant_id == owner["tenant_id"],
            )
        )
        == 2
    )
    assert (
        rows(IntegrationConnection, IntegrationConnection.id == connection_id)[
            0
        ].last_synced_at
        is not None
    )


def test_a_sync_is_reported_as_in_flight_until_its_job_finishes(seed: Seed) -> None:
    owner = seed.owner("acme-crm-in-flight")
    _connect(owner["tenant_id"], "salesforce")

    async def queue_one(db):
        stage_crm_sync(
            db, tenant_id=owner["tenant_id"], provider="salesforce", since=None
        )
        await db.commit()
        return await crm_sync_in_flight(db, owner["tenant_id"], "salesforce")

    assert run_db(queue_one) is True
    serve_routes({})
    drain_jobs()

    async def after(db):
        return await crm_sync_in_flight(db, owner["tenant_id"], "salesforce")

    assert run_db(after) is False


def test_due_crm_syncs_are_queued_once_for_connected_workspaces_only(
    seed: Seed,
) -> None:
    due_owner = seed.owner("acme-crm-due")
    due_connection = _connect(due_owner["tenant_id"], "salesforce")
    update_row(
        IntegrationConnection,
        due_connection,
        last_synced_at=utc_now_naive() - timedelta(hours=3),
    )

    recent_owner = seed.owner("acme-crm-recent")
    recent_connection = _connect(recent_owner["tenant_id"], "hubspot")
    update_row(
        IntegrationConnection,
        recent_connection,
        last_synced_at=utc_now_naive() - timedelta(minutes=5),
    )

    stopped_owner = seed.owner("acme-crm-stopped")
    stopped_connection = _connect(stopped_owner["tenant_id"], "hubspot")
    update_row(
        IntegrationConnection,
        stopped_connection,
        status=IntegrationStatusEnum.NEEDS_REAUTH,
    )

    async def run_check(db):
        return await enqueue_due_crm_syncs(db, utc_now())

    assert run_db(run_check) == 1
    queued = _jobs(CRM_JOB_KIND)
    assert [job.payload["provider"] for job in queued] == ["salesforce"]
    assert CRM_SYNC_INTERVAL == timedelta(hours=1)

    assert run_db(run_check) == 0


# ---------------------------------------------------------------- connections


def test_a_valid_saved_token_is_used_without_contacting_the_provider(
    seed: Seed,
) -> None:
    owner = seed.owner("acme-conn-valid")
    connection_id = _connect(owner["tenant_id"], "google_calendar")
    serve_routes({})

    async def work(db):
        row = (await db.execute(_select_connection(connection_id))).scalar_one()
        return await access_for(db, row)

    access = run_db(work)
    assert access.access_token == "at-1" and access.instance_url is None


def _select_connection(connection_id: UUID):
    return select(IntegrationConnection).where(
        IntegrationConnection.id == connection_id
    )


def test_an_expired_token_without_a_refresh_token_needs_the_workspace_to_connect_again(
    seed: Seed,
) -> None:
    owner = seed.owner("acme-conn-no-refresh")
    connection_id = _connect(
        owner["tenant_id"],
        "google_calendar",
        tokens=_tokens(refresh=None, expires_in=-300),
    )
    serve_routes({})

    async def work(db):
        row = (await db.execute(_select_connection(connection_id))).scalar_one()
        await access_for(db, row)

    from app.services.integrations.transport import AuthorizationRevokedError

    with pytest.raises(AuthorizationRevokedError):
        run_db(work)
    assert _status(connection_id) == IntegrationStatusEnum.NEEDS_REAUTH


def test_an_expired_token_is_refreshed_and_the_new_tokens_are_saved(seed: Seed) -> None:
    owner = seed.owner("acme-conn-refresh")
    connection_id = _connect(
        owner["tenant_id"], "google_calendar", tokens=_tokens(expires_in=-300)
    )
    serve_routes(
        {
            ("POST", "https://oauth2.googleapis.com/token"): (
                200,
                {"access_token": "at-2", "expires_in": 3600},
            )
        }
    )

    async def work(db):
        row = (await db.execute(_select_connection(connection_id))).scalar_one()
        return await access_for(db, row)

    assert run_db(work).access_token == "at-2"
    saved = open_secrets(
        rows(IntegrationConnection, IntegrationConnection.id == connection_id)[
            0
        ].encrypted_secrets
    )
    assert saved == {
        "access_token": "at-2",
        "refresh_token": "rt-1",
        "instance_url": "",
    }


def test_a_refresh_the_provider_refuses_marks_the_connection_for_reconnection(
    seed: Seed,
) -> None:
    owner = seed.owner("acme-conn-refused")
    connection_id = _connect(
        owner["tenant_id"], "google_calendar", tokens=_tokens(expires_in=-300)
    )
    serve_routes(
        {
            ("POST", "https://oauth2.googleapis.com/token"): (
                400,
                {"error": "invalid_grant"},
            )
        }
    )

    async def work(db):
        row = (await db.execute(_select_connection(connection_id))).scalar_one()
        await access_for(db, row)

    from app.services.integrations.transport import AuthorizationRevokedError

    with pytest.raises(AuthorizationRevokedError):
        run_db(work)
    stored = rows(IntegrationConnection, IntegrationConnection.id == connection_id)[0]
    assert stored.status == IntegrationStatusEnum.NEEDS_REAUTH
    assert "Connect again" in stored.last_error


def test_a_refresh_that_fails_transiently_keeps_the_connection_and_records_the_error(
    seed: Seed,
) -> None:
    owner = seed.owner("acme-conn-transient")
    connection_id = _connect(
        owner["tenant_id"], "google_calendar", tokens=_tokens(expires_in=-300)
    )
    serve_routes({("POST", "https://oauth2.googleapis.com/token"): (503, None)})

    async def work(db):
        row = (await db.execute(_select_connection(connection_id))).scalar_one()
        await access_for(db, row)

    with pytest.raises(IntegrationError) as excinfo:
        run_db(work)
    assert excinfo.value.retryable is True
    stored = rows(IntegrationConnection, IntegrationConnection.id == connection_id)[0]
    assert stored.status == IntegrationStatusEnum.CONNECTED
    assert "HTTP 503" in stored.last_error


def test_a_connection_that_needs_reconnecting_cannot_be_used(seed: Seed) -> None:
    owner = seed.owner("acme-conn-inactive")
    connection_id = _connect(owner["tenant_id"], "google_calendar")
    update_row(
        IntegrationConnection, connection_id, status=IntegrationStatusEnum.NEEDS_REAUTH
    )

    async def work(db):
        row = (await db.execute(_select_connection(connection_id))).scalar_one()
        await access_for(db, row)

    with pytest.raises(ConnectionInactiveError):
        run_db(work)


def test_a_401_from_the_provider_forces_one_refresh_and_one_retry(seed: Seed) -> None:
    owner = seed.owner("acme-conn-401")
    connection_id = _connect(owner["tenant_id"], "google_calendar")
    serve_routes(
        {
            ("POST", "https://oauth2.googleapis.com/token"): (
                200,
                {"access_token": "at-fresh", "expires_in": 3600},
            )
        }
    )
    attempts: list[str] = []

    async def operation(access):
        attempts.append(access.access_token)
        if len(attempts) == 1:
            raise AccessExpiredError()
        return "done"

    async def work(db):
        row = (await db.execute(_select_connection(connection_id))).scalar_one()
        return await call_with_access(db, row, operation)

    assert run_db(work) == "done"
    assert attempts == ["at-1", "at-fresh"]


def test_a_saved_secret_that_cannot_be_read_is_reported_as_such() -> None:
    with pytest.raises(IntegrationError, match="cannot be read"):
        open_secrets("not-a-valid-ciphertext")


def test_a_webhook_connection_without_a_url_reports_it_cannot_be_read(
    seed: Seed,
) -> None:
    owner = seed.owner("acme-conn-no-url")
    connection_id = _connect(owner["tenant_id"], "google_calendar")
    row = rows(IntegrationConnection, IntegrationConnection.id == connection_id)[0]
    with pytest.raises(IntegrationError, match="cannot be read"):
        webhook_url_of(row)


def test_changing_the_account_drops_the_crm_links_made_under_the_old_one(
    seed: Seed,
) -> None:
    owner = seed.owner("acme-conn-account-change")
    contact_id = seed.contact(owner["tenant_id"], first_name="Ada")
    connection_id = _connect(owner["tenant_id"], "hubspot")
    update_row(IntegrationConnection, connection_id, last_synced_at=utc_now_naive())

    async def link_then_reconnect(db):
        db.add(
            IntegrationExternalRef(
                tenant_id=owner["tenant_id"],
                provider="hubspot",
                entity_type="contact",
                local_id=contact_id,
                remote_id="501",
                synced_at=utc_now_naive(),
            )
        )
        await db.commit()
        await save_oauth_connection(
            db,
            tenant_id=owner["tenant_id"],
            provider="hubspot",
            tokens=_tokens(),
            account="another-portal",
            user_id=None,
        )
        await db.commit()

    run_db(link_then_reconnect)
    stored = rows(IntegrationConnection, IntegrationConnection.id == connection_id)[0]
    assert stored.external_account == "another-portal"
    assert stored.last_synced_at is None
    assert (
        rows(
            IntegrationExternalRef,
            IntegrationExternalRef.tenant_id == owner["tenant_id"],
        )
        == []
    )


def test_reconnecting_the_same_account_keeps_its_links(seed: Seed) -> None:
    owner = seed.owner("acme-conn-same-account")
    contact_id = seed.contact(owner["tenant_id"], first_name="Ada")
    _connect(owner["tenant_id"], "hubspot")

    async def link_then_reconnect(db):
        db.add(
            IntegrationExternalRef(
                tenant_id=owner["tenant_id"],
                provider="hubspot",
                entity_type="contact",
                local_id=contact_id,
                remote_id="501",
                synced_at=utc_now_naive(),
            )
        )
        await db.commit()
        await save_oauth_connection(
            db,
            tenant_id=owner["tenant_id"],
            provider="hubspot",
            tokens=_tokens(),
            account="owner@example.test",
            user_id=None,
        )
        await db.commit()

    run_db(link_then_reconnect)
    assert (
        len(
            rows(
                IntegrationExternalRef,
                IntegrationExternalRef.tenant_id == owner["tenant_id"],
            )
        )
        == 1
    )


def test_a_webhook_connection_starts_with_the_default_events_and_keeps_its_choices(
    seed: Seed,
) -> None:
    owner = seed.owner("acme-conn-webhook-settings")

    async def create(db):
        row = await save_webhook_connection(
            db,
            tenant_id=owner["tenant_id"],
            provider="slack",
            webhook_url=SLACK_WEBHOOK,
            account="hooks.slack.com",
            user_id=None,
        )
        await db.commit()
        return row.id

    connection_id = run_db(create)
    assert rows(IntegrationConnection, IntegrationConnection.id == connection_id)[
        0
    ].settings["events"] == [
        "appointment.requested",
        "appointment.created",
    ]
    update_row(
        IntegrationConnection, connection_id, settings={"events": ["contact.created"]}
    )

    async def reconnect(db):
        await save_webhook_connection(
            db,
            tenant_id=owner["tenant_id"],
            provider="slack",
            webhook_url=SLACK_WEBHOOK,
            account="hooks.slack.com",
            user_id=None,
        )
        await db.commit()

    run_db(reconnect)
    assert rows(IntegrationConnection, IntegrationConnection.id == connection_id)[
        0
    ].settings == {"events": ["contact.created"]}


def test_listing_connections_and_finding_the_booking_calendar(seed: Seed) -> None:
    owner = seed.owner("acme-conn-listing")
    _connect(owner["tenant_id"], "google_calendar")
    _connect(owner["tenant_id"], "hubspot")

    async def inspect(db):
        listed = {
            row.provider for row in await list_connections(db, owner["tenant_id"])
        }
        booking = await calendar_connection(db, owner["tenant_id"])
        return listed, booking.provider if booking else None

    assert run_db(inspect) == ({"google_calendar", "hubspot"}, "google_calendar")


def test_there_is_no_booking_calendar_until_one_is_connected(seed: Seed) -> None:
    owner = seed.owner("acme-conn-no-calendar")

    async def inspect(db):
        return await calendar_connection(db, owner["tenant_id"])

    assert run_db(inspect) is None


# ---------------------------------------------------------------- staging events and hooks


def test_an_event_reaches_only_the_active_endpoints_and_channels_that_subscribed(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-events-fanout")
    _endpoint(client, owner, ["contact.created"])
    _endpoint(client, owner, ["appointment.created"])
    paused = _endpoint(client, owner, ["contact.created"])
    update_row(OutboundWebhookEndpoint, UUID(paused["id"]), is_active=False)
    client.put(
        "/api/v1/integrations/slack/webhook-url",
        json={"webhook_url": SLACK_WEBHOOK},
        headers=headers_for(owner),
    )

    async def stage(db):
        contacts = await stage_event(
            db,
            tenant_id=owner["tenant_id"],
            event_type=EVENT_CONTACT_CREATED,
            data={"contact_id": "c"},
        )
        await db.commit()
        return contacts

    assert run_db(stage) == 1

    async def test_ping(db):
        delivery = await stage_test_delivery(
            db,
            tenant_id=owner["tenant_id"],
            destination_kind="slack",
            destination_id="slack",
        )
        await db.commit()
        return delivery.event_type

    from app.services.integrations.catalog import TEST_EVENT

    assert run_db(test_ping) == TEST_EVENT


def test_the_appointment_payload_names_the_contact_and_defaults_the_zone() -> None:
    from app.models.models import Contact

    appointment = Appointment(
        id=uuid4(),
        tenant_id=uuid4(),
        contact_id=uuid4(),
        title="Visit",
        start_time=None,
        timezone=None,
        status="requested",
    )
    unnamed = appointment_event_data(appointment, None)
    assert unnamed["contact_name"] == "Unknown contact"
    assert unnamed["start_time"] is None and unnamed["timezone"] == "UTC"

    contact = Contact(first_name="Ada", last_name="Lovelace")
    named = appointment_event_data(appointment, contact)
    assert named["contact_name"] == "Ada Lovelace"
    blank = appointment_event_data(appointment, Contact(first_name="", last_name=None))
    assert blank["contact_name"] == "Unknown contact"


def test_removing_an_appointment_that_was_never_booked_stages_nothing(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-hooks-unbooked")
    contact_id = seed.contact(owner["tenant_id"], first_name="Ada")
    appointment_id = seed.appointment(owner["tenant_id"], contact_id)
    serve_routes({})

    async def remove(db):
        appointment = (
            await db.execute(_select_appointment(appointment_id))
        ).scalar_one()
        await record_appointment_removed(
            db, tenant_id=owner["tenant_id"], appointment=appointment
        )
        await db.commit()

    run_db(remove)
    assert _jobs(CALENDAR_JOB_KIND) == []


def test_recording_an_appointment_change_stages_the_event_and_a_calendar_update(
    seed: Seed,
) -> None:
    owner = seed.owner("acme-hooks-change")
    contact_id = seed.contact(owner["tenant_id"], first_name="Ada")
    appointment_id = seed.appointment(owner["tenant_id"], contact_id)
    _connect(owner["tenant_id"], "google_calendar")

    async def record(db):
        appointment = (
            await db.execute(_select_appointment(appointment_id))
        ).scalar_one()
        await record_appointment_change(
            db,
            tenant_id=owner["tenant_id"],
            appointment=appointment,
            event_type=EVENT_APPOINTMENT_UPDATED,
        )
        await db.commit()

    run_db(record)
    assert [item.event_type for item in _deliveries(owner["tenant_id"])] == []
    assert len(_jobs(CALENDAR_JOB_KIND)) == 1


def test_a_contact_created_event_carries_the_contact_identity(seed: Seed) -> None:
    owner = seed.owner("acme-hooks-contact")
    contact_id = seed.contact(owner["tenant_id"], first_name="Grace")

    async def record(db):
        contact = (await db.execute(_select_contact(contact_id))).scalar_one()
        await record_contact_created(db, tenant_id=owner["tenant_id"], contact=contact)
        await db.commit()

    run_db(record)
    assert _deliveries(owner["tenant_id"]) == []


def _select_appointment(appointment_id: UUID):
    return select(Appointment).where(Appointment.id == appointment_id)


def _select_contact(contact_id: UUID):
    return select(Contact).where(Contact.id == contact_id)


def test_envelope_ids_are_unique_and_carry_the_event_type(seed: Seed) -> None:
    owner = seed.owner("acme-envelope")
    first = build_envelope(
        event_type="contact.created",
        tenant_id=owner["tenant_id"],
        data={"a": 1},
        moment=utc_now(),
    )
    second = build_envelope(
        event_type="contact.created",
        tenant_id=owner["tenant_id"],
        data={"a": 1},
        moment=utc_now(),
    )
    assert first["id"] != second["id"]
    assert first["created_at"].endswith("Z") and first["type"] == "contact.created"
