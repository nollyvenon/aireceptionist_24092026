# Phase 6: AI copilot

Branch: `claude/phase-6-ai-copilot-b7e77b` (cut from `9e5370a`, the phase-4 tip).
Migration: `010`, chained from `009`.

## Task

A staff-facing assistant over the workspace's CRM and call data. It produces:

1. Next-best-action suggestions for a lead and for a deal.
2. Call summaries for a recorded call with a transcript.
3. Reply drafts for an SMS, WhatsApp or email conversation in the inbox.

Every model call goes through the existing `AIService` on the workspace's own OpenAI connection.
Every prompt is redacted before it leaves the process. Every AI attempt is audited. Each tenant has a daily call limit.
Copilot output is text for a person to read and edit. Nothing is sent, scheduled, saved to a record, or auto-applied.

## Scope

### In scope

| Area | Files |
| --- | --- |
| PII redaction (tokenize before the prompt, restore after) | `backend/app/services/pii_redaction.py` |
| Prompt building and strict output parsing | `backend/app/services/copilot_prompts.py` |
| Copilot orchestration: limit, subject load, provider call, audit | `backend/app/services/copilot_service.py` |
| Request and response shapes | `backend/app/schemas/copilot.py` |
| Routes under `/api/v1/copilot` | `backend/app/api/v1/copilot.py` |
| Tables `copilot_calls` and `copilot_tenant_limits` | `backend/app/models/models.py` (additive, end of file) |
| Migration `010` | `backend/migrations/versions/010_ai_copilot.py` |
| Module flag and default limit | `backend/app/config.py` (additive), `backend/app/security/feature_gate.py` (additive) |
| Router registration | `backend/app/api/v1/__init__.py` (one line) |
| Web panel and embeds | `frontend/src/components/copilot/*`, leads/pipeline/calls/inbox pages (additive), `frontend/src/lib/features.ts` (one case) |
| Mobile screen, repository, models | `mobile/lib/features/copilot/**`, `mobile/lib/app/config/router.dart` (one route), dashboard nav (one button), `mobile/lib/core/services/api_client.dart` (one getter) |
| Tests | `backend/tests/test_pii_redaction.py`, `test_copilot_prompts.py`, `test_copilot_service.py`, `test_copilot_api.py`; `frontend/src/__tests__/copilot-*.test.tsx`; `mobile/test/features/copilot/**` |

### Out of scope (reported, not built)

- Streaming responses and token accounting. The existing `AIService.generate_response` returns text only.
- Per-user limits. Only per-tenant limits are in scope.
- Named-entity recognition for names of third parties in free text (for example, a name spoken in a transcript that is not the subject's own name). Only the subject's own names, emails, phones and company are matched by value. Pattern detectors cover emails, phone numbers, card numbers and SSN-format numbers.
- Pre-existing AI paths that send transcripts or messages without redaction: `call_lifecycle.summarize_call_job`, `call_service`, knowledge-base prompts, campaign drafts, `receptionist_flow` intent extraction. They are not changed in this phase. Changing them alters existing behaviour, so the user decides. See the final report.

## Design

### Request flow (every copilot action)

1. Feature gate: `COPILOT_MODULE_ENABLED` must be true, otherwise 404.
2. RBAC: `WRITE_ROLES` (owner, manager, receptionist, sales, support) run actions. Viewers get 403. `CONFIG_ROLES` (owner, manager) change the limit and read the history.
3. Subject load, tenant scoped. A missing subject is 404 and nothing is recorded, because no AI call was attempted.
4. Reserve a call slot. Under the transaction-level advisory lock `copilot:<tenant_id>`:
   - Mark `pending` rows older than 10 minutes as `failed` with `error_code = interrupted`.
   - Count `pending`, `succeeded` and `failed` rows in the last 24 hours.
   - If the count has reached the tenant's limit, insert a `refused` row (`limit_reached`) and an audit row, commit, and return 429.
   - Otherwise insert a `pending` row and commit. The lock is released before the provider call, so concurrent requests see each other's reservations.
5. Build the prompt from allowlisted fields only. Redact it with `pii_redaction.redact()`. Subject names, emails, phones and company are matched by value. Patterns cover the rest.
6. `optional_ai_service(db, tenant_id)`. When OpenAI is not connected, update the row to `refused` (`provider_not_connected`), audit it, and return 503. Nothing leaves the process.
7. Call `ai.generate_response(...)` in a thread. Any exception updates the row to `failed` (`provider_error`) and returns 502. The message is generic and the exception text is logged server-side, not returned.
8. Parse strictly. A parse failure updates the row to `failed` (`invalid_output`) and returns 502.
9. Restore redaction tokens in the output. Only this tenant's own values are restored. Update the row to `succeeded` with `output_characters`. Write the audit row. Commit. Return.

### Data stored

- `copilot_calls`: tenant, user, feature, subject type and id, channel, status, error code, model, redaction counts by type, prompt and output lengths, timestamps. **No prompt text and no output text are stored.**
- `audit_logs`: action `copilot.<feature>`, resource type `copilot`, resource id = subject id, changes = status, redaction counts and error code. The IP address and user agent come from the request, as in every other audit write.
- `copilot_tenant_limits`: optional per-tenant `daily_limit`. When absent the platform default `COPILOT_DAILY_LIMIT_PER_TENANT` applies. Set to 0 to disable copilot calls for a tenant.

### Redaction

- Detectors, applied in this order so a card number is not read as a phone number: card numbers (13 to 19 digits that pass the Luhn check), emails, SSN format (`ddd-dd-dddd`), phone numbers (10 to 15 digits, optional `+`, spaces, dashes, brackets and dots).
- Known values, matched case-insensitively on word boundaries: the subject's first and last name, email, phone and company.
- Tokens are `[PERSON_1]`, `[EMAIL_1]`, `[PHONE_1]`, `[CARD_1]`, `[SSN_1]`, `[ORGANISATION_1]`. The same value always gets the same token within one call.
- The token map never leaves the process. After the model replies, tokens are restored so staff see names in drafts.
- Redaction counts per type are recorded. Values are not.

### Usage limits

- The window is the last 24 hours. Refused rows do not count.
- The default is `COPILOT_DAILY_LIMIT_PER_TENANT` (200). Owners and managers can set a tenant override from 0 to 10,000 through `PUT /api/v1/copilot/limit`.

## API

| Method | Path | Roles | Result |
| --- | --- | --- | --- |
| POST | `/api/v1/copilot/leads/{lead_id}/next-actions` | write | `{suggestions: [{title, rationale, channel}], note}` |
| POST | `/api/v1/copilot/deals/{deal_id}/next-actions` | write | same shape |
| POST | `/api/v1/copilot/calls/{call_id}/summary` | write | `{summary, note}` |
| POST | `/api/v1/copilot/conversations/{conversation_id}/reply-draft` | write | `{channel, subject, body, ai_generated, note}` |
| GET | `/api/v1/copilot/usage` | write | `{daily_limit, default_limit, override, used_last_24h, remaining}` |
| PUT | `/api/v1/copilot/limit` | config | `{daily_limit}` (0 to 10000), returns usage |
| GET | `/api/v1/copilot/history` | config | paged metadata rows, no text |

Status codes: 404 subject or module, 403 role, 422 empty transcript or empty thread, 429 limit reached, 503 provider not connected or AI drafting off, 502 provider or output failure.

## Acceptance criteria

1. Each of the four actions returns a suggestion or draft through the workspace's OpenAI connection. The test double sits behind the real `AIService` and the real OpenAI SDK, at the HTTP transport.
2. The outbound request body contains no raw subject email, phone or name. A test asserts this on the captured request.
3. Output tokens are restored for staff. A test asserts this.
4. Without a connection: 503, no outbound request, `refused` row, audit row.
5. Over the daily limit: 429, no outbound request, `refused` row.
6. Provider failure or invalid output: 502, `failed` row, audit row, no text stored.
7. Cross-tenant subject ids: 404.
8. Viewers: 403 on every action.
9. Web: panels on leads, pipeline (deal), calls and inbox, behind `NEXT_PUBLIC_FEATURE_COPILOT`. Jest tests cover the panel states.
10. Mobile: `/copilot` screen, linked from the dashboard. Flutter tests cover the repository and the screen states.
11. Gates: ruff zero findings; pytest passes; 90% or more line and branch coverage on each changed backend service and router; `next build`, `npm run lint`, `npm run type-check`, `npm test` clean; `flutter analyze` and `flutter test` clean.

## Dependencies on other phases

None. Phase 4 communications (`conversations`, `messages`) and Phase 3 CRM (`leads`, `deals`, `activities`) are on this branch. Migration `010` chains from `009`. If another phase also adds a `010`, the merge needs a single head.
