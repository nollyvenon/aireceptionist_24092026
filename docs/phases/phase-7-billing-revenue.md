# Phase 7: Billing and revenue

Branch: `claude/phase-7-billing-revenue-f61729` (cut from `feature/phase-1-voice-receptionist` at `9e5370a`).
Migration: `010` revises `009`. Scope is backend API, web billing page, and mobile billing summary.

## Goal

VoiceDesk AI bills each workspace (tenant) for its subscription. The platform's own Stripe account
takes the payment. This phase adds:

- Plans with feature and usage limits (calls per month, call minutes per month, seats).
- Usage metering computed from the source tables for the current billing period.
- Limits enforced on the API: outbound call creation, inbound call answering, team invitations,
  and the outbound-calls feature.
- Stripe Checkout for a first paid subscription, plan changes on an existing subscription with
  proration, scheduled cancellation, the Stripe billing portal, and invoices mirrored from Stripe.
- A Stripe webhook that verifies `Stripe-Signature` and is idempotent per event id, with ordered
  state application.
- A web billing page and a mobile billing summary.

## Decisions

1. **Platform Stripe account, not the workspace connection.** Subscriptions use `STRIPE_SECRET_KEY`,
   `STRIPE_PUBLISHABLE_KEY` and `STRIPE_WEBHOOK_SECRET` from the environment, with price ids from
   `STRIPE_PRICE_PROFESSIONAL|BUSINESS|ENTERPRISE`. The workspace Stripe connection under
   Settings > Providers is unchanged. Confirmed by the user on 2026-12-05. The root `.env.example`
   (line 3) still says Stripe keys are entered under Settings > Providers; see Known gaps.
2. **Starter is free and has no Stripe price.** A tenant with no subscription is on starter.
   Paid plans require Stripe Checkout. Moving to starter cancels the Stripe subscription at period
   end.
3. **Metering is derived, not duplicated.** Calls and minutes come from `calls`
   (`duration_seconds`), SMS from `messages` (outbound, channel `sms`), storage from
   `knowledge_base_docs` (`octet_length(content)`), seats from active users plus pending
   invitations. Nothing is cached, so nothing drifts.
4. **Idempotent webhooks.** `billing_webhook_events` has a unique `stripe_event_id`. The insert and
   the state change share one transaction, so a failed handler rolls back and Stripe retries.
   Subscription events carry their Stripe `created` time; an older event never overwrites newer
   state (`subscriptions.stripe_event_at`).

## Plan catalogue (code, `app/services/billing/plans.py`)

| plan         | USD / month | calls / month | minutes / month | seats     | features |
|--------------|-------------|---------------|-----------------|-----------|----------|
| starter      | 0 (free)    | 500           | 1,500           | 3         | none (inbound calls always included) |
| professional | 149         | 3,000         | 12,000          | 10        | outbound_calls, call_recording, knowledge_base |
| business     | 499         | 15,000        | 60,000          | 50        | all five |
| enterprise   | 1,999       | unlimited     | unlimited       | unlimited | all five |

Feature keys: `outbound_calls`, `call_recording`, `knowledge_base`, `messaging`, `crm`.

## Existing behaviour that changes (and why)

- `POST /api/v1/billing/upgrade` used to set `tenant.plan` with no payment. That was a billing
  bypass. It now changes an existing Stripe subscription with proration. With no subscription it
  returns 409 and points to `POST /billing/checkout`. Downgrade to starter schedules cancellation.
- `GET /billing/usage`: `calls_limit` came from a hard-coded 5000 and `sms_sent`, `storage_gb`
  were hard-coded zeros. Limits now come from the plan, and usage is measured. Response keys are
  kept, and keys are added.
- `POST /billing/cancel` cancels at period end on Stripe when a Stripe subscription exists. A local
  subscription without a Stripe id is still cancelled immediately, as before.

## Files

Backend (new):
- `backend/app/services/billing/__init__.py`
- `backend/app/services/billing/plans.py`: catalogue, limits, feature checks, price-id mapping.
- `backend/app/services/billing/usage.py`: period window and metering queries.
- `backend/app/services/billing/enforcement.py`: `assert_call_capacity`, `assert_seat_available`,
  `assert_feature`, `PlanLimitExceeded`.
- `backend/app/services/billing/stripe_gateway.py`: httpx client for the Stripe REST API, pinned
  `Stripe-Version`, idempotency keys, injectable transport.
- `backend/app/services/billing/webhooks.py`: signature verification (`t=`, `v1=`, 300 s
  tolerance), idempotent dispatch, ordered subscription and invoice sync.
- `backend/app/services/billing/service.py`: checkout, plan change, cancel, portal, invoice list.
- `backend/app/services/billing/sync.py`: applies Stripe subscription and invoice objects to local rows.
- `backend/app/services/billing/columns.py`: `assign()`, the typed write helper for ORM columns.
- `backend/migrations/versions/010_billing_revenue.py`
- `backend/tests/billing_fakes.py`: a fake Stripe REST API served through `httpx.MockTransport`.
- `backend/tests/telephony_signing.py`: Twilio request signing helper for the inbound-call tests.
- `backend/tests/test_billing_*.py`, `backend/tests/test_stripe_*.py`

Backend (edited, additive or behaviour-preserving):
- `backend/app/api/v1/billing.py`: extended. Existing routes and response keys are kept.
- `backend/app/models/models.py`: `Subscription` gains columns. `Invoice` and
  `BillingWebhookEvent` are added after the `Subscription` class.
- `backend/app/config.py`: `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_PROFESSIONAL`,
  `STRIPE_PRICE_BUSINESS`, `STRIPE_PRICE_ENTERPRISE`.
- `backend/app/api/v1/calls.py`: quota and feature check in `start_outbound`.
- `backend/app/api/v1/telephony.py`: quota check in `voice_webhook` for inbound calls. Refused
  calls hear the existing not-in-service TwiML.
- `backend/app/api/v1/users.py`: seat check in `invite_member`.
- `backend/.env.example`: Stripe webhook and price variables, documented as placeholders.
- `backend/tests/test_migration_roundtrip.py`: head assertion moves to `010`.

Frontend:
- `frontend/src/app/dashboard/billing/page.tsx` (new), `frontend/src/__tests__/billing-page.test.tsx`
  (new).
- `frontend/src/app/dashboard/layout.tsx`: one nav entry added.
- `frontend/jest.config.js`: one coverage threshold entry added.

Mobile:
- `mobile/lib/features/billing/data/billing_models.dart`, `billing_repository.dart`
- `mobile/lib/features/billing/presentation/screens/billing_summary_screen.dart`
- `mobile/lib/app/config/router.dart`: `/billing` route added.
- `mobile/lib/features/settings/presentation/screens/settings_screen.dart`: "Billing" tile added.
- `mobile/test/features/billing/*`

## Acceptance criteria

1. `GET /api/v1/billing/plans` returns the catalogue with limits, features and whether each plan
   is self-serve. It is available to every authenticated member.
2. `GET /api/v1/billing/usage` returns plan limits and measured values for calls, minutes, seats,
   SMS and storage, with the period window.
3. Outbound call creation over the calls or minutes limit returns 402. Without the
   `outbound_calls` feature it returns 402. An inbound call over the limit is answered with
   not-in-service TwiML and no call row is written.
4. Inviting a member when seats (active members plus pending invitations) are full returns 402.
5. `POST /billing/checkout` (owner) returns a Stripe Checkout URL in test mode. It is refused for
   starter (free), for a plan with no price configured (503), and when a subscription is already
   active (409).
6. `POST /billing/upgrade` (owner) with an active Stripe subscription modifies the item price
   with proration and updates the plan from the Stripe response. Without a subscription it returns
   409.
7. `POST /billing/webhooks/stripe` rejects a missing, malformed, stale or mis-signed request with
   400 before reading the body. It returns 503 when no webhook secret is configured. A valid event
   is applied once. A redelivered event id changes nothing and returns 200 with `duplicate`. A
   stale subscription event changes nothing.
8. Invoices are mirrored from `invoice.*` events and listed by `GET /billing/invoices`.
9. Web: `/dashboard/billing` shows plan, renewal, usage meters, plan choices, invoices, and
   checkout, plan change, cancel and portal actions.
10. Mobile: the billing summary shows plan, usage and renewal, read-only.
11. Gates: backend coverage at least 90% on every changed backend file, zero warnings from ruff,
    black and mypy on changed files. Frontend `next build`, `tsc`, jest coverage on changed files.
    Mobile `flutter analyze` and tests with coverage on changed files.

## Out of scope and dependencies

- Feature gates for `crm`, `messaging` and `knowledge_base` are not enforced on their routers yet.
  Those routers belong to phases 3, 4 and the knowledge-base work. The helper `assert_feature` is
  ready for them.
- SMS and storage limits are measured and shown, not enforced. Enforcement belongs to the
  messaging send path (phase 4) and the knowledge-base upload path.
- A live round trip against Stripe test mode needs the user's `sk_test_` key and price ids. The
  code path is covered by tests against a fake Stripe REST API. The live check is reported as not
  run until keys are supplied.

## Results

Checked on the branch before the commit:

- Billing subset (`tests/test_billing_*.py`, `tests/test_stripe_*.py`, call actions, account
  security, authorization, settings, migrations): 222 passed, 0 failed. Run with
  `COVERAGE_CORE=sysmon`, which gives reliable coverage under `await`.
- Coverage from that run: `columns`, `enforcement`, `plans`, `stripe_gateway`, `sync`, `usage` and
  `webhooks` at 100%; `service.py` at 99%; `api/v1/billing.py` at 99%; `users.py` at 99%.
  `calls.py` and `telephony.py` are exercised by suites outside this subset. The earlier full-run
  figures (99% and 94%) still stand, because this round did not change their logic.
- Earlier full backend run, before the mypy refactor: 961 passed. Two tests failed under machine
  load (asyncpg connection errors) and passed when run alone.
- mypy: zero errors in `app/services/billing` and `app/api/v1/billing.py`. The run reports 440
  errors in other app modules reached through imports, from the legacy `Column[T]` typing, and
  none of them are on a billing path.
- ruff: clean on the billing files and billing tests.
- black: clean on every new billing file. `api/v1/billing.py` and `tests/test_billing_api.py`
  already fail black at HEAD and were left unformatted.
- Frontend and mobile were not changed this round. Their gate results from the earlier round stand.

Known gaps:

- The `auth/login/page.tsx` coverage threshold fails on HEAD and is not part of this change.
- `test_settings` subprocess tests can exceed their timeout under machine load.
- The live Stripe test-mode round trip has not been run; it needs the user's `sk_test_` key and
  price ids.
- The root `.env.example` (line 3) says Stripe keys are entered under Settings > Providers. That
  describes the workspace connection, not the platform account in Decision 1. The platform keys are
  documented in `backend/.env.example`. Which env file the deploy reads for them still needs a
  decision before go-live.
