# CORE-CHECKPOINT-01 — bounded primary-flow acceptance (2026-11-29)

## Decision

**Accepted at 23:01 Asia/Shanghai for the bounded 24:00 core-usability checkpoint.** Each primary-flow row below has current-code evidence at the stated scope. This is not completion of `.specs/AGENTFLOW-DELIVERY-GOAL.md`, does not seal T09, and does not replace T19. The separately listed A–D collaboration work remains required by the full goal.

The runtime row uses the user's approved local Codex→Codex substitution because the upstream Hermes canary's fallback encountered HTTP 402/quota. The recorded 402 was on Hermes's Codex provider fallback, not a classified DSh 402. DSh's prior failure had no captured status; upstream canaries were not repeated.

## Acceptance matrix

| Core flow | Evidence accepted for this checkpoint | Remaining full-goal boundary |
|---|---|---|
| Project/task lifecycle | `CORE-PRIMARY-01` MySQL/API and React; `CORE-BROWSER-01` offline/online; `CORE-ASSIGN-BROWSER-01` human and Agent assignment; `CORE-TEAM-ASSIGN-BROWSER-01` Team Leader dispatch; `CORE-TASK-COMMENT-CHILD-BROWSER-01` comment, staged child, parent link and timeline. Evidence shows all seven statuses, Project retention, assignment/run counts, and browser errors empty for these slices. | Broader Mutica task lifecycle, attachments/source-context/Agent-triggered comments, all authorization races and T19. |
| Team Owner/Leader/Member flow | `TEAM-CORE-01`: three targeted MySQL/API cases and one Team UI interaction; owner management, member comment/read boundaries and Leader dispatch are covered. | TEAM-01/02/04 full Mutica parity and wider role/status matrix. |
| Task filters | `ISS-01-DIFF-01A`: MySQL/API 4/4 and React 73/73 across six facets; `ISS-01-DIFF-01B`: MySQL/API 2/2 and React 2/2 for created/updated intervals and running-only; `CORE-TASK-FILTER-BROWSER-01`, `CORE-TASK-FILTER-NULL-BROWSER-01`, `CORE-TASK-FILTER-DATE-RUNNING-BROWSER-01`, and `CORE-TASK-FILTER-UPDATED-EMPTY-BROWSER-01`: representative current UI/browser tuples, exact result IDs/totals, pagination, empty/non-empty running intersections, and `errors=[]`. `ISS-01-DIFF-01C` supplies supported sort/page-window evidence. | The ISS-01 leaf remains partial pending full same-fixture Mutica differential, unsupported sort dispositions, saved/grouped/custom-property and pagination protocol differences, plus T19. |
| Private conversation and Scene calls | `CORE-PRIMARY-01` covers user/admin denial on another user's private event stream, selected-Agent context and caller-scoped Scene invocation. `CORE-BROWSER-01` verifies offline queueing, online caller result, Project→Scene and `@Scene`, and no task side effect. | Live model cross-runtime fact handoff, further privacy/access lifecycle cases and T19. |
| Decision-model choice | B1 evidence covers default-off, persisted session preference, per-turn override and offline/online UI/API behavior; `CHAT-RUNTIME-CORE-01` adds current API/worker 6/6 and React 1/1. | Real-model quality/performance B3 and broader training/evaluation requirements. |
| Runtime fallback | `CORE-CODEX-CLI-REAL-01`: real queued Codex CLI answer; after one deterministic Hermes execution error, the real local Codex CLI fallback persisted the run/message result and the harness captured fallback source attribution. `CORE-RUNTIME-TRACE-01` later persisted requested/actual runtime and fallback reason in owner-scoped history; `CORE-RUNTIME-TRACE-UI-01` displays it in ChatWindow. User-approved substitute for quota-blocked upstream canaries. | Live Hermes/DSh first-stage execution, DSh-specific real fallback, alternate chat surfaces and T19 remain open. |

## Full delivery remains active

- T09 remains unsealed: **80 leaves, 71 partial evidence / 8 unassessed / 1 verified aligned**. This is a ledger count, not an overall completion percentage.
- A–D are required by the active goal and are not signed off by this core checkpoint; swarm, real Codex/Claude Code/DSh handoff and consented memory/conversation training still need their own bounded acceptance.
- T19 full backend/frontend suites, current-version online/offline browser gates and deployment health remain required on the assembled delivery version.

## Reuse rule

The linked tests and browser flows are frozen for their exact boundaries. Reopen only after a relevant product contract/code change, a reproduced regression/security issue, or a T19 finding. Do not rerun a passing flow to refresh status.
