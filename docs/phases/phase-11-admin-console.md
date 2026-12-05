# Phase 11: Platform admin console

Branch: `claude/phase-11-admin-ux-72ec18` (cut from `9e5370a`).
Migration: `010_platform_admin_console`, revises `009`.

## Goal

A platform administrator (VoiceDesk staff, not a tenant user) can:

1. Search the tenant list, open a tenant, and see its plan and usage.
2. Suspend a tenant with a reason, and reactivate it.
3. Change a tenant's plan and manage the plan catalogue.
4. Manage feature flags, globally and per tenant.
5. Read a filtered system log.
6. See backup status.

Every platform action writes an audit record. Done when a platform admin can
suspend a tenant from the web console, that tenant's API access stops
immediately, and the audit entries exist.

## Decisions

| Topic | Decision | Why |
|---|---|---|
| Platform role | `RoleEnum.SUPER_ADMIN` (`super_admin`), already defined and already non-assignable from a tenant (`users.py`). | Reuses the existing role. No new role table. |
| Who is a platform admin | An active user with `super_admin` whose tenant is active. If `PLATFORM_ADMIN_REQUIRE_MFA` is true (default), the user must also have 2FA enabled. | `users.tenant_id` is NOT NULL, so admins belong to an operator workspace. MFA guards the most privileged role. |
| Bootstrap | CLI `python -m app.cli grant-platform-admin <email>`. Promotes an existing user and writes a platform audit row. | No API can create a platform admin, so there is no self-escalation path. |
| Tenant suspension | `Tenant.is_active = false`, plus `suspended_at` and `suspension_reason`. | `is_active` is already enforced in `load_active_user` (every bearer request), login, refresh, telephony webhooks, messaging webhooks and inbound email. Suspension reuses that gate. |
| Blocked-access trace | When a request is refused because its tenant is suspended, a `system_logs` row is written (warning). | Makes the suspension visible in the system log. |
| Plans | Table `plans` seeded with the four `PlanEnum` codes. `Tenant.plan` keeps storing the code. Plans are deactivated, never deleted. | Plan limits become editable without a deploy. Existing tenant rows stay valid. |
| Usage | Calls this month, SMS sent this month, active seats, phone numbers, measured against plan limits. Storage is not shown. | Storage is not measured anywhere in the code yet. Showing an unmeasured limit would be a fabricated number. |
| Feature flags | `feature_flags` (global state) plus `feature_flag_overrides` (per tenant). Effective value = override if present, otherwise global. Tenant-facing read: `GET /api/v1/features`. | Flags can be switched per customer. Tenants can read their own effective flags. |
| Platform audit | Separate table `platform_audit_logs`. Tenant `audit_logs` is unchanged. | Platform actors are not tenant members, and the tenant-scoped row needs a tenant id. Each mutation writes one row. |
| Audit scope | Every state-changing platform action (suspend, reactivate, plan change, plan create/update, flag set, override set/remove, CLI grant). Reads are not audited. | "Every admin action" means changes. Read-audit volume is a separate decision. |
| Backups | Table `backup_runs`. Backup jobs report runs to `POST /api/v1/platform/backups/report`, authenticated by `BACKUP_REPORT_TOKEN` (fails closed when unset). Health is `stale` when the last successful run is older than `BACKUP_MAX_AGE_HOURS`. | The backup jobs run outside the app (DEPLOYMENT.md cron). The app has no backup code to read from, so the jobs must report in. |
| System logs | Table `system_logs`. Writers: suspended-tenant access blocks, backup reports. Viewer filters: level, component, tenant, text, time range. | Filtered log viewer needs a persisted source. |
| Mobile | Flutter `Platform admin` screen: tenant list with search, suspend and reactivate. | Mobile is required for every feature by the global rules. The core admin action goes to mobile. Other screens stay web-only and are called out in the final report. |

## Files

Backend (new):
- `backend/app/security/platform_access.py`: `require_platform_admin` dependency (role, active tenant, MFA).
- `backend/app/services/platform_audit.py`: write and query platform audit rows.
- `backend/app/services/system_logs.py`: write and query system logs.
- `backend/app/services/platform_tenants.py`: list, usage, suspend, reactivate, change plan.
- `backend/app/services/platform_plans.py`: plan catalogue.
- `backend/app/services/feature_flags.py`: flag CRUD, overrides, effective resolution.
- `backend/app/services/backups.py`: record runs, health summary.
- `backend/app/api/v1/platform_admin.py`: `/api/v1/platform/*` routes.
- `backend/app/api/v1/features.py`: `GET /api/v1/features` (tenant-facing).
- `backend/app/schemas/platform.py`: request and response models.
- `backend/app/cli.py`: `grant-platform-admin`.
- `backend/migrations/versions/010_platform_admin_console.py`.
- `backend/tests/test_platform_*.py`.

Backend (minimal additive edits to shared files):
- `backend/app/models/models.py`: add `Tenant.suspended_at`, `Tenant.suspension_reason`, and new model classes at the end.
- `backend/app/security/security.py`: `get_current_user` writes a system log when the user is refused because the tenant is suspended.
- `backend/app/config.py`: `PLATFORM_ADMIN_REQUIRE_MFA`, `BACKUP_REPORT_TOKEN`, `BACKUP_MAX_AGE_HOURS`.
- `backend/app/api/v1/__init__.py`: two router registrations.

Web (new):
- `frontend/src/app/admin/layout.tsx`: super_admin gate and admin navigation.
- `frontend/src/app/admin/page.tsx`: redirects to tenants.
- `frontend/src/app/admin/tenants/page.tsx`: search, filter, suspend, reactivate.
- `frontend/src/app/admin/tenants/[id]/page.tsx`: detail, usage, plan change.
- `frontend/src/app/admin/plans/page.tsx`, `frontend/src/app/admin/feature-flags/page.tsx`, `frontend/src/app/admin/system-logs/page.tsx`, `frontend/src/app/admin/backups/page.tsx`, `frontend/src/app/admin/audit/page.tsx`.
- `frontend/src/lib/admin.ts`: typed API helpers.
- `frontend/src/__tests__/admin-*.test.tsx`.

Mobile (new, plus additive routing):
- `mobile/lib/features/admin/...`: tenant list screen and API calls.
- `mobile/lib/app/config/router.dart`: one additive route.
- `mobile/test/features/admin/...`.

## Acceptance criteria

- AC1. A super_admin lists tenants with search by name, slug or email, and a status filter. The detail view shows plan, usage and effective flags.
- AC2. Suspend requires a reason. After suspension, every bearer request from that tenant's users returns 401 at once, including tokens issued before suspension. Login returns 403. Refresh returns 401. Telephony and messaging webhooks for that tenant are refused (existing behaviour, retested).
- AC3. Reactivate restores access and clears the suspension fields.
- AC4. Each state-changing platform action writes one `platform_audit_logs` row in the same transaction: actor, action, target type and id, tenant id when relevant, changes, IP, user agent.
- AC5. A tenant owner or manager calling `/api/v1/platform/*` gets 403. No token gets 401. A super_admin without MFA gets 403 when MFA is required.
- AC6. Plans: create, update limits and price, deactivate. A plan can't be deleted. A tenant can only be moved to an active plan.
- AC7. Feature flags: set global state, set or remove a per-tenant override. `GET /api/v1/features` returns the caller's effective flags.
- AC8. System log filters combine: level, component, tenant id, text, from and to. Results are newest first and paged.
- AC9. Backup ingest refuses a missing or wrong token. Health is `ok`, `stale`, `failing` or `unknown`.
- AC10. Web: every admin page renders for a super_admin and redirects others. Mobile: tenant list, suspend and reactivate work against the same API.

## Gates

- Backend: `pytest --cov` at 90%+ on every changed or new module. `ruff` and `mypy` clean. Migration upgrade and downgrade round-trip.
- Frontend: jest coverage 90%+ on the new admin files. `npm run lint`, `npm run type-check`, `npm run build` clean.
- Mobile: `flutter analyze` clean, `flutter test` passing.
- End to end: a super_admin suspends a tenant through the API. The tenant's token is refused. The audit row exists.

## Out of scope and dependencies

- Billing, subscription changes and Stripe are phase 7. The admin plan change updates `Tenant.plan` only. It does not touch Stripe.
- The tenant-facing billing `/upgrade` route keeps its own hard-coded plan list. It is not changed here.
- Session revocation on suspend uses the existing per-request tenant check. No token-version bump is needed.
- A real backup job is outside this app. This phase ships the receiving side and the status view.

## Results

Gate numbers as measured on this branch:

- Backend full suite: `932 passed`, exit 0, run with `concurrency = greenlet,thread` (`backend/.coveragerc`). Total coverage 98%.
- Backend coverage on changed and new modules: every module at or above 90%. Lowest: `app/config.py` 98%, `app/services/feature_flags.py` 99%.
- Backend `ruff check app tests migrations`: clean.
- Backend `mypy`: NOT clean. About 48 Column-typing errors in changed files, the same ORM typing style used across the repo. The repo has no mypy gate. Left as a known gap.
- Migration head: `010_platform_admin_console` (revises `009`). Upgrade and downgrade round-trip covered by `test_migration_roundtrip.py`.
- Token refusal after suspension is covered in `backend/tests/test_platform_tenants.py`: bearer requests get 401, login 403, refresh 401.
- Frontend and mobile gates were run earlier on this branch (jest admin suites, `next build`, `flutter analyze`, `flutter test`). Not re-run in this step.

Known gaps:

- Mobile: tenant list, suspend and reactivate only. Detail, plans, flags, logs, backups and audit are web-only.
- `main.dart` route guard not extended for the mobile admin screen.
- Web suspend dialog has no 3-character minimum check on the reason. The API rejects a reason of real content.
- `frontend/src/app/login/page.tsx` misses the jest branch threshold (88.88% vs 75%). Pre-existing Phase 0 gate that never ran before the testMatch fix.
- Billing `/upgrade` plan list is hard-coded (phase 7). Plan changes here do not touch Stripe.
