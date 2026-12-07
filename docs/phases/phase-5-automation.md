# Phase 5: Workflow automation

Branch: `claude/phase-5-automation-d67f4f` (cut from `feature/phase-1-voice-receptionist` at 9e5370a).
Feature flag: `AUTOMATIONS_MODULE_ENABLED` (backend, default off), `NEXT_PUBLIC_FEATURE_AUTOMATIONS` (web, default off, already in the nav).

## Goal

A tenant defines rules. A rule fires on a business event, checks its conditions, and runs its actions in order.
Actions send SMS or email through the existing consent and frequency policy, create a task, update a field on a
contact or lead, or notify a staff user. Every run is logged with the outcome of each step. Failed steps retry
with exponential backoff. Scheduled rules fire on a daily or hourly clock through the existing worker.

## Scope

In scope:

- Triggers: `lead.created`, `call.missed`, `call.completed`, `deal.stage_changed`, `schedule.recurring`.
- Conditions: up to 10 per rule. Operators `eq`, `neq`, `contains`, `gt`, `gte`, `lt`, `lte`, `is_set`, `is_not_set`.
- Actions: `send_sms`, `send_email`, `create_task`, `update_field`, `notify_user`.
- Merge fields `{{entity.field}}` in message bodies, subjects and task titles. Unknown fields are rejected at save time.
- Run log per rule and tenant-wide, with each step's status, attempts and error. Manual retry of a failed run.
- In-app notifications for `notify_user` (`user_notifications`), read and mark-as-read.
- Web: `/dashboard/automations` with rules list, rules builder, run history and notifications.
- Mobile: rules list and run history screens (`/automations`, `/automations/runs`).

Out of scope, with the reason:

- `ticket.created` trigger. Tickets do not exist until the support phase (phase 8). That phase must call
  `emit_event` from its ticket creation path and add `ticket.created` to `TRIGGERS`. Nothing in this phase
  pretends to fire it, and the builder does not offer it.
- Push notifications on mobile for `notify_user`. The notification API exists; the device push path belongs to the
  mobile release phase.
- Rules that trigger other rules. Actions do not emit events, so there is no cascade to guard against.

## Data model

Migration `010_workflow_automation` (revises `009`).

- `automations` (existing table, extended): adds `created_by` (FK users, SET NULL) and `next_run_at`.
  Rows keep the existing `trigger`, `trigger_config`, `conditions`, `actions`, `is_active`, `executions`,
  `last_executed` columns. Nothing is dropped.
- `automation_runs` (new): one row per rule firing. Holds a snapshot of the rule's name and actions at fire time,
  the subject context, the step log (JSON), attempts, status and last error. `dedupe_key` is unique.
  `automation_id` is SET NULL on rule delete so history survives the rule.
- `user_notifications` (new): one row per notify step recipient.

Run statuses: `queued`, `running`, `retrying`, `succeeded`, `failed`, `skipped`.
Step statuses: `succeeded`, `blocked` (consent or policy refused, not retried), `skipped` (not applicable,
for example no contact linked), `failed` (retries exhausted).

## Engine semantics

- Events are staged in the caller's transaction. Each `emit_event` call creates the run rows and their
  `background_jobs` rows in the same commit as the domain change. If the change rolls back, nothing fires.
- Events fire once per real transition. `apply_provider_status` only emits when the status advances, and
  `move_stage` only emits when the stage changes. Webhook retries therefore cannot fire a rule twice.
- A run executes on the existing job queue (`automation.run`). Steps run in order. Each step's result is committed
  before the next step starts, so a retry never repeats a step that already succeeded.
- A provider failure on a send step, or a transient write error, retries the job. Backoff is the existing
  30s, 60s, 120s schedule, with `AUTOMATION_MAX_ATTEMPTS` = 4. After the last attempt the step and run are
  marked `failed` and the job completes, so the failure is visible in the log instead of dead-lettered.
- Consent and frequency are checked by `send_block_reason` at send time. A blocked send is recorded as a
  `blocked` step with the policy reason and is not retried.
- A run whose rule was disabled or deleted after it was queued is marked `skipped`.
- Scheduled rules: the scheduler runs every 60 seconds in the worker. It claims due rules with
  `FOR UPDATE SKIP LOCKED`, stages one `automation.fire_schedule` job per slot, and advances `next_run_at`
  in the same commit. Slot keys are unique, so two workers cannot fire the same slot.
  Daily rules use the tenant's timezone. The fire job pages through the segment by contact id and creates one run
  per contact with a deterministic dedupe key, so a retried fire creates nothing twice.

## API (`/api/v1/automations`)

Feature-gated by `AUTOMATIONS_MODULE_ENABLED` (404 when off).

| Method | Path | Roles | Purpose |
|---|---|---|---|
| GET | `/catalog` | all members | Triggers, condition fields, operators, actions, merge fields, statuses |
| GET | `` | all members | List rules (page, page_size, is_active, trigger) |
| POST | `` | owner, manager | Create a rule (validated against the catalog) |
| GET | `/{id}` | all members | One rule |
| PATCH | `/{id}` | owner, manager | Change a rule; whole rule is re-validated |
| DELETE | `/{id}` | owner, manager | Delete a rule; its run history is kept |
| GET | `/runs` | all members | Tenant run log (automation_id, status, page, page_size) |
| GET | `/runs/{run_id}` | all members | One run with its steps |
| POST | `/runs/{run_id}/retry` | owner, manager | Re-queue a failed run |
| GET | `/notifications` | current user | Own notifications, unread first |
| POST | `/notifications/{id}/read` | current user | Mark one read |

Every route is tenant-scoped. Cross-tenant ids return 404 (or 422 for references in a body).

## Acceptance criteria

- [ ] A rule fires from an event to its action end to end: `lead.created` creates a task and a notification;
      `deal.stage_changed` and `call.completed` run their actions; a scheduled rule fires through the worker.
- [ ] `send_sms` and `send_email` never send without granted consent, and respect the frequency cap.
- [ ] A failing send retries with backoff, and the run log shows each attempt and the final outcome.
- [ ] A manual retry of a failed run re-runs only the failed steps onward.
- [ ] Tenant isolation: runs, rules, notifications and referenced users or contacts never cross tenants.
- [ ] RBAC: only owner and manager change rules; any member reads them.
- [ ] Backend: `ruff check app tests` clean; changed files at 90%+ line coverage; migration upgrade, downgrade and re-upgrade verified.
- [ ] Web: `npm run lint`, `npm run type-check`, `npm test` and `npm run build` clean; builder and run history exercised in the browser.
- [ ] Mobile: `flutter analyze --fatal-infos --fatal-warnings` and `flutter test` clean; rules list and run history screens tested.
- [ ] Events fire from `lead.created`, `call.missed`, `call.completed` and `deal.stage_changed` through the real code paths, with tests.

## Files that change

Backend: `app/models/models.py` (extend `Automation`; add `AutomationRun`, `UserNotification`),
`app/services/automations/` (catalog, validation, conditions, templates, engine, actions, scheduler),
`app/services/jobs.py` (additive `stage_job`, which stages without committing),
`app/schemas/automations.py`, `app/api/v1/automations.py`, `app/api/v1/__init__.py` (one include line),
`app/config.py` (one flag), `app/worker.py` (scheduler tick), `app/security/feature_gate.py` (module gate),
event emit call sites in `app/api/v1/leads.py`, `app/api/v1/deals.py`, `app/services/call_lifecycle.py` (one emit call each),
`migrations/versions/010_workflow_automation.py`, `tests/test_automations_*.py`, `.env.example` (one flag).

Web: `frontend/src/app/dashboard/automations/page.tsx`, `frontend/src/lib/automations.ts`, tests under `frontend/src/__tests__/`.

Mobile: `mobile/lib/features/automations/`, `mobile/lib/app/config/router.dart` (two routes), tests under `mobile/test/features/automations/`.

## Dependencies on other phases

- Phase 8 (support): must emit `ticket.created` through `emit_event` and register the trigger. Until then the trigger
  is not offered anywhere.
- The messaging module (phase 4) and the CRM module (phase 3) must be enabled for their triggers and actions.
  Rules that need them are rejected at save time when the module is off.
