# Phase 10: Third-party integrations

Branch: `claude/phase-10-integrations-7f3e45` (cut from `feature/phase-1-voice-receptionist` at 9e5370a).
Migration: `010_integrations` (chains off `009`).
Feature flag: `INTEGRATIONS_MODULE_ENABLED` (default off, like the CRM and messaging modules).

## Scope

| Area | Provider | Auth | What it does |
|------|----------|------|--------------|
| Calendar booking | Google Calendar | OAuth 2.0 (authorization code, offline) | Creates, updates and deletes an event for each booked appointment |
| Calendar booking | Outlook Calendar (Microsoft Graph) | OAuth 2.0 (authorization code, offline) | Same as Google |
| Notifications | Slack | Incoming webhook URL | Posts subscribed events to a channel |
| Notifications | Microsoft Teams | Incoming webhook URL (Workflows) | Posts subscribed events to a channel |
| CRM contact sync | Salesforce | OAuth 2.0 (authorization code) | Pushes contacts (upsert by email), pulls contacts changed in Salesforce |
| CRM contact sync | HubSpot | OAuth 2.0 (authorization code) | Same as Salesforce |
| Automation | Outbound webhooks (Zapier-style) | Shared secret per endpoint | Signed HTTPS POSTs for subscribed events, with retries and a delivery log |

Rules that apply throughout:
- Provider tokens and webhook secrets are sealed with the existing `SecretBox` (Fernet, `PROVIDER_ENCRYPTION_KEY`). Only ciphertext is stored.
- Tokens are refreshed before expiry under a row lock. A refresh the provider rejects (`invalid_grant`) marks the connection `needs_reauth`.
- Disconnect revokes the token at the provider where the provider supports revocation, then deletes the local ciphertext. Microsoft has no token revocation endpoint, so the local tokens are deleted and the report says so.
- Only owners and managers (`CONFIG_ROLES`) can read or change integrations.

## Not in this phase (and why)

- **Stripe**: phase 7 owns it. Nothing here touches billing.
- **Email and SMS**: phase 4 owns them. Slack and Teams are chat notifications, not email or SMS. Calendar events do not add attendees, so no invitation email is sent to a contact (that would need phase 4's consent check).
- **Live provider sandboxes**: no sandbox credentials were available. Every provider is tested against recorded contract fixtures in `backend/tests/contracts/`. The fixtures are authored from each provider's published API documentation and are labelled as such in the files. They are not recorded from a live sandbox, so the release status is live-unverified.
- **Automation triggers (phase 5)**: the event bus added here emits `appointment.*` and `contact.created` events. Phase 5 may later consume the same events, but no dependency is created.

## Files

New backend:
- `backend/app/services/integrations/` package: `catalog.py`, `oauth_state.py`, `http.py`, `connections.py`, `oauth_clients.py`, `calendar.py`, `notifications.py`, `crm.py`, `crm_sync.py`, `webhooks.py`, `events.py`, `jobs.py`
- `backend/app/schemas/integrations.py`
- `backend/app/api/v1/integrations.py`
- `backend/migrations/versions/010_integrations.py`
- `backend/tests/test_integrations_*.py`, `backend/tests/contracts/*.json`, `backend/tests/integration_contracts.py`

Shared files, minimal additive edits only:
- `backend/app/models/models.py`: new model classes appended at the end
- `backend/app/config.py`: new settings fields
- `backend/app/services/jobs.py`: new `stage_job` function (no existing function changed)
- `backend/app/api/v1/__init__.py`: one include line
- `backend/app/api/v1/appointments.py`, `backend/app/api/v1/contacts.py`, `backend/app/services/receptionist_flow.py`: one staged-event call each, placed before the existing commit
- `backend/app/worker.py`: import the integration job module and schedule the CRM sync check
- `backend/.env.example`, `.env.example`: new variables documented
- `frontend/src/lib/features.ts`, `frontend/src/app/dashboard/layout.tsx`: one feature key and one nav entry
- `mobile/lib/app/config/router.dart`, `mobile/lib/features/settings/presentation/screens/settings_screen.dart`: one route and one list tile

New web and mobile:
- `frontend/src/lib/integrations.ts`, `frontend/src/app/dashboard/settings/integrations/page.tsx`, `frontend/src/__tests__/integrations-*.test.tsx`
- `mobile/lib/features/integrations/`, `mobile/test/features/integrations/`

## Data model

- `integration_connections`: one row per tenant and provider. Holds `encrypted_secrets` (sealed JSON: tokens, webhook URL, instance URL), `status`, `external_account`, `token_expires_at`, `settings` (notification events), `last_synced_at`, `last_error`. Unique on `(tenant_id, provider)`.
- `integration_external_refs`: maps a local contact to its remote record. Unique on `(tenant_id, provider, entity_type, local_id)`.
- `outbound_webhook_endpoints`: `url_host` (plain, for display), `encrypted_secrets` (sealed URL and signing secret), `events`, `is_active`.
- `integration_deliveries`: one row per event and destination. Holds the frozen payload, `status` (`pending`, `retrying`, `delivered`, `dead`), attempts, last response status and last error. Unique on `idempotency_key`.

Appointment times are stored as naive wall-clock times in `appointments.timezone`. Calendar code converts them to UTC with `zoneinfo` and sends UTC instants to both providers.

## Background jobs

- `integrations.deliver`: sends one delivery to a webhook endpoint, Slack or Teams. Permanent 4xx responses dead-letter at once. 5xx, timeouts and network errors retry with the queue's backoff.
- `integrations.calendar_sync`: creates, updates or deletes the calendar event for one appointment.
- `integrations.crm_sync`: runs one bounded pass of pull and then push for one CRM connection.

Events are staged in the same transaction as the business change, so an appointment and its outgoing events commit together or not at all.

## Acceptance criteria

1. Google Calendar and Outlook: start OAuth, provider consent, callback stores encrypted tokens, the booking job creates an event, a reschedule updates it, a cancellation deletes it, and disconnect revokes and deletes local tokens. Each has a contract test that does one round trip.
2. Slack and Teams: a validated webhook URL is stored encrypted, a test message is delivered, subscribed events post, and an unsubscribed event posts nothing. Each has a contract test that does one round trip.
3. Salesforce and HubSpot: OAuth connect, a manual sync pushes contacts with email, pulls changed remote contacts, links records by external ref, and a repeated sync creates no duplicates. Each has a contract test that does one round trip.
4. Outbound webhooks: create, update, rotate secret, delete, test ping and delivery log. Each request carries `X-VoiceDesk-Signature: t=<unix>,v1=<hex HMAC-SHA256 of "<t>.<body>">`. Retries and dead-lettering work. Private and loopback addresses are refused at save time and at send time. The contract test verifies the signature with the reference verifier.
5. Web settings page at `/dashboard/settings/integrations` (behind the feature flag) and a mobile status view at `/settings/integrations`.
6. Gates: backend coverage at or above 90% on every changed or new file, `ruff check` clean, `mypy` on the new modules clean, `next build` and `npm run lint` clean, `flutter analyze --fatal-infos --fatal-warnings` clean, `flutter test` passing.

## Dependencies on other phases

- None blocking. Phase 4 (email and SMS) and phase 7 (Stripe) are untouched.
- Migration conflict: phases 5 to 13 also chain off `009`. Whichever branch merges second must renumber its migration to follow the other head.
