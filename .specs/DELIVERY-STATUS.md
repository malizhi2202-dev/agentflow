# AgentFlow Delivery Status

Updated: 2026-11-30 15:37 Asia/Shanghai
Target: `.specs/AGENTFLOW-DELIVERY-GOAL.md` — the full goal remains active.

This is the current bounded-work snapshot. Linked evidence files remain authoritative for previously verified slices. Reuse frozen evidence; do not restart broad scans or rerun passing suites. Do not report an overall completion percentage or finish date before T09 is sealed.

## Current delivery state

- T09 contains 80 unique Mutica leaves: **66 partial evidence / 6 unassessed / 5 verified aligned / 3 verified intentional difference**. This is an evidence-state count, not an implementation percentage. The T09 leaf ledger and goal file remain authoritative.
- T09 is not sealed. A–D collaboration requirements and T19 final backend/frontend/browser/deployment gates remain open.
- Project CLI action-level sign-off is **10/10** (`create`, `status`, `resource list`, `get`, `list`, `delete`, `update`, `resource add`, `resource update`, `resource remove`); this is not a T09 leaf percentage.
- The bounded 24:00 primary-function checkpoint was accepted at 23:01 Asia/Shanghai. It did not close T09, A–D, or T19.
- Frozen evidence is reused only for the exact behavior and version it covers. Run whole-project gates once at T19, not as intermediate progress checks.

## Latest completed bounded batch: `PRO-03-RESOURCE-EXECUTOR-REVOCATION-PAIR-01`

- Fixed executor revocation so queued runs bound to its Agents are cancelled and its in-flight runs receive a stop request. A revoked executor can use only its exact run-scoped heartbeat/cancel-ack to stop an already-cancelled run; the heartbeat does not renew the lease. Claim, report, profiles, events, and tools remain denied. Returned execution events are retained.
- TDD regression cases were red before the fix and then passed. Disposable-MySQL focused regressions passed **4/4**, including existing heartbeat and executor-token rotation/revocation cases. Python compilation passed.
- Real DSh headless + local-directory + disposable-MySQL acceptance passed: in-flight run cancelled with `executor_revoked`, prior event sequence retained, bound queued run cancelled without execution, revoked credential claim returned **401**, DSh child/scope stopped, and checkout lock/workspaces cleaned. The isolated test fixture was corrected to provision only its disposable identity's default-workspace membership; source database untouched.
- Evidence: [PRO-03 executor revocation](mutica-functional-parity/evidence/PRO-03-RESOURCE-EXECUTOR-REVOCATION-2026-11-30.md). Its executor-token/repository-credential contract was then separately dispositioned as an intentional security difference; `PRO-03` is now `verified intentional difference` (see next entry). Counts changed by one leaf: **66 partial / 6 unassessed / 5 aligned / 3 intentional differences**.

## Completed bounded batch: `PRO-03-EXECUTOR-CREDENTIAL-CONTRACT-DISPOSITION-01`

- Fixed Mutica source has no repository credential entity or rotation API and accepts URL user-info. AgentFlow deliberately rejects password-bearing resource URLs; repository credentials remain on the owner-bound executor machine. AgentFlow's separate executor installation token is one-time, rotates/revokes independently, and is not a Git secret. Rotation returns the replacement daemon command; operator updates/restarts the local daemon with that command.
- Reused the passing MySQL identity regression (old executor token 401, rotated token 200, revoked token 401), resource URL validation/action signoffs, and real DSh resource/revocation evidence. No tests or browser flows were rerun for this documentation/source-disposition batch; no credential vault was added.
- Recorded the security boundary as an evidence-backed intentional difference in [PRO-03 credential disposition](mutica-functional-parity/evidence/PRO-03-CREDENTIAL-CONTRACT-DISPOSITION-2026-11-30.md). `PRO-03` moved from partial to `verified intentional difference`; counts now **80 leaves: 66 partial / 6 unassessed / 5 aligned / 3 intentional differences**. T19, A–D, and other T09 leaves remain open; no overall completion percentage.

## Next bounded batch

- Follow the next finite open leaf in `TASK.md`/the T09 ledger; reuse the PRO-03 browser, MySQL, source-comparison and real-DSh evidence without rerunning it. Do not run broad suites or T19 until the frozen final gate.

## Latest completed bounded batch: `BUILTIN-AGENT-RUNTIME-DEFAULTS-CODEX-GPT6-LUNA-01`

- Completed the special workspace-built-in Mika path: creation and owner/admin rebind now use Codex + `gpt-6-luna`; onboarding only offers executable Codex entries. Ordinary Agent create defaults and the earlier 40-row current-Agent update were already recorded in `AGENT-CODEX-GPT6LUNA-01`.
- MySQL-backed onboarding module passed **8/8**; the owner/non-owner rebind case was rerun after tightening its permission assertion and passed **1/1**. Onboarding React tests **3/3**, Agent runtime/model React tests **13/13**, and TypeScript check passed. RED evidence showed old behavior accepted DSh and persisted the advertised first model (`gpt-5`).
- Legacy Mika is not silently mass-mutated: its owner or an administrator can rebind it to a caller-owned ready Codex runtime. Existing ordinary Agent preferences remain intact. No live Codex/browser/deployment/T19 check ran. No T09 leaf/count changed. Evidence: [Mika Codex/GPT-6 Luna](ui-parity/evidence/AGENT-MIKA-CODEX-GPT6LUNA-01-2026-11-30.md).

## Latest completed bounded batch: `PRO-04-AUTOMATION-PROJECT-BINDING-IMPLEMENTATION-01`

- Implemented nullable Automation→Project association with MySQL migration 205, create/update same-workspace `can_use_project` authorization, immutable RuleVersion snapshots, dispatch-time reauthorization, and WorkItem project propagation for both `create_issue` and `run_only`.
- Added usable-project selector/readback to Automation UI and a 409 guard when deleting a referenced Project. Project→Scene remains independent.
- New API/executor/migration regressions were observed failing before implementation. Affected backend modules plus fresh-schema/migration checks passed **110/110** (508.205 s); Automations React **27/27** and TypeScript check passed.
- `PRO-04` remains **partial**: no current-version Automation browser flow, live provider failure/revocation outcome, or same-fixture Mutica execution comparison. T09 remains **80 leaves: 67 partial / 6 unassessed / 5 aligned / 2 intentional differences**. No overall percentage, deployment gate, broad suite or T19 gate ran. Evidence: [PRO-04 implementation](mutica-functional-parity/evidence/PRO-04-PROJECT-TASK-AUTOMATION-RECONCILIATION-2026-11-30.md).

## Latest completed bounded batch: `PROJ-CLI-RESOURCE-REMOVE-ACTION-SIGNOFF-01`

- Added Mutica-compatible acceptance of `--output table|json` (the source command accepts but ignores the flag) and moved the success confirmation to stderr. The fixed source comparison covered UUID-prefix resolution, scoped DELETE, 204 handling and its resource-deleted event.
- Focused fake-server checks passed **2/2** (5.534 s). Real CLI→Uvicorn/FastAPI→disposable-MySQL deletion passed **1/1** (34.957 s); the resource row was absent in a fresh session while its Project remained. The cross-project CLI denial test initially caught a numeric-ID resolver regression introduced in the preceding update batch; after forwarding absent/ACL-hidden numeric IDs to the scoped endpoint, it passed **1/1** (30.879 s). Typed update mapping and type-preflight fake checks then passed **2/2**.
- Reused frozen evidence for queued cancellation, running stop/heartbeat, profile-bound runs, owner/member/public/admin/scoped-PAT permissions, event ACL/redaction and delete-transaction rollback. The resource remove action is formally signed off as **10/10** project CLI actions. The action-level count does not close PRO-03 or any T09 leaf.
- Python compilation, whitespace/newline checks and the ledger consistency checker passed; the 80-leaf distribution remains **67 partial / 6 unassessed / 5 aligned / 2 intentional differences**. No broad suite, browser, deployment or T19 gate ran. See [resource remove sign-off](mutica-functional-parity/evidence/PROJ-CLI-RESOURCE-REMOVE-ACTION-SIGNOFF-2026-11-30.md).

## Previous completed bounded batch: `PRO-04-PROJECT-TASK-AUTOMATION-RECONCILIATION-01`

- Compared only Mutica's project task and Autopilot association with frozen AgentFlow project task/Scene evidence. Reused `CORE-PRIMARY-01`, `CORE-BROWSER-01`, Project assignment browser records and task UI evidence; no tests or browser flows were rerun.
- **Decision: PRO-04 remains partial.** Mutica `create_issue` Autopilot persists the current project on the generated issue; `run_only` claim resolves project context. AgentFlow has project tasks and a separate Project→Scene extension, but `Automation` has no `project_id` and `_ensure_automation_task` omits it from generated WorkItems.
- Finite gaps: optional Automation→Project binding with same-workspace/project-use authorization and dispatch-time reauthorization; propagate/read back project for both execution modes; UI path; failure/revoke and real runtime outcome; same-fixture Mutica comparison. General schedule/webhook/recovery remains AUTO-03. Evidence: [PRO-04 reconciliation](mutica-functional-parity/evidence/PRO-04-PROJECT-TASK-AUTOMATION-RECONCILIATION-2026-11-30.md).
- No app code changed, no test/browser/deployment/T19 gate ran, and the T09 distribution remains **80 leaves: 67 partial / 6 unassessed / 5 aligned / 2 intentional differences**. PRO-03 also remains partial with the gaps recorded in its reconciliation. The broader 403-vs-404 assertion failure remains open and separate.

## Latest completed bounded batch: `PRO-03-PROJECT-RESOURCE-BROWSER-ATTACH-AND-RUN-01`

- Reused the isolated Codex `gpt-6-luna` API-harness Git/local-directory runs and frozen resource CRUD/RBAC evidence. Browser plugin was unavailable; temporary Playwright + Chromium exercised current Vite `5173` → backend `8000`. Real DSh `0.1.3-alpha.2` was used, per the runtime preference. Browser attached a Git repository, created/assigned a project task, and observed a successful DSh patch (147 bytes; README only; no push). It then attached an executor-bound local directory in `worktree` mode and observed another successful patch (202 bytes); source branch, file and dirty status were unchanged.
- The first Git run exposed AgentFlow passing unsupported DSh `--json`; timeline confirmed no files changed. TDD regression test was red before the code change and **1/1 green** after removing the flag. The same browser task was retried successfully. The local worktree run succeeded first try.
- Screenshots, exact run/task/resource IDs, and acceptance boundaries are in [PRO-03 browser acceptance](mutica-functional-parity/evidence/PRO-03-PROJECT-RESOURCE-BROWSER-ATTACH-AND-RUN-2026-11-30.md). Temporary test Project, tasks, Agent, and executor were deleted/revoked; DSh daemon stopped.
- `scripts/check_mutica_acceptance_ledger.py` confirms **80 unique leaves: 67 partial / 6 unassessed / 5 aligned / 2 intentional differences** and matching task summary. The separate `check_evidence.py --task T09` scan was interrupted after it recursively reported permission blockers under an existing T02 raw nested checkout/`.venv`; it is not counted as a passing gate.
- `PRO-03` remains **partial**: credential rotation/revocation contract and paired post-binding revoke → next-run denial / in-flight stop are still open. T09 remains **80 leaves: 67 partial / 6 unassessed / 5 aligned / 2 intentional differences**. No leaf/count promotion, broad suite, deployment, or T19 gate ran.

## Next bounded batch: `PRO-03-RESOURCE-EXECUTOR-REVOCATION-PAIR-01`

- Verify only the resource-specific revocation pair with disposable MySQL and real DSh: (1) revoke a bound executor before a new resource-backed task and prove dispatch is denied/never claimed; (2) revoke the executor while a controlled resource-backed run is in flight and prove the documented stop/fencing behavior while preserving already returned output. Reuse the new Git/local-directory browser evidence and all frozen executor ACL/queue tests.
- Do not rerun the successful browser Git/local-directory flows, resource CRUD/RBAC suites, project CLI action signoffs, or broad frontend/backend suites. No Codex fallback. If DSh cannot start due upstream auth/quota, capture the exact failure and stop this batch.
- Credential rotation remains separately unresolved: Mutica has no credential entity or rotation API, while AgentFlow rejects inline-password URLs. First adjudicate this as an explicit contract difference against current product scope; do not invent a credential store within the executor-revocation batch. Do not promote PRO-03 unless the pair and credential disposition meet the leaf criteria. Timebox: at most four active hours.

## Latest completed bounded batch: `PROJ-CLI-RESOURCE-ADD-ACTION-SIGNOFF-01`

- Signed off `project resource add` as the eighth of ten project CLI actions. Fixed Mutica CLI/API source comparison covered typed refs, validation order, JSON/table shape, persistence-only semantics, mutation roles, failure statuses, events and task-claim timing.
- Found and fixed CLI response/validation gaps: JSON add includes Mutica's `resource_type/resource_ref` aliases, omits empty/default typed-ref fields per Mutica's `omitempty` contract, and table mode is exactly `ID / TYPE / REF`; input validation precedes project lookup.
- After aligning the shared typed-ref mapper, focused fake-server add/list tests passed **8/8** (**10.489 s**). Real CLI→Uvicorn→disposable-MySQL integration passed **2/2** (**24.234 s**): Git add under outbound-network/child-process guard and local-directory fresh-session persistence without creating its configured path. Queued/running task preservation on add passed **1/1** (**20.528 s**). Frozen RBAC, error, event delivery/rollback and executor-identity evidence was reused. No whole-project suite, browser, deployment or T19 gate ran.
- Evidence: [resource add action sign-off](mutica-functional-parity/evidence/PROJ-CLI-RESOURCE-ADD-ACTION-SIGNOFF-2026-11-30.md). T09 remains **80 leaves: 67 partial / 6 unassessed / 5 aligned / 2 intentional differences**; no T09 leaf was promoted.

## Previous completed bounded batch: `PROJ-CLI-UPDATE-ACTION-SIGNOFF-01`

- Closed the `project update` action by consolidating its frozen input, field/date semantics, lead resolution, permission, audit/event, execution-context, concurrency and output evidence. Fixed-source review confirmed Mutica project references are UUID/full-prefix only; AgentFlow numeric ID/exact-name references and the accepted owner/explicit `project:write` model are explicit differences.
- The JSON response gap found during sign-off is fixed: `project update --output json` now includes caller-visible `issue_count/done_count` via the existing paginated task-group helper. Counts are fetched before PUT, so an unavailable count service cannot leave a committed mutation behind a failed CLI command. `resource_count`, `title/status` aliases and the Mutica table columns are retained.
- Focused CLI update/output/lead/date tests passed **5/5** in **4.231 s**; the count-preflight no-PUT case passed **1/1** in **0.787 s**. The real CLI→Uvicorn/FastAPI→disposable-MySQL task-count integration passed **1/1** in **23.928 s**, verifying update JSON counts alongside the frozen owner/public ACL list/get matrix.
- `project update` was formally signed off as the seventh project CLI action; current action-level sign-off is **8/10**. No T09 leaf or 80-leaf distribution changed. Evidence: [project update action sign-off](mutica-functional-parity/evidence/PROJ-CLI-UPDATE-ACTION-SIGNOFF-2026-11-30.md). No broad suite, browser, deployment or T19 gate was run.

## Previous completed bounded batch: `PROJ-CLI-UPDATE-OUTPUT-SHAPE-01`

- Scope: align `project update --output json|table` with Mutica's `title/status` fields while preserving AgentFlow's runtime status.
- RED/GREEN: the new fake-server test failed first because JSON omitted `title`; after mapping through `_project_cli_row` and switching the table header from `NAME` to `TITLE`, the update-output and explicit-empty-date tests passed **2/2** (2.688 s).
- JSON now includes Mutica's `title/status` aliases and keeps AgentFlow `name/planning_status`; the runtime `status` is exposed as `runtime_status`. Table mode is `ID / TITLE / STATUS`.
- Evidence: [project update CLI output shape](mutica-functional-parity/evidence/PROJ-CLI-UPDATE-OUTPUT-SHAPE-2026-11-30.md). No action sign-off or T09 leaf/count changed; T09 remains **80 leaves: 67 partial / 6 unassessed / 5 aligned / 2 intentional differences**, project CLI actions remain **6/10**.

## Previous completed bounded batch: `PROJ-CLI-UPDATE-CONCURRENCY-01`

- Scope: determine the result of two concurrent project updates that edit disjoint fields.
- Verification: a new live disposable-MySQL API test holds the first row-locked update, confirms the second request has reached the route but is blocked, then verifies both fields survive after both HTTP 200 responses. Focused case passed **1/1** in **16.512 s**. No production code changed.
- Fixed-source comparison: Mutica reads a full row then its SQL update writes all mutable fields without locking that read; overlapping disjoint patches can overwrite a field. AgentFlow locks the row and applies only present keys. Same-field writes remain last-writer-wins.
- Disposition: preserving disjoint edits is an intentional AgentFlow difference; no optimistic same-field conflict detection is claimed. Evidence: [concurrent project patches](mutica-functional-parity/evidence/PROJ-CLI-UPDATE-CONCURRENCY-2026-11-30.md). No T09 leaf/count or action sign-off changed; 80 leaves remain **67 partial / 6 unassessed / 5 aligned / 2 intentional differences**, project CLI actions remain **6/10**.

## Previous completed bounded batch: `PROJ-CLI-UPDATE-IN-FLIGHT-CONTEXT-01`

- Scope: compare a project-description edit made after a task starts, for both AgentFlow local Provider and remote executor paths.
- Verification: remote claim/heartbeat/late-completion test passed **1/1** against disposable MySQL (15.018 s); a new local blocked-Provider test passed **1/1** against disposable MySQL (14.533 s). In both paths the old prompt snapshot is retained for the run, but its eventual answer is stopped/discarded after the description changes.
- Fixed Mutica source review: `UpdateProject` persists the description and publishes `project:updated`; it contains no active-run invalidation. A daemon receives the description at task claim. Mutica Go tests were not run.
- Disposition: intentional AgentFlow difference. A project description is a prompt input, so AgentFlow fails closed against publishing work produced under stale project instructions. Owners must explicitly retry; a harmless edit can also stop in-flight work.
- Evidence: [in-flight project context change](mutica-functional-parity/evidence/PROJ-CLI-UPDATE-IN-FLIGHT-CONTEXT-2026-11-30.md). No project action sign-off or T09 leaf/count changed; T09 remains **80 leaves: 67 partial / 6 unassessed / 5 aligned / 2 intentional differences**, and project CLI action sign-off remains **6/10**.

## Previous completed bounded batch: `PROJ-CLI-UPDATE-EMPTY-SEMANTICS-01`

- Scope: reconcile explicitly empty `project update` CLI fields with the fixed Mutica command/server behavior.
- RED/GREEN: a new real CLI → Uvicorn/FastAPI → disposable-MySQL case first failed because empty description returned `null`. After the update route preserved explicit empty text while keeping date clearing, the focused test passed **1/1** in **18.010 s**. Response and fresh MySQL readback both show description/icon as `""` and start/due dates as `null`.
- Mutica `Changed()` sends explicitly empty text; its update handler retains empty description/icon and clears empty dates to NULL. AgentFlow omitted fields remain unchanged; `--clear-lead` remains an AgentFlow CLI extension with separate frozen live evidence. Project-create empty normalization was left unchanged.
- Evidence: [explicit-empty update semantics](mutica-functional-parity/evidence/PROJ-CLI-UPDATE-EMPTY-SEMANTICS-2026-11-30.md). No project action sign-off or T09 leaf/count changed; T09 remains **80 leaves: 67 partial / 6 unassessed / 5 aligned / 2 intentional differences**, and project CLI action sign-off remains **6/10**.

## Previous completed bounded batch: `PROJ-CLI-DELETE-ACTION-SIGNOFF-01`

- Scope: reconcile project deletion's authority, history retention, cleanup, response and event behavior against the fixed Mutica contract.
- Frozen evidence reused: real CLI/MySQL owner delete and history retention, member/public denial and 403/404 mapping, scoped-admin permission, durable memory-file cleanup, project-view preference scope, delete-event ACL/replay and the fake-server unique-name/HTTP-204 case. No tests were rerun.
- Decision: Mutica permits workspace owner/admin; AgentFlow permits project owner or explicit `project:delete`. The latter is a deliberate delegated permission and does not let an identity-only admin PAT inherit admin. Integer project IDs, HTTP 200 with a body, the required MemorySpace and ID-only ACL-filtered event are documented differences.
- `project delete` is formally signed off as **6/10**. No T09 leaf/count changed; T09 remains **80 leaves: 67 partial / 6 unassessed / 5 aligned / 2 intentional differences**.
- Evidence: [delete action sign-off](mutica-functional-parity/evidence/PROJ-CLI-DELETE-ACTION-SIGNOFF-2026-11-30.md).

## Previous completed bounded batch: `PROJ-CLI-CREATE-ACTION-CLOSURE-01`

- Scope: align `project create` CLI output and repeated repository normalization, verify bundle rollback on a commit failure, then close the action using the fixed-source comparison and frozen evidence.
- RED/GREEN: new CLI output test failed before the fix because JSON lacked Mutica aliases/counts and the table did not use `TITLE`; the existing bundle-input test failed on empty/padded `--repo` values. After mapping the output through the shared project row and trimming/skipping empty repository values, focused fake-server tests passed **2/2** (2.043 s).
- Real CLI/MySQL: updated create-date roundtrip case passed **1/1** (21.905 s), verifying the response aliases/counts plus persisted dates and invalid-date no-write behavior. Commit-failure case passed **1/1** (15.688 s): after flush, an injected pre-commit exception returns HTTP 500 and a fresh session sees no Project, MemorySpace, bundled resources or project events.
- Reused frozen membership/nonmember authorization, lead resolution, invalid bundled repository rollback, empty-title rejection, successful create/resource event, and event-append rollback evidence. No extra runs of those cases.
- `project create` was signed off as **5/10** at this checkpoint. It remains signed off; the current action total is **6/10** after `project delete`. The 201-vs-200 API response, integer ID, required MemorySpace, PII-safe lead lookup scope, and ID-only ACL-filtered events are explicitly documented differences. No T09 leaf/count changed.
- Evidence: [create action sign-off](mutica-functional-parity/evidence/PROJ-CLI-CREATE-ACTION-SIGNOFF-2026-11-30.md), [output mapping](mutica-functional-parity/evidence/PROJ-CLI-CREATE-OUTPUT-SHAPE-2026-11-30.md), and [commit rollback](mutica-functional-parity/evidence/PROJ-CLI-CREATE-COMMIT-ROLLBACK-2026-11-30.md).

## Previous completed bounded batch: `PROJ-CLI-LIST-EMPTY-01`

- Scope: close the empty-result JSON/table contract for `project list`, then consolidate the already evidenced list action conditions.
- Verification: one focused fake-server test passed **1/1**. An empty project response produces `[]` in JSON mode and a header-only `ID / TITLE / STATUS / LEAD / CREATED` table; both requests retain the configured PAT and workspace header.
- Fixed-source review: Mutica's project list command requests the complete project array without page parameters. AgentFlow's `/api/projects` route also returns all visible rows in one response; its CLI task-count aggregation has its own tested pagination. No project-list pagination change was needed.
- Project list action is now formally signed off as **4/10**; the frozen role, filter, ordering, shape, task-count and security-difference evidence was reused. No T09 leaf/count changed; T09 remains 80 leaves: **67 partial / 6 unassessed / 5 aligned / 2 intentional differences**.
- Evidence: [project list empty-state and action sign-off](mutica-functional-parity/evidence/PROJ-CLI-LIST-ACTION-SIGNOFF-2026-11-30.md), [focused empty-state test](mutica-functional-parity/evidence/PROJ-CLI-LIST-EMPTY-2026-11-30.md).
- The test command was `PYTHONPATH=backend python3 -m unittest backend.tests.test_agentflow_cli_project.ProjectCliTests.test_list_empty_response_is_stable_in_json_and_table_modes -v`. No broad suite, browser run, deployment check or T19 gate was run.

## Previous completed bounded batch: `PROJ-CLI-GET-NUMERIC-EDGE-01`

- Scope: one positive integer ID beyond the database-supported numeric range for `project get`.
- Verification: the focused disposable-MySQL CLI→Uvicorn/FastAPI integration case passed **1/1**. `2**63` returns CLI failure with HTTP 404 and no HTTP 500. The shared test also reasserted its frozen private/public/admin-PAT/missing-ID checks; only the new overflow tuple is new evidence.
- No production code changed. `project get` is formally signed off as **3/10** after consolidating the existing owner/member/public/admin, workspace, identifier, detail-shape and count-scope evidence. No T09 leaf/count changed.
- Evidence: [project get identifier/error mapping](mutica-functional-parity/evidence/PROJ-CLI-GET-ERROR-SHAPE-2026-11-30.md), [project get action sign-off](mutica-functional-parity/evidence/PROJ-CLI-GET-ACTION-SIGNOFF-2026-11-30.md).
- No browser, deployment or T19 gate was run.

## Previous completed bounded batch: `PROJ-CLI-DELETE-VIEW-PREF-01`

- Timebox: maximum one active hour; one project-delete side-effect tuple.
- Frozen evidence reused: Mutica's project-scoped saved-view cleanup was recorded in the project CLI signoff; project deletion and durable cleanup tests were not rerun.
- Verification: real CLI→local Uvicorn/FastAPI→disposable MySQL **1/1 passed**, 13.658 seconds. The target project's preference was removed; another project's, workspace, and personal preference rows were retained exactly.
- Evidence: [project delete view-preference scope](mutica-functional-parity/evidence/PROJ-CLI-DELETE-VIEW-PREF-2026-11-30.md).
- Limits at that checkpoint: this closed only the view-preference persistence tuple; no T09 leaf or count change. Project CLI action remained **0/10**. The delete event and member-denial status were then open and are now covered by the following two batches.

## Previous completed bounded batch: `PROJ-CLI-DELETE-EVENT-01`

- Timebox: maximum two active hours; completed within the bound, one durable project-deletion event slice.
- Frozen evidence reused: `PROJ-EVENT-CLIENT-REFRESH-2026-11-30.md` proves the authenticated cursor, event resume/deduplication, project update ACL and ID-only update payload. `PROJ-CLI-DELETE-HISTORY-LIVE-01` proves normal project deletion/history retention. Neither will be rerun unless the shared contract regresses.
- Implemented: project deletion writes the durable ChangeLog row in the same transaction, before cascade removes project members. Private snapshots contain owner/project members; public snapshots contain workspace members present at deletion. Both database listing and send-time ACL checks require current membership in the snapshot workspace; current admins receive events only from workspaces they still belong to. SSE sanitizes the payload to `{project_id}`. The frontend handles `project:deleted` using the existing cursor, deduplication, and project-refresh callback.
- RED/GREEN: before production changes, the MySQL route test errored because no delete ChangeLog row existed and the frontend test received only the initial snapshot callback. After implementation, both focused cases passed.
- Verification: disposable MySQL AuthHarness/Uvicorn tests — **8/8 passed**, 32.234 seconds, covering the new private/public deletion event and ACL snapshot, update-stream visibility, cursor/resync/revocation, and normal project deletion/view-preference regressions. Frontend `npm test -- --run src/__tests__/project-events.test.ts` — **3/3 passed**; `npm run typecheck` passed. Changed Python files compiled; scoped `git diff --check` passed; ledger checker reports **80 unique leaves: 67 partial / 6 unassessed / 5 verified aligned / 2 verified intentional difference**, task summary matches.
- Evidence: [project delete event ACL and replay](mutica-functional-parity/evidence/PROJ-CLI-DELETE-EVENT-2026-11-30.md).
- Limits: no offline/online browser or deployment health run; those remain T19 gates. No T09 leaf/count or project CLI formal signoff change; project CLI remains **0/10**.
- Out of scope: project create/resource event parity, member-denial HTTP code difference, offline/online browser run, deployment health, whole-project gates, T09 leaf promotion, and project CLI formal signoff. Those are separate batches or T19 gates.
- Follow-up: the same-workspace denial status difference was closed in the subsequent `PROJ-CLI-DELETE-DENIAL-STATUS-01` batch below.

## Previous completed bounded batch: `PROJ-CLI-DELETE-DENIAL-STATUS-01`

- Timebox: maximum one active hour; completed within the bound, one same-workspace delete-denial response tuple.
- Frozen evidence reused: the fixed Mutica `DeleteProject` calls `requireWorkspaceRole(..., "owner", "admin")`, whose unauthorized workspace-member response is HTTP 403. Existing AgentFlow real CLI tests already prove the private ProjectMember denial and public-reader denial cause no deletion side effects, and cross-workspace numeric IDs remain 404; update only their expected status where the Mutica caller context matches.
- Implemented: an existing project in the caller's selected workspace returns 403 when the caller is neither owner nor explicitly authorized by `project:delete`. Missing and cross-workspace project IDs still return 404. Owner deletion and scoped-admin authorization are unchanged.
- RED/GREEN: both updated real-CLI cases initially received HTTP 404 where Mutica specifies 403. After the route change, focused acceptance passed.
- Verification: real CLI identity-PAT→Uvicorn/FastAPI→disposable MySQL **3/3 passed**, 16.760 seconds. Same-workspace private ProjectMember and public reader received 403 with all target data retained; cross-workspace numeric ID stayed 404; identity-only admin PAT remained denied with 403 while explicitly scoped admin PAT deletion succeeded. Changed Python files compiled; scoped `git diff --check` passed; ledger checker reports **80 unique leaves: 67 partial / 6 unassessed / 5 verified aligned / 2 verified intentional difference**, task summary matches.
- Evidence: [project delete denial status](mutica-functional-parity/evidence/PROJ-CLI-DELETE-DENIAL-STATUS-2026-11-30.md).
- Limits: no T09 leaf/count or project CLI formal signoff change; project CLI remains **0/10**. No frontend/browser/deployment tests were applicable or run.
- Out of scope: project role redesign, other project mutations, T09 leaf promotion, project CLI formal signoff, browser/deployment checks, and T19.

## Previous completed bounded batch: `PROJ-CLI-GET-ACL-REDACTION-01`

- Timebox: maximum one active hour; one project-detail lookup/visibility slice.
- Frozen evidence reused: the real ten-action CLI/MySQL flow already proves owner lookup by unique name and ProjectMember lookup by numeric ID; the real public-reader CLI case proves a public project can be retrieved; the fake-server suite already proves unique and ambiguous name resolution. Do not rerun those tests unless the shared contract changes.
- Acceptance result: the missing public-detail redaction and cross-workspace numeric-ID denial are now verified at the real CLI boundary; no production code change was needed.
- Contract: owner and ProjectMember can read the project details within the selected workspace. An explicit public reader may read a public project but must not receive owner/lead/Agent/workflow/scene identifiers, resource URL/ID/executor/creator, local path or private memory owner. A project ID in another workspace remains HTTP 404. Keep existing name resolution behavior.
- Implemented acceptance: extended `ProjectResourceApiTests.test_project_cli_delete_denies_public_viewer_and_cross_workspace_identity` with a local-directory resource, sensitive project relationships, and precise real-CLI redaction/cross-workspace assertions. Reused the ten-action owner-name/member-ID live flow and ambiguous-name fake-server evidence; no resolver or serializer changes were needed.
- Verification: disposable MySQL real CLI→Uvicorn/FastAPI **1/1 passed**, 12.533 seconds. Public response omitted owner/lead/Agent/workflow/scene identifiers, memory owner, resource IDs/executor/creator, URLs, and local path while retaining only `path_configured`; cross-workspace `project get` returned HTTP 404. Changed test compiled; scoped diff and ledger checks passed.
- Evidence: [project detail CLI ACL and redaction](mutica-functional-parity/evidence/PROJ-CLI-GET-ACL-REDACTION-2026-11-30.md).
- Limits: this verifies the public/foreign-workspace slice and reuses named owner/member/name evidence; admin/detail malformed-ID matrices and exact Mutica response-shape comparison remain open. No T09 leaf/count or project CLI formal signoff change; project CLI remains **0/10**.
- Out of scope: project-list filters/pagination, project response shape redesign, public visibility policy changes, project CLI action signoff, T09 leaf promotion, browser/deployment, and T19.

## Previous completed bounded batch: `PROJ-CLI-LIST-FILTER-01`

- Timebox: maximum one active hour; one project CLI status-filter and ordering slice.
- Frozen evidence reused: `PROJ-CLI-STATUS-RBAC-2026-11-30.md` verifies all five planning status values remain independent from runtime status and includes matching/nonmatching CLI filters. Existing project list isolation tests prove workspace/visibility scoping. Those passing matrices will not be rerun.
- Fixed Mutica contract: `runProjectList` passes `--status` as the `status` query and `ListProjects` orders by `created_at DESC`. AgentFlow intentionally keeps runtime `status` separate and maps the CLI's same five lifecycle values to `planning_status`; its route currently orders by `updated_at DESC`, so CLI list order differs from Mutica after edits.
- Implemented: CLI `project list` sorts its returned rows by `created_at DESC`; API/UI list ordering and visibility are unchanged. `--status` continues to filter `planning_status`, keeping runtime `status` independent.
- RED/GREEN: the new real CLI→Uvicorn→disposable MySQL test first failed with actual ID order `[1, 2, 3, 4, 5]` versus expected creation-time order `[5, 4, 3, 2, 1]`. After the CLI-only sort, the same test passed, including exact results for all five planning-status filters with varied runtime statuses.
- Verification: focused MySQL-backed real CLI case **1/1 passed**, 12.507 seconds. The frozen `PROJ-CLI-STATUS-RBAC-2026-11-30.md` filter/RBAC evidence and existing project-list visibility evidence were reused without rerun.
- Evidence: [project CLI list ordering and status filters](mutica-functional-parity/evidence/PROJ-CLI-LIST-FILTER-2026-11-30.md).
- Limits: project-list ACL role matrix, public-row list redaction, response shape/count differences, and full project CLI signoff remain open. No T09 leaf/count or formal project CLI signoff change; project CLI remains **0/10**.
- Out of scope: project-list role matrix and public redaction, mutation status transitions, full project CLI signoff, T09 promotion, browser/deployment, and T19.
- Follow-up: the list visibility/redaction matrix was completed in `PROJ-CLI-LIST-ACL-01` immediately below; its results reuse this ordering/filter evidence.

## Previous completed bounded batch: `PROJ-CLI-LIST-ACL-01`

- Timebox: maximum one active hour; one project-list visibility/redaction slice.
- Frozen evidence reused: project get real-CLI evidence covers public detail redaction and cross-workspace denial; project API tests cover workspace list isolation; the just-completed CLI list test covers all planning filters and creation-time ordering. Do not rerun those cases.
- Acceptance result: a real CLI→Uvicorn→disposable MySQL test passed **1/1**, 11.751 seconds. Alice as owner saw her private, unshared and public projects. Bob saw the private project where he is an explicit ProjectMember and the public project; he did not see Alice's unshared private project. A project in Bob's other workspace remained hidden even though Alice was explicitly added as its ProjectMember, confirming workspace scoping takes precedence. Bob's public row omitted owner/lead IDs and its resource URL/ID/executor/creator; Alice retained full owner data and repository URL.
- No production change was needed. The test verifies AgentFlow's intended project-member/public visibility boundary at the CLI. Mutica's workspace-member access axis still differs and remains an explicit contract adjudication item; this test does not promote a T09 leaf.
- Evidence: [project CLI list visibility and public redaction](mutica-functional-parity/evidence/PROJ-CLI-LIST-ACL-2026-11-30.md).
- Out of scope: workspace membership bypass, project ACL policy redesign, API/UI order, pagination/count redesign, T09 promotion, full action signoff, browser/deployment and T19.
## Previous completed bounded batch: `PROJ-CLI-LIST-SHAPE-01`

- Fixed Mutica source: `runProjectList` prints the JSON `projects` array (dropping API `total`) and a table with `ID/TITLE/STATUS/LEAD/CREATED`; `ListProjects` returns rows with `issue_count`, `done_count` and `resource_count`. Its source SHA is recorded in the project CLI signoff.
- Implemented only at the CLI presentation boundary: JSON remains a list and drops `total`; adds Mutica-facing `title` from `name`, maps `status` to `planning_status`, preserves the former runtime value as `runtime_status`, maps `lead_kind` to `lead_type`, and derives `resource_count` from the existing `resources` array. Original AgentFlow fields stay present. The default table now shows `ID/TITLE/STATUS/LEAD/CREATED`, typed lead display, and the calendar portion of `created_at`. API/UI behavior is unchanged.
- RED/GREEN: consumer-output test first failed because JSON lacked `title` and returned runtime `status`; after alias implementation it exposed missing `resource_count`, then typed lead display. All are now asserted and pass. No count envelope regression: fixture API `total=99` still yields only its two project rows, matching Mutica CLI behavior.
- Verification: AgentFlow project CLI tests **20/20 passed**, 15.532 seconds; real CLI→Uvicorn→disposable MySQL status/filter/order case **1/1 passed**, 13.443 seconds; public visibility/redaction case **1/1 passed**, 12.745 seconds. Existing role/filter and visibility evidence was rerun only because the CLI JSON output contract changed.
- Evidence: [project CLI output shape](mutica-functional-parity/evidence/PROJ-CLI-LIST-SHAPE-2026-11-30.md).
- Limits: Mutica JSON's `issue_count`/`done_count` have no AgentFlow equivalents yet. AgentFlow task statuses are workspace-configurable and task visibility is ACL-filtered, so terminal-count semantics need their own bounded decision and evidence. Project IDs remain integer in AgentFlow and UUID in Mutica; full JSON row parity and project CLI signoff are not claimed. T09 leaf/count unchanged; project CLI remains **0/10**.
- Next: `PROJ-CLI-LIST-TASK-COUNTS-01` — define which visible `WorkItem` rows count as project total/done using AgentFlow's configured terminal statuses, then add a visibility-safe aggregate and exact CLI JSON evidence. Reuse all list presentation/filter/ACL evidence.

## Previous completed bounded batch: `PROJ-CLI-LIST-TASK-COUNTS-01`

- Timebox: maximum one active hour; project-list task summary counts only. Completed within the bound.
- Fixed Mutica contract: `issue_count` is all project issues and `done_count` counts status keys returned by the workspace terminal-status catalog; counts are attached to each list JSON row. AgentFlow uses `WorkItem` and per-workspace status categories instead.
- Chosen AgentFlow mapping: `issue_count` counts persisted project WorkItems, including archived rows, visible under the same task ACL as `/api/tasks`; `done_count` is the subset whose active workspace catalog category is `done` or `closed`. Public-only project readers receive counts only for tasks they can independently read. This avoids exposing hidden task counts.
- Implemented: `/api/tasks/groups?group_by=project_status` aggregates through `_filtered_task_query`, so existing workspace/task ACL filters apply. The CLI pages the aggregate results, then adds `issue_count/done_count` to each visible project JSON row without per-project requests. Archived WorkItems are included; `done_count` uses active catalog rows categorized `done` or `closed`.
- RED/GREEN: CLI output initially lacked counts in both fake-server and real MySQL acceptance; exact expected values were absent. After adding the grouped API path and CLI aggregation, the fake pagination/zero-default case and the real acceptance passed.
- Verification: AgentFlow project CLI suite **21/21 passed**, 17.101 seconds. Disposable MySQL CLI→Uvicorn→FastAPI **3/3 passed**, 19.909 seconds: count/terminal-status/task-ACL semantics, creation-time/status-filter regression, and public-row redaction regression. These three are the final count-batch command results; no full suite was run.
- Evidence: [project CLI task counts](mutica-functional-parity/evidence/PROJ-CLI-LIST-TASK-COUNTS-2026-11-30.md).
- Limits: ACL-filtered WorkItem counts intentionally avoid exposing tasks the caller cannot read, while Mutica's count scope is its workspace issue list; this mapping still needs explicit crosswalk adjudication. Integer AgentFlow project IDs versus Mutica UUIDs also remain. No T09 leaf/count change; project CLI action signoff remains **0/10**. No browser/deployment/T19 gate was run.
- Out of scope: task table columns, project task-detail UI, project list pagination policy, full project CLI signoff/T09 promotion, browser/deployment and T19.

## Previous completed bounded batch: `PROJ-CLI-LIST-ADMIN-SCOPE-01`

- Scope: one project-list authorization tuple, comparing authenticated admin session visibility with admin PAT visibility through the real CLI.
- Fixed Mutica source: `/api/projects` is inside the workspace-member route group and `ListProjects` filters by workspace, without per-project visibility filtering. AgentFlow applies private project ACLs; a normal admin session bypasses those within its workspace, while PAT request identities are demoted to user and do not inherit that admin bypass.
- Acceptance: disposable MySQL CLI→Uvicorn/FastAPI **1/1 passed**, 11.672 seconds. Root's authenticated admin session listed Alice's private and Bob's public project. Root's CLI PAT with `project:read` listed only the public project; the private ID was absent.
- No production change. The admin-PAT boundary is recorded as an intentional security difference, consistent with private-project ACLs and non-escalating PATs. Evidence: [admin PAT list visibility](mutica-functional-parity/evidence/PROJ-CLI-LIST-ADMIN-SCOPE-2026-11-30.md).
- Limits: no T09 leaf/count change; project CLI action remains **0/10**. The complete project list visibility/count/identifier/response contract is still open. No browser, deployment or T19 check.

## Latest completed bounded batch: `PROJ-CLI-GET-ADMIN-PAT-01`

- Scope: one `project get` authorization tuple, reusing frozen list admin-PAT and public redaction/cross-workspace evidence.
- Fixed Mutica source: `GET /api/projects/{id}` is inside the workspace-member route group and looks up by ID plus workspace ID without per-project visibility filtering. AgentFlow uses `_filter_visible`; an admin session bypasses visibility within its workspace, while PAT identities are demoted and do not inherit that admin bypass.
- Acceptance: disposable MySQL real CLI→Uvicorn→FastAPI **1/1 passed**, 13.349 seconds. Admin session read private/public details (200); `project:read` admin PAT returned 404 for private and missing IDs, and read public JSON without `owner_id`.
- No production code changed. The PAT/private-project boundary is recorded as an intentional security difference. Evidence: [admin PAT project detail](mutica-functional-parity/evidence/PROJ-CLI-GET-ADMIN-PAT-2026-11-30.md).
- Limits: no T09 leaf/count change; project CLI remains **0/10**. Identifier parsing, full Mutica detail shape, and other project-get role/error tuples remain open. No browser/deployment/T19 check.

## Previous completed bounded batch: `PROJ-CLI-GET-ERROR-SHAPE-01`

- Timebox: maximum one active hour; one identifier/error-path comparison for `project get`.
- Fixed Mutica behavior: CLI accepts full UUIDs or valid UUID prefixes; malformed/short prefixes fail before a project detail request. A full but nonexistent UUID reaches the API and returns 404. AgentFlow uses positive integer IDs and exact project names; zero is rejected locally, unknown names resolve through the visible project list, and a missing positive numeric ID reaches the API and returns 404.
- Acceptance: project CLI fake-server suite **23/23 passed**. New cases prove numeric zero is rejected before network I/O and `not-a-uuid` is treated as an exact name, causing only a visible-project list read and no detail GET. The real MySQL missing-numeric-ID 404 evidence from `PROJ-CLI-GET-ADMIN-PAT-01` was reused.
- Implementation decision: project ID schemes are an architectural difference. Preserve AgentFlow's numeric IDs and name lookup; record the tested input/error mapping rather than introducing UUID parsing or an unrelated identifier migration.
- Evidence: [project get identifier/error mapping](mutica-functional-parity/evidence/PROJ-CLI-GET-ERROR-SHAPE-2026-11-30.md). No production code changed; no T09 leaf/count change; project CLI remains **0/10**. Mutica Go tests, full response shape, browser/deployment and T19 were not run.

## Latest completed bounded batch: `PROJ-CLI-GET-RESPONSE-SHAPE-01`

- Timebox: maximum one active hour; project detail CLI JSON/table presentation only.
- Fixed Mutica contract: JSON returns `ProjectResponse` with title/status/lead and issue/done/resource counts; table columns are `ID/TITLE/STATUS/LEAD/DESCRIPTION`. Resource contents stay in the subcollection; when resources exist, CLI prints a stderr breadcrumb while leaving JSON stdout parseable.
- Implemented: detail JSON uses shared title/status/lead/resource aliases, preserves runtime state separately, adds ACL-visible task counts in JSON mode, and retains AgentFlow-specific fields. Table mode now prints the Mutica columns and mapped planning status with typed lead; resource breadcrumbs go to stderr.
- RED/GREEN: fake tests first failed on missing JSON aliases/counts and table columns; initial implementation then exposed the runtime-status table bug, which is fixed. Project CLI fake suite **25/25 passed**, 19.421 seconds. Real MySQL CLI `project get` admin/public/redaction case **1/1 passed**, 13.358 seconds. The real ACL/terminal-count case now covers both list and get; **1/1 passed**, 12.596 seconds, owner counts `(3,2)` and public-reader counts `(1,0)`.
- Evidence: [project get detail JSON/table shape](mutica-functional-parity/evidence/PROJ-CLI-GET-RESPONSE-SHAPE-2026-11-30.md).
- Limits: no T09 leaf/count change; project CLI action remains **0/10**. Raw JSON key-set equality is intentionally not claimed because AgentFlow-specific resources/memory/requirement fields remain additive. Count-scope adjudication and remaining role/error matrices remain open. No Mutica Go/browser/deployment/T19 gates.

## Previous completed bounded batch: `PROJ-CLI-DELETE-DURABLE-UNLINK-01`

- Timebox: maximum one active hour; reuse existing workspace-file cleanup mechanism.
- Frozen evidence reused: `PROJ-CLI-DELETE-UNLINK-FAILURE-01` established the orphan-file failure behavior; existing workspace deletion test already proves the cleanup service retries failed unlink. No unrelated delete matrices were rerun.
- Implementation: project deletion now records `WorkspaceFileCleanup` intents in the same DB transaction as deleting project/document rows, then attempts immediate cleanup. Failed paths remain pending for the existing worker. No schema or migration change.
- Verification: real CLI→local Uvicorn/FastAPI→disposable MySQL failure/retry path **1/1 passed** in 11.111 seconds; directly affected normal-path deletion regression **1/1 passed** in 12.808 seconds. A first normal-path attempt found only a test-fixture root mismatch; both route and cleanup service now share the temporary upload root, and the focused rerun passed.
- Evidence: [durable project memory-file cleanup](mutica-functional-parity/evidence/PROJ-CLI-DELETE-DURABLE-UNLINK-2026-11-30.md).
- Limits: cleanup retry service function was invoked directly in the test; background-loop startup remains a T19 gate. No T09 leaf promotion or count change; project CLI action remains **0/10**. Project-view, delete-event, and member-denial status differences remain open.

## Previous completed bounded batch: `PROJ-CLI-DELETE-UNLINK-FAILURE-01`

- Timebox: maximum one active hour; one post-commit cleanup-failure tuple.
- Frozen evidence reused: `PROJ-CLI-DELETE-HISTORY-LIVE-01` proves normal-path memory-file removal and DB cleanup; `PROJ-CLI-DELETE-ADMIN-LIVE-01` proves project/resource/MemorySpace deletion and unrelated-row isolation. Those cases were not rerun.
- Verification: real CLI→local Uvicorn/FastAPI→disposable MySQL injected `OSError` after commit. CLI returned success, DB Project/MemorySpace/MemorySpaceDocument rows were gone, the physical file remained, and no `WorkspaceFileCleanup` intent existed. Final focused test **1/1 passed**, 12.598 seconds.
- Finding at that point: project delete had no retry intent. Existing `WorkspaceFileCleanup` and its background retry loop were selected to close the durable-cleanup gap without a new schema; `PROJ-CLI-DELETE-DURABLE-UNLINK-01` is completed above.
- Evidence: [post-commit unlink failure behavior](mutica-functional-parity/evidence/PROJ-CLI-DELETE-UNLINK-FAILURE-2026-11-30.md).
- Limits: no T09 leaf promotion or count change; project CLI action remains **0/10**. Project-view, delete-event and member-denial status differences remain open.

## Previous completed bounded batch: `PROJ-CLI-DELETE-ADMIN-LIVE-01`

- Timebox: maximum one active hour; one vertical slice only.
- Scope: validate explicit `project:delete` authority for a global admin PAT without restoring admin role bypass, using the real CLI; prove target cleanup and no effect on an unrelated project.
- Frozen evidence reused: `PROJ-CLI-DELETE-HISTORY-LIVE-01` proves owner deletion lifecycle and member denial; `PROJ-CLI-DELETE-PUBLIC-CROSSWORKSPACE-01` proves public-reader and cross-workspace denial. Those passing cases were not rerun.
- RED: before the production change, the new scoped-admin CLI test returned HTTP 404, because PAT auth deliberately demotes role to `user` and the delete route checked only owner/admin role.
- Fix: project deletion now permits the owner or a caller with explicit `project:delete`, scoped to the selected workspace. Identity-only admin PAT remains denied. No other project authorization path changed.
- Final verification: disposable MySQL real CLI→local Uvicorn/FastAPI→MySQL **1/1 passed**, 12.242 seconds. Identity-only PAT denial left target rows unchanged; scoped admin deleted target Project/ProjectResource/MemorySpace; Bob's unrelated Project/ProjectResource/MemorySpace remained.
- Final checks: `py_compile` for changed route/test passed; scoped `git diff --check` passed; all seven touched source/evidence/doc files passed trailing-whitespace and final-newline checks; ledger checker reports **80 unique leaves: 67 partial / 6 unassessed / 5 verified aligned / 2 verified intentional difference**, with matching task summary.
- Evidence: [scoped-admin CLI delete](mutica-functional-parity/evidence/PROJ-CLI-DELETE-ADMIN-LIVE-2026-11-30.md).
- Limits: no T09 leaf promotion or count change; project CLI action remains **0/10**. Project-member denial status (404 vs Mutica 403), project-view outcome, delete event parity, and post-commit file-unlink failure remain open. No Mutica Go tests or T19 gates were run.
- `PROJ-CLI-DELETE-UNLINK-FAILURE-01` was queued at that time and is completed above.

## Previous completed bounded batch: `PROJ-CLI-DELETE-PUBLIC-CROSSWORKSPACE-01`

- Scope: prove a public reader cannot delete and a different-workspace identity cannot delete by numeric project ID through the real CLI.
- Verification: Bob's CLI `project get` for Alice's public project succeeded; his delete returned HTTP 404. Alice's CLI delete of Bob's project in another workspace also returned HTTP 404. Both Project, ProjectResource and MemorySpace rows remained unchanged. Disposable MySQL real CLI **1/1 passed** in 13.218 seconds.
- Final checks: changed test module compiled, scoped `git diff --check` passed, evidence whitespace is clean, and the T09 ledger checker confirms **80 unique leaves** with matching task summary.
- Evidence: [public and cross-workspace delete denial](mutica-functional-parity/evidence/PROJ-CLI-DELETE-PUBLIC-CROSSWORKSPACE-2026-11-30.md).
- Limits: no production code changed; owner/member lifecycle was reused from the previous batch. Admin deletion, delete event/view parity and file cleanup failure remain open; T09 counts and project CLI action signoff remain unchanged.
- The next batch queued at that point, `PROJ-CLI-DELETE-ADMIN-LIVE-01`, is completed above.

## Previous completed bounded batch: `PROJ-CLI-DELETE-HISTORY-LIVE-01`

- Scope: validate real CLI project deletion for owner/member authorization, task/chat retention, project resource/memory cleanup and normal file removal.
- Verification: disposable MySQL real CLI PAT → Uvicorn/FastAPI → MySQL **1/1 passed**. Project member Bob received HTTP 404 and all linked rows/file remained. Owner Alice then deleted: WorkItem and Conversation survived with project references cleared; project/member/resource/MemorySpace/entry/document/chunk rows and the normal-path memory file were removed. Test duration **12.766 seconds**.
- Fixed Mutica source comparison: issue project references use `ON DELETE SET NULL`; delete handler clears chat context; project resources cascade. AgentFlow's tested task/chat retention and resource cascade align at the relationship level. Response code, delete event, view and MemorySpace file-cleanup differences remain open; this is not a parity signoff.
- Final checks: changed MySQL test module compiled, scoped diff check passed, evidence whitespace is clean, and the ledger checker confirms **80 unique leaves** with the task summary matching.
- Evidence: [project CLI delete lifecycle](mutica-functional-parity/evidence/PROJ-CLI-DELETE-HISTORY-LIVE-2026-11-30.md).
- Limits: no injected file cleanup failure, public/cross-workspace/admin matrix, Mutica Go test, or full project CLI/T09 signoff.
- Next at that point: prove a public project reader and a cross-workspace identity cannot delete by numeric ID. Completed in `PROJ-CLI-DELETE-PUBLIC-CROSSWORKSPACE-01` above.

## Previous completed bounded batch: `PROJ-CLI-CREATE-EMPTY-TITLE-01`

- Scope: ensure an explicitly empty project title is rejected locally before any API request.
- Verification: request-counting fake HTTP server + real CLI subprocess. `--title ""` returned code 1 with `项目标题不能为空`; server request count was zero. Result: **1/1 passed** in 0.503 seconds.
- Final checks: changed Python acceptance modules compiled, scoped `git diff --check` passed, new test/evidence files have clean whitespace, and the T09 ledger checker passed with **80 unique leaves** and matching summary.
- Evidence: [empty-title CLI validation](mutica-functional-parity/evidence/PROJ-CLI-CREATE-EMPTY-TITLE-2026-11-30.md).
- Limits: no production code changed. Server-side callers bypassing the CLI are outside this tuple; project CLI action signoff and T09 counts are unchanged.
- Next at that point: use the real CLI to delete a project linked to task/chat/resource/memory data, with a member denial followed by owner delete. Completed in `PROJ-CLI-DELETE-HISTORY-LIVE-01` above.

## Previous completed bounded batch: `PROJ-CLI-CREATE-WORKSPACE-PAT-01`

- Scope: prove explicit workspace selection does not let a non-member create projects via the CLI.
- Verification: Alice identity-only PAT subprocess → local Uvicorn/FastAPI → disposable MySQL, targeting an existing Bob-only workspace and including a valid repo. API returned HTTP 404; Project, MemorySpace, and ProjectResource counts stayed unchanged. Result: **1/1 passed** in 11.240 seconds.
- Evidence: [project CLI create workspace authorization](mutica-functional-parity/evidence/PROJ-CLI-CREATE-WORKSPACE-PAT-2026-11-30.md).
- Limits: no production code changed. This closes only the non-member workspace tuple; create action/T09 signoff and counts remain unchanged.
- Next at that point: reject `--title ""` before any HTTP request. Completed in `PROJ-CLI-CREATE-EMPTY-TITLE-01` above.

## Previous completed bounded batch: `PROJ-CLI-CREATE-DATES-LIVE-01`

- Scope: verify create-time start/due date mapping and invalid-date rejection through the real CLI and database.
- Verification: authenticated CLI PAT subprocess → local Uvicorn/FastAPI → disposable MySQL. Valid dates matched in the create response, subsequent CLI `project get`, and persisted MySQL `date` values. Impossible due date returned HTTP 400; only the valid project and its MemorySpace were added. Result: **1/1 passed** in 11.953 seconds.
- Evidence: [project CLI create dates](mutica-functional-parity/evidence/PROJ-CLI-CREATE-DATES-LIVE-2026-11-30.md).
- Limits: no production code changed; lead-name, bundled rollback, and broad ten-action tests were not rerun. Project CLI signoff remains 0/10 and T09 counts are unchanged.
- Next at that point: use a non-admin PAT against a workspace without caller membership and prove CLI create denial has no database effects. Completed in `PROJ-CLI-CREATE-WORKSPACE-PAT-01` above.

## Previous completed bounded batch: `PROJ-CLI-CREATE-BUNDLE-ATOMIC-01`

- Scope: exercise the real CLI failure path for a bundled project create where the first repository is valid and the next is invalid.
- Verification: authenticated CLI PAT subprocess → local Uvicorn/FastAPI → disposable MySQL. CLI returned HTTP 400; Project, MemorySpace, and ProjectResource counts stayed at baseline, and the attempted project/derived MemorySpace names were absent. Result: **1/1 passed** in 11.732 seconds.
- Existing direct-API bundled rollback test was inspected and reused as evidence of the route-level tuple; this test adds the actual CLI boundary and the resource-row assertion.
- `py_compile` for the changed MySQL acceptance module, scoped `git diff --check`, new test/evidence whitespace check, and the T09 ledger consistency checker passed.
- Evidence: [project CLI bundled-create rollback](mutica-functional-parity/evidence/PROJ-CLI-CREATE-BUNDLE-ATOMIC-2026-11-30.md).
- Limits: only invalid repository URL after one valid bundled repo was exercised. No production code changed; name-resolution tests were not rerun. Project CLI and T09 signoff/counts remain unchanged.
- Next at that point: prove `project create --start-date --due-date` through real CLI→Uvicorn→MySQL, with invalid-date rejection. Completed in `PROJ-CLI-CREATE-DATES-LIVE-01` above.

## Previous completed bounded batch: `PROJ-CLI-CREATE-LEAD-LIVE-01`

- Scope: prove the already-implemented shared lead-name resolver through real project creation and ensure rejected names create no project or MemorySpace.
- Verification: real CLI PAT subprocess → local Uvicorn/FastAPI → disposable MySQL. Exact member name and unique partial Agent name each persisted their `lead_kind/lead_id`, and each project had one MemorySpace. A same-name member/Agent collision and a missing name both failed before mutation; final Project and MemorySpace counts were baseline +2 only. Result: **1/1 passed** in 13.439 seconds.
- Evidence: [project create lead-name live acceptance](mutica-functional-parity/evidence/PROJ-CLI-CREATE-LEAD-LIVE-2026-11-30.md).
- Limits: no production code changed, so the passing fake-server resolver suite and update-name MySQL integration were reused. Full project-create field/resource/role matrix, T09 leaf signoff, and project CLI action signoff remain open; counts remain unchanged.
- Next at that point: prove an invalid bundled repo through real CLI leaves no Project/MemorySpace/ProjectResource rows. Completed in `PROJ-CLI-CREATE-BUNDLE-ATOMIC-01` above. The API-only rollback evidence was reused.

## Previous completed bounded batch: `PROJ-CLI-LEAD-NAME-01`

- Timebox: maximum two active hours for the project CLI lead-name lookup slice; completed within the bound.
- Frozen evidence reused: project CLI typed `user:<id>`/`member:<id>`/`agent:<id>` behavior, explicit clear, invalid-date atomicity, project update authorization/audit, and the just-completed event-client batch. Do not rerun the event suites or ten-action happy path.
- Implemented: `project create` and `project update --lead` accept typed IDs or member/Agent display names. Name matching is case-insensitive, prefers a unique exact name to a partial match, and refuses ambiguous, missing, malformed, or unavailable directories before project mutation. Typed IDs remain direct and the project API revalidates references.
- Verification: CLI fake-server suite **18/18**; disposable MySQL live CLI round-trip **1/1** (member exact name, Agent partial name, persisted lead); `project update --help` confirms the documented input. RED was observed in four focused fake-server cases and the live MySQL case before implementation. Changed-file `py_compile`, scoped `git diff --check`, new-evidence whitespace/final-newline check, and the T09 ledger checker all passed; checker reports **80 unique leaves: 67 partial / 6 unassessed / 5 verified aligned / 2 verified intentional difference**, matching the task summary. Evidence: [project CLI lead-name resolution](mutica-functional-parity/evidence/PROJ-CLI-LEAD-NAME-2026-11-30.md).
- Limits: resolver does not expose Mutica's email alias matching because the AgentFlow workspace-member directory omits email; AgentFlow Agents come from the existing visibility-filtered `/api/agents` endpoint, not a workspace-filtered query. Mutica Go tests, browser/deployment gates and T19 were not run. No T09 leaf or project CLI action was signed off; T09 counts and formal project CLI signoff remain unchanged (**0/10**).
- Next at that point: prove create-path persistence and fail-closed behavior using real CLI→Uvicorn→MySQL. Completed in `PROJ-CLI-CREATE-LEAD-LIVE-01` above; reuse both evidence records.

## Previous completed bounded batch: `PROJ-EVENT-CLIENT-REFRESH-01`

- Timebox: maximum two active hours for the project update event client slice.
- Frozen evidence reused: `PROJ-CLI-UPDATE-AUTH-AUDIT-01` owner update/audit behavior and public-viewer denial; prior project ChangeLog ACL/send-time checks. The CLI matrix was not rerun.
- Implemented: authenticated `/api/watch/cursor`; project ChangeLog remains in the same transaction as project update; ID-only `project:updated` reaches authorized SSE readers; project manager and detail subscribe and refetch through normal project ACL APIs. Client advances cursor for ordinary `change` events, resumes after transport error, deduplicates old IDs, and refreshes/restarts after `resync`.
- Verification: disposable MySQL **6/6** across cursor/resync, project ACL and ID-only SSE event, and update/change-log transaction atomicity; focused frontend **20/20** across event, project-list and project-detail suites; typecheck and production build passed (2,908 modules); changed-Python compile, scoped diff/whitespace check and ledger consistency passed. RED was observed for the missing cursor (404) and missing ProjectManager subscription before implementation.
- Evidence: [project update event and client refresh](mutica-functional-parity/evidence/PROJ-EVENT-CLIENT-REFRESH-2026-11-30.md).
- Limits: no offline/online browser or deployment run; create/delete/resource event parity and remaining project update CLI matrix are still open. T09 counts and project CLI formal signoff remain unchanged.
- Next at that point: resolve the typed-ID versus display-name lead gap. This was completed in `PROJ-CLI-LEAD-NAME-01` above; reuse this event evidence and do not rerun it unless the event contract changes.

## Previous completed bounded batch: `PROJ-CLI-UPDATE-AUTH-AUDIT-01`

- Scope: verify public-viewer update denial, empty/no-op request behavior, and same-value update audit/timestamp effects through the CLI.
- Verification: the two focused CLI fake-server cases reject empty and conflicting lead patches before HTTP; a real CLI→Uvicorn→FastAPI→disposable MySQL case proves a public viewer's update returns 404 with project state/audit unchanged, then proves the owner's same-value title update advances `updated_at` and writes the expected `project.update` audit row. Results: fake-server **2/2**, live MySQL **1/1**.
- Evidence: [project update authorization/audit](mutica-functional-parity/evidence/PROJ-CLI-UPDATE-AUTH-AUDIT-2026-11-30.md), [project CLI matrix](mutica-functional-parity/evidence/T09-CLI-PROJECT-SIGNOFF-2026-11-29.md).
- Result: project update event parity was a residual at that point and is closed only for the slice recorded in the latest batch. No T09 leaf or project CLI action was signed off; full project CLI action signoff remains **0/10**.

## Latest completed bounded batch: `PROJ-CLI-UPDATE-AUTH-AUDIT-01`

- Scope: verify public-viewer update denial, empty/no-op request behavior, and same-value update audit/timestamp effects through the CLI.
- Verification: the two focused CLI fake-server cases reject empty and conflicting lead patches before HTTP; a real CLI→Uvicorn→FastAPI→disposable MySQL case proves a public viewer's update returns 404 with project state/audit unchanged, then proves the owner's same-value title update advances `updated_at` and writes the expected `project.update` audit row. Results: fake-server **2/2**, live MySQL **1/1**.
- Contract result: Mutica publishes `project:updated`; AgentFlow records `AuditLog` but does not publish an equivalent project update event. The audit row is not event parity. Cross-client refresh/event delivery remains open for contract adjudication.
- Result: no T09 leaf or project CLI action is signed off. Full project CLI action signoff remains **0/10**; T09 counts remain unchanged.
- Evidence: [project update authorization/audit](mutica-functional-parity/evidence/PROJ-CLI-UPDATE-AUTH-AUDIT-2026-11-30.md), [project CLI matrix](mutica-functional-parity/evidence/T09-CLI-PROJECT-SIGNOFF-2026-11-29.md).
- Next: inspect whether AgentFlow has an existing workspace event transport/consumer that can carry `project:updated`; if absent, keep the event gap explicit and define the smallest event contract. Reuse all previously passing project CLI tests.

## Previous completed bounded batch: `PROJ-CLI-LEAD-CONTEXT-01`

- Scope: verify project CLI lead set/clear and prove that a CLI-updated description is read by task/chat execution context.
- Verification: project CLI fake-server suite **12/12**; real CLI subprocess → Uvicorn/FastAPI → disposable MySQL tests **3/3** for lead assignment/clear plus execution-context readback, invalid-date atomicity, and status/RBAC. The latter two were rerun because the shared update request builder changed. The real lead case persisted `user:alice` as API `member`, read the new description through `_project_context`, then persisted the explicit null lead pair.
- Fix: map the CLI's documented `user:<id>` alias to API `member`; accept `member:<id>`; add `project update --clear-lead`; reject conflicting lead/clear flags before network access.
- Contract limit: Mutica resolves lead display names and does not expose clear-lead in its update CLI; AgentFlow typed IDs remain a resolver gap, while `--clear-lead` is an AgentFlow extension. The source comparison is recorded; Mutica Go tests were not run.
- Result: covered tuples have direct evidence, but no T09 leaf or action is signed off. Full project CLI action signoff remains **0/10**; T09 counts remain unchanged.
- Evidence: [project CLI lead/context](mutica-functional-parity/evidence/PROJ-CLI-LEAD-CONTEXT-2026-11-30.md), [project CLI matrix](mutica-functional-parity/evidence/T09-CLI-PROJECT-SIGNOFF-2026-11-29.md).
- Follow-up: public denial, empty patch and same-value audit/timestamp are verified in the latest batch. Do not rerun the ten-action happy path.

## Previous completed bounded batch: `PROJ-CLI-UPDATE-STATUS-RBAC-01`

- Scope: close directly testable `project update` and `project status` CLI error/authorization tuples without repeating the ten-action happy path.
- Verification: real `agentflow_cli.py` subprocess → Uvicorn/FastAPI → disposable MySQL. The status path covers all five planning values, runtime-status isolation, list filtering, invalid CLI choice, member denial, identity-only admin PAT denial, and explicit `project:write` PAT success for project settings/resources. The update path verifies an invalid date rolls back a valid title in the same patch. Focused MySQL tests passed **4/4**; separate owner-resource and public-viewer denial regressions passed **2/2**; changed-Python compile and scoped checks passed.
- Fix: project config/resource routes now honor an explicit `project:write` scope while identity-only PATs still do not inherit admin bypass. Project member management and ownership transfer retain their narrower checks.
- Result: the covered tuples are direct evidence, but no action or T09 leaf is signed off from this batch. Full project CLI action signoff remains **0/10**.
- Evidence: [status/RBAC acceptance](mutica-functional-parity/evidence/PROJ-CLI-STATUS-RBAC-2026-11-30.md), [update atomicity](mutica-functional-parity/evidence/PROJ-CLI-UPDATE-ATOMIC-2026-11-30.md), and the [project CLI matrix](mutica-functional-parity/evidence/T09-CLI-PROJECT-SIGNOFF-2026-11-29.md).
- Follow-up: lead/context evidence is recorded in the latest batch; do not rerun the ten-action happy path.

## Previous completed bounded batch: `PRO-02-OWNER-HANDOFF-01`

- Timebox: maximum four active hours.
- Contract: transfer a project and its project MemorySpace to a different active member in the same workspace; keep the former owner as a project member; preserve Team/lead references; refuse local-directory, active file-operation, and unavailable private Agent/scene blockers without side effects; write the audit row atomically.
- Decision: use the conservative handoff approach in [design](../docs/superpowers/specs/2026-11-30-project-owner-handoff-design.md), as specified in the bounded [implementation plan](../docs/superpowers/plans/2026-11-30-project-owner-handoff.md).
- Focused acceptance passed: `tests.test_project_members` **8/8**, `tests.test_project_file_operations` **8/8**, ProjectMembers + ProjectDetail React tests **13/13**, TypeScript/Vite production build, changed-Python compile, scoped diff/whitespace check, and ledger consistency check. No unrelated authorization suite or T19 gate was rerun.
- Frozen evidence reused: existing PRO-02 authorization evidence and project member/API/UI baselines. New tests cover successful transfer/readback, memory ownership and identity, former-owner access, all blocker/error classes, global-admin authorization, concurrency, and audit-failure rollback.
- Result: `PRO-02` advances from `partial evidence` to `verified intentional difference`; the owner/member role model is the accepted AgentFlow difference from Mutica, and safe owner transfer/readback now meets the leaf's remaining criterion. See [PRO-02 owner handoff evidence](mutica-functional-parity/evidence/PRO-02-OWNER-HANDOFF-2026-11-30.md).
- Limits: no offline/online browser, deployment health, full backend/frontend suite, or Mutica Go test in this batch. T09, A–D, and T19 remain open.
- Next bounded candidate: continue the already-mapped project CLI semantic signoff using [the project CLI matrix](mutica-functional-parity/evidence/T09-CLI-PROJECT-SIGNOFF-2026-11-29.md), covering only unresolved command role/error and mutation-side-effect tuples. Reuse its ten-command live roundtrip evidence; do not repeat the static index or happy-path run.

## Previous completed bounded batch: `PLG-INSTALL-01-LIFECYCLE-01`

- Timebox: maximum three active hours for the workspace-scoped install/upgrade/config/enable/disable/uninstall slice.
- Frozen evidence reused: `PLG-PKG-01` package publishing and immutable-version checks (MySQL/API/migration 6/6 and UI 2/2); no package-publishing test is rerun unless this work changes that code. `CHAT-PIN-01` signoff is frozen and unrelated.
- Missing user-visible behavior: workspace members can inspect installed plugins and read-only previews; owners/admins can consent to exact manifest scopes, install/upgrade an immutable version, configure typed fields and encrypted write-only secrets, enable/disable, and uninstall. Disabled/uninstalled installations must fail future resolution.
- Implemented and verified: `tests.test_plugin_install_lifecycle` **5/5**; migration-196 discipline test **1/1**; `WorkspacePluginPackageLibrary.test.tsx` **6/6**; frontend typecheck/build passed. The component suite also reran existing package-publishing UI cases because the lifecycle was added to the same component. Closeout checks passed: changed-Python `py_compile`, scoped `git diff --check`, new-file trailing-whitespace check, and `python3 scripts/check_mutica_acceptance_ledger.py` (80 unique leaves; **68/6/5/1**, summary matches). Expected outcomes are in [implementation plan](../docs/superpowers/plans/2026-11-30-plugin-install-lifecycle.md).
- Out of scope: plugin bearer tokens, Action API/session bridge, hook dispatcher, MCP grant execution, storage/surface runtime and any in-flight plugin executor. AgentFlow currently has no plugin dispatcher, so no in-flight call cancellation is claimed. Full offline/online browser and deployment checks remain at T19.
- Result: `PLG-INSTALL-01` advances from `unassessed` to `partial evidence`; the install/configuration lifecycle now has direct evidence, but no plugin dispatcher exists to verify post-disable/uninstall call rejection, in-flight behavior or runtime rollback. Evidence: [PLG-INSTALL-01 lifecycle](mutica-functional-parity/evidence/PLG-INSTALL-01-LIFECYCLE-2026-11-30.md).
- Next batch after this one: select the next already-mapped partial leaf from the frozen crosswalk and existing evidence; do not restart broad scans. No full backend/frontend suite, browser gate or deployment gate was run; those remain T19.

## Latest completed implementation batch: `CHAT-SUGGEST-01-PERSISTENCE-01`

- Timebox: maximum two active hours for a focused persistence implementation and acceptance slice.
- Contract: generated suggestions belong to the latest assistant message, survive history reload, replace that message's prior suggestions on regeneration, and remain isolated by conversation/owner/workspace. Generation must not create a user message or ChatRun.
- Reuse the existing MySQL/API, ChatWindow, and offline/online Chromium evidence for access, generation and send behavior. Add only focused persistence/readback assertions and one bounded browser reload path; do not rerun unrelated passing suites.
- Implemented message-scoped `quick_actions_json` via migration 194, history serialization, and owner/turn-guarded replacement. Verification: focused MySQL **8/8**, migration discipline **16/16**, ChatWindow **25/25**, typecheck/build passed, and isolated offline/online browser reload-and-send flows both passed with `errors=[]`. See [acceptance evidence](mutica-functional-parity/evidence/CHAT-SUGGEST-01-PERSISTENCE-2026-11-30.md). `CHAT-SUGGEST-01` is now verified aligned; T19 remains separate.

## Frozen evidence to reuse

- T08 historical baseline: backend 2019/2019, frontend 565 tests, typecheck/build/lint, offline and online browser flows. Do not rerun before T19.
- T09 structural coverage: HTTP anchors 460/460, CLI reachable tree 195/195 and executable actions 162/162, startup groups 23/23, for the frozen Mutica SHA in the leaf ledger.
- T14 task/query UI, SCX-01 offline/online browser, CORE-PRIMARY-01 selected MySQL/API and React slices, and CORE-BROWSER-01 selected offline/online task/project/scene/chat flows are frozen at their evidence boundaries. The detailed evidence and residuals are linked from `.specs/mutica-functional-parity/`.
- The checkpoint summary and its frozen primary-flow limits are recorded in [CORE-CHECKPOINT-01](mutica-functional-parity/evidence/CORE-CHECKPOINT-01-2026-11-29.md).

## Completed bounded batches

### `CORE-RUNTIME-TRACE-01` and `CORE-RUNTIME-TRACE-UI-01`

- Persisted actual runtime/fallback source and reason into chat-run history, then displayed the trace in ChatWindow.
- Backend focused MySQL/migration cases and the named ChatWindow regression passed; the UI case was 1/1 with 23 unrelated cases skipped. See [backend evidence](conversation-agent-collaboration/evidence/CORE-RUNTIME-TRACE-01-2026-11-29.md) and [UI evidence](conversation-agent-collaboration/evidence/CORE-RUNTIME-TRACE-UI-01-2026-11-29.md).

### `A2-TITLE-FIRST-EFFECTIVE-01` and `A2-CONCURRENT-FIRST-TITLE-01`

- Markdown-only first lines are skipped when deriving a conversation title. The focused API/MySQL title cases passed 2/2.
- Concurrent first messages keep the title from the earliest committed message; focused disposable-MySQL case passed 1/1.
- See [title evidence](conversation-agent-collaboration/evidence/A2-TITLE-FIRST-EFFECTIVE-2026-11-30.md) and [concurrency evidence](conversation-agent-collaboration/evidence/A2-CONCURRENT-FIRST-TITLE-01-2026-11-30.md).

### `LOCAL-STACK-BOOT-01`

- Fixed the MySQL startup dependency-index ordering issue; disposable-MySQL regression passed 1/1, frontend build passed, and services were checked healthy on ports 8000 and 5173.
- Do not restart services or rebuild for this historical batch. See [startup evidence](mutica-functional-parity/evidence/LOCAL-STACK-BOOT-01-2026-11-30.md).

### `A3-LOCAL-CODEX-AGENT-HANDOFF-01` (partial) and `A3-HANDOFF-PROMPT-BOUNDARY-01`

- The real queued local Codex → Codex handoff completed both runs, but Agent B did not return Agent A's random marker. A3 remains partial; do not repeat the failed real recall.
- A deterministic fake-CLI API/worker test passed 1/1 and proved the previous reply and Agent label reach the second Codex prompt. This does not close the real-recall residual.
- See [real handoff result](conversation-agent-collaboration/evidence/A3-LOCAL-CODEX-AGENT-HANDOFF-01-2026-11-30.md) and [prompt-boundary evidence](conversation-agent-collaboration/evidence/A3-HANDOFF-PROMPT-BOUNDARY-01-2026-11-30.md).

### `PROJECT-GIT-RESOURCE-UI-01`

- Replaced the narrow multi-column resource cards with a full-width single-column list. Git URL details now sit below the title/actions row and remain readable at narrow widths.
- Root cause was the 840px panel cap, auto-fill columns, and resource actions sharing the URL's flex row.
- Test-first regression was observed failing against the old 840px cap. The focused ProjectDetail test file passed **11/11** after the fix.
- Chromium on `http://192.168.36.129:5173/` with isolated API fixtures passed desktop 1440×960 and narrow 640×900 checks: desktop card 1192px / URL 1158px / 1 text line; narrow card 538px / URL 512px / 2 lines; no console errors. Browser plugin was unavailable, so regular Playwright used the already-installed Chromium 1254.
- Screenshots: `/tmp/agentflow-git-resource-after-desktop.png`, `/tmp/agentflow-git-resource-after-narrow.png`. See [UI evidence](ui-parity/evidence/PROJECT-GIT-RESOURCE-UI-01-2026-11-30.md).

### `AGENT-CODEX-GPT6LUNA-01`

- Updated all **40** current admin-visible, non-system Agent rows to `runtime=codex`, `model_provider=cli`, `model_name=gpt-6-luna`. Previous mix was Hermes 36, custom 1, Codex 3.
- No prompt, permission, workspace, MCP, memory, or other Agent fields were changed. One administrator audit event was recorded. Readback verified 40/40 match and zero mismatches.
- New Agent creation now prefers online Codex and defaults the model to `gpt-6-luna`; when Codex is unavailable, the existing local-CLI fallback order applies.
- Runtime/model tests passed **13/13** and the production frontend build passed (2907 modules). No Agent was executed as part of the settings change.
- Open residual: actual Agent execution on the configured model was intentionally not invoked. The model ID itself is listed in the official [OpenAI model catalog](https://developers.openai.com/api/docs/models). See [configuration evidence](ui-parity/evidence/AGENT-CODEX-GPT6LUNA-01-2026-11-30.md).

### `A1-CHAT-GROUP-ISOLATION-01`

- Reused the frozen grouping/collapse browser evidence and the D-swarm Alice/Bob browser isolation evidence. Two new isolated offline Chromium checks proved archived-Agent history remains readable while sends are rejected, the same user cannot see/read it after switching workspaces, and an `agent_id=null` compatibility row renders only in “未分组”. The A1 evidence boundary is now covered; the last row is injected at the browser response because MySQL still requires `conversations.agent_id`, so this does not prove persistence of Agent-less conversations.
- Evidence: [archived history/workspace isolation](conversation-agent-collaboration/evidence/A1-CHAT-ISOLATION-2026-11-30.md), [unassigned row display](conversation-agent-collaboration/evidence/A1-UNASSIGNED-2026-11-30.md), plus the frozen [grouping/fold](conversation-agent-collaboration/evidence/A1-CHAT-2026-11-27.md) and [two-user isolation](conversation-agent-collaboration/evidence/D-SWARM-PERSISTENCE-2026-11-28.md) records. No production code changed.

### `PLG-PKG-01`

- Reconciled the stale `unassessed` ledger row with current code: migration 191, package/version/file/install-reference models, workspace settings UI, and publish/list/local-publish/delete APIs are present. Focused disposable-MySQL API/migration tests passed **5/5**, the added admin/non-member cross-workspace write test passed **1/1**, and the package UI component passed **2/2**. Manifest, immutable version, contribution/digest readback, invalid archive/traversal, installed-version delete gate, member/admin roles, local publish, and migration repeatability have scoped evidence.
- `PLG-PKG-01` is `verified aligned` for its leaf contract. PLG installation execution remains separate; T19 final same-version gates remain open. See [PLG-PKG-01 evidence](mutica-functional-parity/evidence/PLG-PKG-01-2026-11-30.md).

### `PLG-INSTALL-01-LIFECYCLE-01`

- Added migration 196, workspace-scoped installation APIs/service, exact scope consent, immutable version upgrade, typed configuration and encrypted write-only secret storage, enable/disable/uninstall, and installation UI.
- Verification: MySQL/API **5/5**, migration discipline **1/1**, workspace plugin library **6/6**, frontend typecheck/build passed. The frontend component suite ran as a whole because lifecycle controls share the package publishing component; frozen PLG-PKG backend tests were not rerun.
- `PLG-INSTALL-01` is now `partial evidence`. Runtime call-path revocation, in-flight behavior and runtime rollback remain unimplemented/unverified because AgentFlow has no plugin dispatcher. T19 remains separate. See [lifecycle evidence](mutica-functional-parity/evidence/PLG-INSTALL-01-LIFECYCLE-2026-11-30.md).

### `CHAT-03-HANDOFF-BROWSER-01`

- Filled the final CHAT-03 browser evidence gap using the seeded, durable conversation: history remained visible; changing/saving the default Agent persisted to the API; the next turn used the selected Agent and same conversation ID; MySQL-backed history and pending Agent attribution read back; reload retained the default Agent and message.
- The isolated offline Chromium slice passed **5/5 checks** with `errors=[]`. The harness initially lacked workspace membership for Alice and then attempted its default online rerun; both runner issues were corrected, and the final targeted command exited successfully without running the broad online path.
- `CHAT-03` is now `verified aligned` for the frozen Web-session Agent ownership contract. Live cross-Agent fact recall remains the separate A3 residual; do not retry that failed canary. See [CHAT-03 browser evidence](mutica-functional-parity/evidence/CHAT-03-HANDOFF-BROWSER-01-2026-11-30.md).

### `CHAT-PIN-01-CONTRACT-RECONCILE-01`

- Read the fixed Mutica router, handler, query, migration and quick-agent UI at SHA `757732a205239357e8893ffbf20b8cb465bc1a83`, then compared the current AgentFlow pin model, migration, routes and picker. This exposed a parity gap missed by the earlier broad UI evidence: Mutica pins are scoped to user+workspace, capped at five and ordered by stored append position; AgentFlow pins are global per user, unlimited and displayed in Agent-directory order.
- Reused the existing MySQL 4/4, React 2/2, migration and offline/online browser evidence for AgentFlow's current behavior; no tests were rerun. `CHAT-PIN-01` stays partial. Its existing `chat_agent_pins` rows have no workspace provenance, so choose a loss-preserving migration policy before changing the schema.
- Evidence and corrected acceptance contract: [CHAT-PIN-01 source reconciliation](mutica-functional-parity/evidence/CHAT-PIN-01-SOURCE-RECONCILIATION-2026-11-30.md), [CANDIDATE-LEAVES](mutica-functional-parity/CANDIDATE-LEAVES.md), and [CROSSWALK](mutica-functional-parity/CROSSWALK.md).

### `CHAT-PIN-01-WORKSPACE-ORDER-01`

- Implemented migration 195 and workspace-scoped ordered pin persistence. Legacy per-user rows are copied into eligible current workspaces using the documented deterministic cap policy; the old table remains intact for rollback/recovery.
- Focused MySQL/API plus migration acceptance passed **7/7**; `ConversationCenter.test.tsx` passed **11/11**; typecheck, production build, Python compilation and scoped `git diff --check` passed. Browser evidence from before the workspace migration was not treated as proof of the new behavior; final offline/online browser gates remain part of T19.
- `CHAT-PIN-01` is now `verified aligned` at leaf scope. Overall T09 remains open. See [acceptance evidence](mutica-functional-parity/evidence/CHAT-PIN-01-WORKSPACE-ORDER-2026-11-30.md).

### `CHAT-SUGGEST-01-SIGNOFF-01` (historical source-gap review; closed below)

- At the time of the source review, fixed Mutica source showed quick suggestions persisted on their assistant message and AgentFlow kept refresh results only in ChatWindow state. The gap was addressed in the persistence batch below.
- Reused the prior MySQL/API, ChatWindow, and offline/online Chromium evidence without rerunning it. Corrected the candidate contract, crosswalk, Inventory, and leaf ledger. Production-model execution is not a leaf requirement; T19 is a separate final gate.
- Evidence: [CHAT-SUGGEST-01 source reconciliation](mutica-functional-parity/evidence/CHAT-SUGGEST-01-SOURCE-RECONCILIATION-2026-11-30.md).

### `CHAT-SUGGEST-01-PERSISTENCE-01`

- Added migration 194 and persisted validated suggestions on the latest assistant message. History reload restores them; successful regeneration replaces them, while stale, revoked, foreign-owner, and provider-failure paths do not overwrite them.
- Focused MySQL **8/8**, migration discipline **16/16**, ChatWindow **25/25**, typecheck/build, changed-Python compile, browser-runner syntax, and scoped diff check passed. Isolated offline and online Chromium flows both verified reload/readback and same-conversation send with `passed=true`, `errors=[]`.
- `CHAT-SUGGEST-01` is `verified aligned` for its frozen leaf contract. Evidence: [acceptance record](mutica-functional-parity/evidence/CHAT-SUGGEST-01-PERSISTENCE-2026-11-30.md). No full delivery suite was run; T19 remains open.

### `CHAT-QUEUE-READ-01-SOURCE-RECONCILE-01`

- Reused the existing MySQL 31/31, frontend 16/16, and offline/online Chromium evidence without rerunning it. Fixed Mutica source shows three additional in-flight states and their head ordering; current AgentFlow read APIs cover only queued/running.
- Corrected the leaf contract and recorded this functional status-model gap. T19 is a separate final gate, not the current leaf residual.
- Evidence: [CHAT-QUEUE-READ-01 source reconciliation](mutica-functional-parity/evidence/CHAT-QUEUE-READ-01-SOURCE-RECONCILIATION-2026-11-30.md).

### `CHAT-QUEUE-READ-01-STATUS-DECISION-01`

- Reused existing MySQL 31/31, frontend 16/16, and offline/online queue browser evidence. Recorded the product status abstraction explicitly: offline remains queued, worker claim transitions atomically to running, and Mutica-specific worker/local-directory/deferred states are not presented as distinct Web ChatRun states. `DIR-01` remains partial; this decision does not sign off local-directory execution or deferred retry/recovery semantics.
- `CHAT-QUEUE-READ-01` is now `verified intentional difference`. No product code changed and no tests were rerun. Evidence: [status-model decision](mutica-functional-parity/evidence/CHAT-QUEUE-READ-01-STATUS-MODEL-DECISION-2026-11-30.md).

## Previous completed bounded batch: `PROJ-CLI-RESOURCE-LIST-SHAPE-01`

- Added Mutica-compatible typed resource aliases and `ID/TYPE/REF/LABEL` project-resource table output while retaining AgentFlow fields and API redactions. Empty results have stable JSON/table output; hidden local paths remain hidden.
- RED/GREEN: project CLI tests **29/29**; focused disposable-MySQL owner/member/public/admin, empty-list, order/count/redaction, missing/cross-workspace API matrix **1/1**; changed Python modules compile; ledger checker confirms **80 leaves: 67 partial / 6 unassessed / 5 aligned / 2 intentional differences**.
- Evidence: [resource-list shape](mutica-functional-parity/evidence/PROJ-CLI-RESOURCE-LIST-SHAPE-2026-11-30.md). No T09 leaf promotion; project CLI action signoff remains **0/10**.

## Previous completed bounded batch: `PROJ-CLI-RESOURCE-MUTATION-RBAC-01`

- Added focused MySQL/API write matrix: explicit member and public viewer are denied add/update/remove; admin session and scoped `project:write` PAT can complete all three; identity-only admin PAT cannot.
- Verification **1/1 passed** after aligning the isolated TestClient peer with the existing loopback auth fixture. Existing owner CRUD and CLI scoped-PAT resource-add evidence was reused without rerunning.
- Evidence: [resource mutation RBAC](mutica-functional-parity/evidence/PROJ-CLI-RESOURCE-MUTATION-RBAC-2026-11-30.md). This records the accepted AgentFlow owner/member permission difference; project CLI remains **0/10**, T09 ledger remains **67/6/5/2**.

## Previous completed bounded batch: `PROJ-CLI-RESOURCE-UPDATE-ATOMIC-01`

- Added a valid-plus-invalid Git resource update with an existing queued run. HTTP 400 left all resource fields unchanged and emitted no run cancellation, finish state, summary change or execution event.
- Disposable-MySQL/API verification **1/1 passed** (11.754 seconds); no production code change. Mutation RBAC evidence and earlier valid-update cancellation coverage were reused.
- Evidence: [resource update atomicity](mutica-functional-parity/evidence/PROJ-CLI-RESOURCE-UPDATE-ATOMIC-2026-11-30.md). No T09 leaf promotion; project CLI action signoff remains **0/10**.

## Previous completed bounded batch: `PROJ-CLI-RESOURCE-UPDATE-RUN-STATE-01`

- A valid Git ref change cancels queued work and requests stop for running work without marking it finished or discarding its summary; the running case writes a warning event.
- Disposable-MySQL/API verification **1/1 passed** (11.831 seconds); queued cancellation and resource-removal stop evidence were reused.
- Evidence: [resource update run state](mutica-functional-parity/evidence/PROJ-CLI-RESOURCE-UPDATE-RUN-STATE-2026-11-30.md). No T09 leaf promotion; project CLI remains **0/10**.

## Previous completed bounded batch: `PROJ-CLI-RESOURCE-LOCAL-UPDATE-ATOMIC-01`

- A local-directory update with valid path/label/position and invalid execution mode returns HTTP 400. Fresh MySQL reads show all resource fields unchanged and the queued run has no cancellation, summary, finish-state, or event change.
- Disposable-MySQL/API verification **1/1 passed** (11.826 seconds); no product code change.
- Evidence: [local resource update atomicity](mutica-functional-parity/evidence/PROJ-CLI-RESOURCE-LOCAL-UPDATE-ATOMIC-2026-11-30.md). No T09 leaf promotion; project CLI remains **0/10**.

## Previous completed bounded batch: `PROJ-CLI-RESOURCE-DELETE-FAILURE-ATOMIC-01`

- A disposable MySQL `BEFORE DELETE` trigger rejected the resource-delete statement after queued/running run invalidation had been flushed. API returned 500; a fresh read confirmed the resource, both original run states/summaries, and zero invalidation events remained.
- MySQL/API verification **1/1 passed** (10.876 seconds). The initial test setup blocked on a metadata lock; caching expired ORM values before commit removed the test-only lock. No production code changed.
- Evidence: [resource delete failure atomicity](mutica-functional-parity/evidence/PROJ-CLI-RESOURCE-DELETE-FAILURE-ATOMIC-2026-11-30.md). No T09 leaf promotion; project CLI remains **0/10**.

## Previous completed bounded batch: `PROJ-CLI-RESOURCE-UPDATE-SAME-VALUE-01`

- Same-value repository update returns 200 without changing queued/running run state, summaries, cancellation markers, or execution events.
- Disposable-MySQL/API verification **1/1 passed** (11.632 seconds); no production code change. The fixed Mutica inventory does not isolate equal-value update event semantics, so parity classification stays open.
- Evidence: [same-value resource update](mutica-functional-parity/evidence/PROJ-CLI-RESOURCE-UPDATE-SAME-VALUE-2026-11-30.md). No T09 leaf promotion; project CLI remains **0/10**.

## Previous completed bounded batch: `PROJ-CLI-RESOURCE-LOCAL-UPDATE-RUN-STATE-01`

- A local-directory path change during a running remote task persists the new path, leaves the run running, requests stop, retains partial output, and records a warning event.
- Disposable-MySQL/API verification **1/1 passed** (10.456 seconds); existing local queued-run cancellation evidence was reused.
- Evidence: [local resource run state](mutica-functional-parity/evidence/PROJ-CLI-RESOURCE-LOCAL-UPDATE-RUN-STATE-2026-11-30.md). No T09 leaf promotion; project CLI remains **0/10**.

## Previous completed bounded batch: `PROJ-CLI-RESOURCE-UPDATE-COMMIT-FAILURE-01`

- A Git ref change and run invalidation were flushed, then `Session.commit()` was forced to raise. API returned 500; MySQL readback confirmed resource values, queued/running states, summaries and event history all rolled back.
- Disposable-MySQL/API verification **1/1 passed** (10.390 seconds); no production code change.
- Evidence: [resource update commit rollback](mutica-functional-parity/evidence/PROJ-CLI-RESOURCE-UPDATE-COMMIT-FAILURE-2026-11-30.md). No T09 leaf promotion; project CLI remains **0/10**.

## Latest completed bounded batch: `PROJ-CLI-RESOURCE-LOCAL-MODE-RUN-STATE-01`

- Local-directory path, execution-mode, and executor changes while a remote task is running all persisted, requested stop, kept the run running, preserved partial output, and wrote a warning event.
- Three disposable-MySQL/API cases passed **3/3** (10.456 / 11.686 / 11.322 seconds); no production code change. Existing queued-run cancellation evidence was reused.
- Evidence: [local resource running changes](mutica-functional-parity/evidence/PROJ-CLI-RESOURCE-LOCAL-UPDATE-RUN-STATE-2026-11-30.md). No T09 leaf promotion; project CLI remains **0/10**.

## Latest completed bounded batch: `PROJ-CLI-RESOURCE-ADD-PERSISTENCE-01`

- Verified Git and local-directory resource adds persist creator and resource metadata to MySQL, readable through a distinct SQLAlchemy session. A real CLI local-directory add also reads back correctly. The configured path remains absent before and after the operation.
- Disposable-MySQL/API and real CLI→Uvicorn→MySQL focused verification **2/2 passed** (13.550 seconds). Existing CLI Git add evidence was reused; no production code changed.
- Route source review found no clone/checkout or local directory creation call. No outbound-socket instrumentation was run.
- Evidence: [resource add persistence](mutica-functional-parity/evidence/PROJ-CLI-RESOURCE-ADD-PERSISTENCE-2026-11-30.md). No T09 leaf/count promotion; project CLI action signoff remains **0/10**.

## Latest completed bounded batch: `PROJ-CLI-RESOURCE-ADD-REF-COMPAT-01`

- Mutica-shaped typed JSON `--ref` now maps `github_repo` and `local_directory` inputs to AgentFlow's native API fields. Non-JSON Git `--ref` remains a branch shortcut; `--daemon-id` aliases the owner-checked AgentFlow executor ID for local directories.
- RED reproduced the old typed-JSON failure and missing `--daemon-id` option. AgentFlow project CLI tests passed **30/30** (20.418 seconds); real CLI→Uvicorn→disposable MySQL local-directory typed-ref add passed **1/1** (11.532 seconds).
- No API/schema changes. Existing executor ownership and capability validation remains in force; no T09 leaf/count promotion, project CLI remains **0/10**.
- Evidence: [typed-ref compatibility](mutica-functional-parity/evidence/PROJ-CLI-RESOURCE-ADD-REF-COMPAT-2026-11-30.md).

## Latest completed bounded batch: `PROJ-CLI-RESOURCE-ADD-ERROR-MATRIX-01`

- Real CLI→Uvicorn→disposable MySQL verified duplicate Git URL 409, foreign-owner executor 404, and invalid local path/mode 400. Independent MySQL reads after each rejection show no extra resource rows; configured paths remain absent.
- RED exposed client-side rejection for invalid mode; the CLI now forwards it for authoritative API 400 validation. Focused MySQL rejection test **1/1** (11.591 seconds), combined typed-ref success+rejection cases **2/2** (16.587 seconds), project CLI unit suite **30/30** (24.054 seconds).
- Evidence: [resource add CLI error matrix](mutica-functional-parity/evidence/PROJ-CLI-RESOURCE-ADD-ERROR-MATRIX-2026-11-30.md). No T09 leaf/count promotion; project CLI remains **0/10**.

## Latest completed bounded batch: `PROJ-CLI-RESOURCE-EVENTS-01`

- Timebox: maximum two active hours; one project-resource event and detail-refresh slice. Frozen resource lifecycle, RBAC, and persistence matrices were reused without rerun. Mutica fixed-source review (`757732a205239357e8893ffbf20b8cb465bc1a83`) confirmed created/updated/deleted resource event publication; AgentFlow `/api/watch` already supplied project ACL checks, cursor IDs, and ID-only project hints.
- Implemented: Git and local-directory add/update/delete append an ID-only `project/update` ChangeLog row in the same transaction; the stream still authorizes against current project visibility and membership. Matching Project Detail refreshes its resource list through the normal ACL-protected API.
- RED/GREEN: disposable MySQL backend cases passed **2/2** in **18.884 s**, covering six resource mutations, private owner/member visibility, private non-reader exclusion, public-reader delivery, cursor IDs, no URL/ref/local-path leakage, and add/update/delete rollback after injected event append failure. Frontend `project-detail-tabs.test.tsx` passed **12/12**; `npm run typecheck`, changed Python `py_compile`, scoped `git diff --check`, and ledger checker passed.
- Evidence: [project resource mutation events](mutica-functional-parity/evidence/PROJ-CLI-RESOURCE-EVENTS-2026-11-30.md). No T09 leaf/count changed; project CLI formal action signoff remains **0/10**.
- Limits: this does not cover bundled project-creation resource events, whole-project browser/deployment gates, or T19. Those remain open.

## Next bounded work

- Latest completed bounded batch: `PROJ-CLI-CREATE-EVENTS-01` — Mutica project create publishes `project:created` and one resource-created event per bundled resource. AgentFlow now stores one ID-only `project/create` event plus project update hints for bundled resources in the same transaction; `/api/watch` sends cursor-bearing `project:created`/`project:updated` events and ProjectManager refreshes on create. Disposable MySQL **2/2** passed (15.807 s), focused frontend suites **9/9**, typecheck, Python compile, scoped diff, and ledger checks passed. A forced event-flush failure leaves no project, MemorySpace, resource, or event. Evidence: [project create and bundle events](mutica-functional-parity/evidence/PROJ-CLI-CREATE-EVENTS-2026-11-30.md). No T09 leaf/count promotion; project CLI action signoff remains **0/10**.
- Latest completed bounded batch: `PROJ-CLI-RESOURCE-SAME-VALUE-EVENT-01` — the fixed Mutica update handler emits an event on every successful PUT. One focused disposable-MySQL case passed **1/1** (12.977 s), confirming an identical Git configuration writes one ID-only project event while every resource field stays unchanged. Existing same-value run-state evidence was reused without rerun. Evidence: [same-value resource update event](mutica-functional-parity/evidence/PROJ-CLI-RESOURCE-SAME-VALUE-EVENT-2026-11-30.md). No T09 leaf/count promotion; project CLI remains **0/10**.
- Latest completed bounded batch: `PROJ-CLI-RESOURCE-EXECUTOR-ID-DIFF-01` — Mutica `daemon_id` and AgentFlow `RuntimeExecutor.id` both identify a per-installation daemon. The CLI alias maps to AgentFlow's own executor ID, with no cross-deployment translation. The owner-bound local-path rule is recorded as an intentional PRO-02 security-model difference; frozen typed-ref, owner-denial, and handoff-blocker evidence was reused with no tests rerun. Evidence: [executor identity difference](mutica-functional-parity/evidence/PROJ-CLI-RESOURCE-EXECUTOR-ID-DIFF-2026-11-30.md). No T09 leaf/count promotion; project CLI remains **0/10**.
- Historical `PROJ-CLI-LIST-TASK-COUNT-SCOPE-01` checkpoint — fixed Mutica `GetProjectIssueStats` counts all issues within workspace/project IDs; AgentFlow intentionally counts only caller-readable WorkItems. The public-project contract grants metadata read, not task participation, so hidden task totals must not be disclosed. This difference is now included in the `project list` and `project get` action sign-offs. Evidence: [task-count visibility scope decision](mutica-functional-parity/evidence/PROJ-CLI-LIST-TASK-COUNT-SCOPE-2026-11-30.md). No T09 leaf/count change.
- Evidence basis inspected: fixed Mutica query `server/pkg/db/queries/project.sql::GetProjectIssueStats`; AgentFlow `can_read_project` versus `can_use_project`, `_visible`, and `_filtered_task_query`; PRO-02 public-read-only task boundary; frozen live count acceptance Alice `(2,1)` / Bob `(1,0)` on the public project. No tests rerun because this was contract adjudication only.
- Historical residual note from the pre-signoff checkpoint: project integer IDs versus Mutica UUIDs and list/get role, response, and error tuples were still open. Those project list/get tuples have now been closed or recorded as intentional differences in their action-signoff evidence below; T09 remains at 80 leaves with unchanged distribution.
- Latest completed bounded batch: `PROJ-CLI-STATUS-PUBLIC-DENIAL-01` — fixed Mutica permits workspace-member project updates; AgentFlow's accepted public-read-only model requires project ownership or explicit `project:write`. Added a real public-only reader CLI tuple: `project get` succeeds, `project status` returns CLI failure/HTTP 404, and a fresh MySQL read confirms `planning_status` stays `planned`. No production change. The integrated status harness passed **1/1** (16.928 s); it necessarily re-executed its existing owner/member/admin cases to exercise the new CLI tuple, which are reused rather than counted as new coverage. Evidence: [public-reader status denial](mutica-functional-parity/evidence/PROJ-CLI-STATUS-PUBLIC-DENIAL-2026-11-30.md). No T09 leaf/count or project CLI signoff promotion.
- Historical check result: changed test Python compilation and scoped diff check passed. Existing `project status` row now records this as an intentional PRO-02 security difference; action sign-offs were still **0/10** at that checkpoint.
- Latest completed bounded batch: `PROJ-CLI-STATUS-EVENT-PARITY-01` — source and frozen evidence confirm `project status` uses Mutica's eventful update handler and AgentFlow's shared project PUT path. Both advance `updated_at`; Mutica publishes a full project response, while AgentFlow atomically stores an ID-only ChangeLog hint, gates it by current project-reader ACL, and refreshes via normal APIs. The shape/scope difference is intentional security/data minimization under PRO-02. Reused status CLI, same-value update, transactional SSE and frontend consumer evidence; no test rerun. Corrected the stale statement claiming AgentFlow had no project-update event. Evidence: [status timestamp/event adjudication](mutica-functional-parity/evidence/PROJ-CLI-STATUS-EVENT-PARITY-2026-11-30.md). No T09 leaf/count or project CLI action count change.
- Latest completed bounded batch: `PROJ-CLI-STATUS-ACTION-CLOSURE-01` — resolved the remaining status row using frozen source and tests. All five CLI states, planning/runtime separation, name/numeric lookup, workspace isolation, owner/member/public/admin/scoped-write permissions, timestamp, durable update event, and UI refresh are covered or explicitly adjudicated. No test rerun. `project status` is now **1/10** project CLI actions signed off; the T09 leaf remains unpromoted. Evidence: [status action sign-off](mutica-functional-parity/evidence/PROJ-CLI-STATUS-ACTION-SIGNOFF-2026-11-30.md).
- Historical checkpoint: `PROJ-CLI-RESOURCE-LIST-ACTION-SIGNOFF-01` signed off the resource-list action as **2/10** at that time. Subsequent `project get` and `project list` sign-offs bring the current count to **4/10**. Resource mutations remain separate. Evidence: [resource-list action sign-off](mutica-functional-parity/evidence/PROJ-CLI-RESOURCE-LIST-ACTION-SIGNOFF-2026-11-30.md).
- `PROJ-CLI-UPDATE-EMPTY-SEMANTICS-01` is complete; its focused real CLI/MySQL evidence is recorded above. Do not rerun it absent a relevant code/contract change.
- `PROJ-CLI-UPDATE-IN-FLIGHT-CONTEXT-01` is complete and frozen in the evidence linked above. Do not rerun its two focused cases absent a relevant code/contract change.
- `PROJ-CLI-UPDATE-CONCURRENCY-01` is complete and frozen in the evidence linked above. Do not rerun it without a relevant route/locking change.
- `PROJ-CLI-UPDATE-OUTPUT-SHAPE-01` is complete; reuse the two focused CLI output tests unless that mapper changes.
- Completed: `PROJ-CLI-UPDATE-LEAD-LOOKUP-SCOPE-01` is now included in the `project update` action sign-off. Reuse its frozen lead-name evidence; do not rerun its resolver cases.
- `PROJ-CLI-RESOURCE-UPDATE-ACTION-SIGNOFF-01` and `PROJ-CLI-RESOURCE-REMOVE-ACTION-SIGNOFF-01` are complete as described in the current bounded-work snapshot. Reuse their focused CLI/MySQL evidence unless the mapper/API contract changes.
- Project CLI actions are now **10/10 signed off**. This leaves the wider T09 feature leaves and final gates open; no CLI action count is a T09 completion percentage.
- Next bounded batch: `PRO-04-AUTOMATION-PROJECT-BINDING-IMPLEMENTATION-01` — add optional Project association to AgentFlow Automation, enforce same-workspace/project-use access at configuration and dispatch, and propagate it for both execution modes. Keep general trigger/recovery in AUTO-03 and Project→Scene separate. Use focused MySQL/API and UI acceptance only; no broad suite, deployment or T19 gate.
- Keep the frozen crosswalk as the source for later batches; no full backend suite until T19. `PRO-02-OWNER-HANDOFF-01` is already completed and must not be queued again.
- Keep the frozen crosswalk as the source for later batches; no full backend suite until T19. `PRO-02-OWNER-HANDOFF-01` is already completed and must not be queued again.
- A3 prompt-boundary evidence already proves the previous Agent reply reaches the serialized Codex prompt (1/1 fake-runner test); it does not prove live model recall. Reuse that evidence and do not rerun the failed real recall.
- Do not retry quota-blocked Hermes/DSh/Claude canaries or any frozen passing suite unless the relevant code/contract changes or T19 detects a regression.
- For each new batch: record a stable ID, exact scope, frozen evidence, smallest checks, residuals and a timebox no longer than four active hours; update this file and the authoritative leaf ledger only with concrete results.
- Keep the full goal active until all in-scope leaves are aligned or explicitly recorded as intentional differences and T19 final gates pass.
