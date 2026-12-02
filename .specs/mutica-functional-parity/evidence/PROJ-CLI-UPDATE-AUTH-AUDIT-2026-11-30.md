# Project CLI update authorization and audit verification (2026-11-30)

## Scope

Verify public-viewer denial, empty/no-op behavior, and the side effects of a same-value update through the CLI. Reuse the frozen status, invalid-date, lead and context evidence; do not repeat the ten-command live happy path.

## Verification

- Fake-server CLI tests confirm an empty update and simultaneous `--lead` / `--clear-lead` fail before any HTTP request.
- Real CLI subprocess → Uvicorn/FastAPI → disposable MySQL: a Bob PAT can read Alice's public project but `project update --status completed` returns HTTP 404. MySQL confirms name, planning status and `updated_at` are unchanged; no `project.update` audit row is written.
- The owner then sends the same current title. The CLI succeeds, the title stays the same, `updated_at` advances, and an `AuditLog` row records `project.update` with Alice as actor.
- Targeted fake-server cases passed **2/2**; live MySQL CLI case passed **1/1**. The earlier project CLI fake-server family and lead/status/invalid-date live cases remain separately recorded; no broad suite was rerun for this evidence.

## Contract comparison and disposition

- Historical correction: at the time this CLI audit was captured, the project update event path had not yet been verified. The earlier conclusion that AgentFlow lacked an equivalent event is superseded by [project update event delivery](PROJ-EVENT-CLIENT-REFRESH-2026-11-30.md), which verifies the transactional ChangeLog, ACL-filtered `project:updated` SSE, and list/detail refresh. Status CLI composition and the ID-only payload disposition are recorded in [status timestamp/event evidence](PROJ-CLI-STATUS-EVENT-PARITY-2026-11-30.md).
- Public read does not grant project write. Owner same-value updates intentionally advance `updated_at` and produce audit evidence; empty patches are rejected client-side.
- At this evidence checkpoint, full project CLI action signoff remained **0/10**. The later [`project update` action sign-off](PROJ-CLI-UPDATE-ACTION-SIGNOFF-2026-11-30.md) composes this tuple with the rest of the frozen update evidence. This tuple alone does not promote a T09 leaf.

## Remaining project update gaps

The listed gaps were open when this audit was captured. Cross-workspace/RBAC, member-email and Agent-directory scope, concurrent edits, in-flight description behavior, explicit-empty fields, and update events were subsequently verified or adjudicated in the [`project update` action sign-off](PROJ-CLI-UPDATE-ACTION-SIGNOFF-2026-11-30.md). Reuse this evidence; do not rerun it unless the authorization/audit behavior changes.
