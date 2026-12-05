# Phase 12: Mobile parity (Flutter)

Branch: `claude/phase-12-mobile-e8f5e5` (cut from `feature/phase-1-voice-receptionist` at 9e5370a).
Worktree: `.claude/worktrees/phase-12-mobile-e8f5e5`.
Migration base: alembic head `009` (`009_campaign_tools`). This phase adds `010_devices`.

## Goal

Bring the Flutter app in `mobile/` to parity with the user-facing features that exist on this base
(phases 1-4): calls, leads, deals, inbox, and notifications. Add push notifications and an
offline read cache. The app must run against the local backend and each feature must work end to end.

## Base surface used (phases 1-4 only)

No API from phases 5-11 is consumed. Everything below is on `feature/phase-1-voice-receptionist`.

| Feature | Endpoints | Gate |
|---|---|---|
| Auth | `POST /api/v1/auth/login` (`mfa_code`), `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me`, `POST /auth/register` | none |
| Calls | `GET /calls`, `GET /calls/{id}`, `POST /calls/outbound`, `GET /phone-numbers`, `GET /contacts?search=` | telephony connected for outbound |
| Leads | `GET/POST /leads`, `GET/PATCH/DELETE /leads/{id}`, `POST /leads/{id}/convert` | `CRM_MODULE_ENABLED` |
| Deals | `GET /pipelines`, `GET/POST /deals`, `GET/PATCH/DELETE /deals/{id}`, `POST /deals/{id}/stage`, `/won`, `/lost`, `GET /deals/forecast` | `CRM_MODULE_ENABLED` |
| Inbox | `GET /conversations`, `GET /conversations/{id}`, `PATCH /conversations/{id}`, `POST /conversations/{id}/read`, `/messages`, `/notes` | `MESSAGING_MODULE_ENABLED` |
| Dashboard | `GET /analytics/overview` | none |
| Devices (new) | `POST /v1/devices` (201 new, 200 when the token already exists), `DELETE /v1/devices/{id}`, `POST /v1/devices/test` | none; the test push answers 503 without FCM credentials |

There is no device list endpoint. A device belongs to the account that registered it, and the app keeps its own device id in secure storage.

## Backend additions (this phase)

Scope: the only new backend surface is device registration and push delivery. No notifications
feature exists on this base, so push needs its own registry.

- `app/models/models.py`: additive `Device` model (table `devices`).
- `migrations/versions/010_devices.py`: creates `devices`, chained off `009`. Never edits an existing revision.
- `app/schemas/devices.py`: request and response shapes.
- `app/services/push.py`: Firebase Cloud Messaging HTTP v1 sender. Signs a service-account JWT (RS256), exchanges it for an OAuth2 token, caches the token, and sends per device. Removes device rows that FCM reports as unregistered. Refuses to run when not configured.
- `app/api/v1/devices.py`: device endpoints. Registered in `app/api/v1/__init__.py` (one additive line).
- `app/api/v1/messaging_webhooks.py`: after an inbound text is stored, best-effort push to the assignee (or to write roles when unassigned). A push failure is logged and never fails the webhook.
- `app/config.py`: additive settings `FCM_PROJECT_ID` and `FCM_SERVICE_ACCOUNT_FILE` (both default empty).

Devices store the push token encrypted with the existing `SecretBox` (Fernet, `PROVIDER_ENCRYPTION_KEY`) and look it up by SHA-256 hash.

## Mobile scope

Feature folders under `mobile/lib/features/`:

- `calls/`: paginated list with status filter, pull to refresh, call detail (summary, sentiment, transcript, lead score, timing), start an outbound call (contact search, phone number, purpose).
- `leads/`: searchable list with status filter, detail with score factors, status and score override edits, convert to contact, create, delete (managers and owners only).
- `deals/`: pipeline selector, open/won/lost filter, forecast card, detail with stage chips, stage history, mark won, mark lost with reason, create, delete (managers and owners only).
- `inbox/`: queues (all, unassigned, mine), unread-only filter, thread view that marks read on open, reply on the conversation channel, internal notes, assign to me or unassign, close or reopen, priority.
- `notifications/`: push registration with the backend, a settings screen (status, permission, register, send test, recent foreground notifications), a foreground banner, and tap to open the conversation.
  - The unread count on the dashboard bell is the number of conversations that have unread messages (`total` of `GET /v1/conversations?unread_only=true`). It counts conversations, not messages.
- `dashboard/`: KPI cards from `/analytics/overview` replace the hard-coded zeros.

Cross-cutting:

- `core/cache/`: offline read cache. Successful GET responses are stored in a Hive box. When the network is unreachable, the last saved response is served and the screen says it is offline and shows when it was saved. Writes are never queued offline; they fail with a clear message.
- `core/network/`: error mapping from Dio errors to user messages. Module-disabled 404s, 409 conflicts and 503 "not connected" each get a specific message.
- `app/providers/auth_provider.dart`: MFA code step, refresh token storage, server-side logout, device unregistration on logout.
- `app/config/app_config.dart`: build-time configuration with `--dart-define` (API base URL, push switch, Firebase options). No secrets are committed.
- `app/config/router.dart` and `main.dart`: new routes. The router is created once and refreshes on auth changes, instead of being rebuilt on every auth change.

Permission-aware UI: the app reads the role from `/auth/me`. Write actions are shown only for the write roles and delete actions only for the delete roles, mirroring `app/security/permissions.py`. The server still enforces both.

## Out of scope (documented, not stubbed)

- Contacts and Appointments screens stay as they are on the base. They are not in this phase's list. Profile and Security menu items also remain as they are.
- Call-event push (missed or completed call) depends on telephony event hooks and is left for a later phase. Only inbound-message push is wired.
- Recording playback is not on the web base UI and is not added to mobile.
- Offline writes (a queue that replays later) are not in scope; only reads are cached.

## Dependencies on other phases and external setup

- Phases 5-11 APIs: none consumed. Phase 5 (automation) or phase 8 (support) may later add a notifications feed and event triggers. Those would extend the device registry here, not replace it.
- Firebase: push delivery needs a Firebase project, a service account JSON for the backend (`FCM_SERVICE_ACCOUNT_FILE`) and the app's Firebase options passed by `--dart-define`. These are external credentials. Without them the backend answers `503` on push test and the app reports push as not configured. The code path is complete and tested against a fake FCM endpoint.
- iOS push needs APNs keys in the Firebase project. Documented in the mobile README.

## Acceptance criteria

1. `flutter analyze --fatal-infos --fatal-warnings` reports no issues (same command as CI).
2. `flutter test` passes the unit and widget suites. `flutter test integration_test` passes the sign-in flow, which runs the real app against a scripted backend. Neither needs Postgres or Firebase. The pass against the real backend is item 6.
3. The Flutter test coverage of changed `lib/` files is reported (target 90%).
4. `ruff check app tests` passes. Backend tests cover `devices.py`, `push.py`, `schemas/devices.py`, and the inbound-push hook at 90% or more.
5. Migration `010_devices` upgrades and downgrades; the migration round-trip tests pass.
6. End to end on the local backend (Postgres, uvicorn, `CRM_MODULE_ENABLED=true`, `MESSAGING_MODULE_ENABLED=true`): register, sign in, create a lead, convert it, create and move a deal, mark it won, see and reply to an inbound conversation, add a note, assign it, start an outbound call (refused cleanly without telephony), read calls, see the dashboard KPIs, register a device, and send a test push (refused cleanly without FCM credentials).
7. Offline: with the backend stopped after a successful load, lists and details still show the saved data with an offline notice.

## Files that change (existing code)

- `mobile/lib/main.dart`, `mobile/lib/app/config/router.dart`, `mobile/lib/app/providers/auth_provider.dart`, `mobile/lib/core/services/api_client.dart`, `mobile/lib/features/dashboard/.../dashboard_screen.dart`, `mobile/lib/features/calls/.../calls_screen.dart` (placeholder replaced), `mobile/lib/features/settings/.../settings_screen.dart` (notifications tile wired), `mobile/lib/features/auth/.../login_screen.dart` (MFA step).
- `mobile/pubspec.yaml`: adds only the packages the features need.
- `backend/app/main.py`: no change. `backend/app/api/v1/__init__.py` and `backend/app/models/models.py`: additive lines only. `backend/app/api/v1/messaging_webhooks.py`: one best-effort call after the inbound store. `backend/app/config.py`: additive settings.
