from datetime import timedelta

from fastapi.testclient import TestClient

from app.models.models import Call
from tests.support import Seed, update_row, utc_now_naive


def test_overview_summarises_calls_bookings_and_qualified_leads(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-analytics-overview")
    tenant_id = owner["tenant_id"]
    headers = Seed.headers(owner["access_token"])
    seed.call(tenant_id, status="completed")
    seed.call(tenant_id, status="completed")
    seed.call(tenant_id, status="missed")
    seed.call(tenant_id, status="transferred")
    contact_id = seed.contact(tenant_id)
    seed.appointment(tenant_id, contact_id)
    client.put(f"/api/v1/contacts/{contact_id}", json={"lead_status": "qualified"}, headers=headers)

    body = client.get("/api/v1/analytics/overview", headers=headers).json()

    assert body["total_calls"] == 4
    assert body["answered_calls"] == 2
    assert body["missed_calls"] == 1
    assert body["answer_rate"] == 50.0
    assert body["appointments_booked"] == 1
    assert body["qualified_leads"] == 1
    assert body["conversion_rate"] == 25.0
    assert body["period_days"] == 30


def test_overview_reports_zero_rates_when_there_is_no_activity(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-analytics-empty")

    body = client.get("/api/v1/analytics/overview", headers=Seed.headers(owner["access_token"])).json()

    assert body["total_calls"] == 0
    assert body["answer_rate"] == 0
    assert body["conversion_rate"] == 0


def test_overview_window_excludes_calls_older_than_the_period(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-analytics-window")
    seed.call(owner["tenant_id"], started_at=utc_now_naive() - timedelta(days=45))
    headers = Seed.headers(owner["access_token"])

    thirty_days = client.get("/api/v1/analytics/overview", params={"days": 30}, headers=headers).json()
    sixty_days = client.get("/api/v1/analytics/overview", params={"days": 60}, headers=headers).json()

    assert thirty_days["total_calls"] == 0
    assert sixty_days["total_calls"] == 1


def test_overview_rejects_windows_outside_one_to_365_days(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-analytics-bounds")
    headers = Seed.headers(owner["access_token"])

    too_short = client.get("/api/v1/analytics/overview", params={"days": 0}, headers=headers)
    too_long = client.get("/api/v1/analytics/overview", params={"days": 366}, headers=headers)

    assert too_short.status_code == 422
    assert too_long.status_code == 422


def test_call_analytics_groups_calls_by_day(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-analytics-days")
    tenant_id = owner["tenant_id"]
    today = utc_now_naive()
    earlier = today - timedelta(days=3)
    seed.call(tenant_id, status="completed", started_at=today)
    seed.call(tenant_id, status="completed", started_at=today)
    seed.call(tenant_id, status="missed", started_at=today)
    seed.call(tenant_id, status="transferred", started_at=earlier)

    body = client.get(
        "/api/v1/analytics/calls", params={"days": 7}, headers=Seed.headers(owner["access_token"])
    ).json()

    assert body["period_days"] == 7
    assert body["by_date"][today.date().isoformat()] == {
        "total": 3,
        "answered": 2,
        "missed": 1,
        "average_duration": 0,
    }
    assert body["by_date"][earlier.date().isoformat()] == {
        "total": 1,
        "answered": 0,
        "missed": 0,
        "average_duration": 0,
    }


def test_call_analytics_excludes_days_outside_the_window(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-analytics-days-window")
    seed.call(owner["tenant_id"], started_at=utc_now_naive() - timedelta(days=5))

    body = client.get(
        "/api/v1/analytics/calls", params={"days": 2}, headers=Seed.headers(owner["access_token"])
    ).json()

    assert body["by_date"] == {}


def test_sentiment_counts_scored_and_unscored_calls_within_the_window(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-analytics-sentiment")
    tenant_id = owner["tenant_id"]
    headers = Seed.headers(owner["access_token"])
    positive_id = seed.call(tenant_id)
    seed.call(tenant_id)  # no sentiment recorded yet
    negative_id = seed.call(tenant_id)
    odd_id = seed.call(tenant_id)
    seed.call(tenant_id, started_at=utc_now_naive() - timedelta(days=45))
    update_row(Call, positive_id, sentiment="Positive")
    update_row(Call, negative_id, sentiment="negative")
    update_row(Call, odd_id, sentiment="sarcastic")

    body = client.get("/api/v1/analytics/sentiment", headers=headers).json()

    assert body["period_days"] == 30
    assert body["total_calls"] == 4
    assert body["counts"] == {"positive": 1, "neutral": 0, "negative": 1, "unscored": 2}
    assert body["positive_share"] == 50.0


def test_sentiment_reports_zero_share_when_nothing_is_scored(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-analytics-sentiment-none")

    body = client.get("/api/v1/analytics/sentiment", params={"days": 7}, headers=Seed.headers(owner["access_token"])).json()

    assert body == {
        "period_days": 7,
        "total_calls": 0,
        "counts": {"positive": 0, "neutral": 0, "negative": 0, "unscored": 0},
        "positive_share": 0,
    }


def test_sentiment_rejects_windows_outside_one_to_365_days(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-analytics-sentiment-window")
    headers = Seed.headers(owner["access_token"])

    assert client.get("/api/v1/analytics/sentiment", params={"days": 0}, headers=headers).status_code == 422
    assert client.get("/api/v1/analytics/sentiment", params={"days": 366}, headers=headers).status_code == 422
