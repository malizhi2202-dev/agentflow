# AgentFlow Code Executor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Execute project code tasks on an explicitly bound DSh/Codex machine with caller-scoped authorization, isolated workspaces, cancellable runs, and reviewable returned diffs.

**Architecture:** Keep existing in-process provider/chat workers intact. Add an AgentFlow-specific authenticated executor protocol, bind Agents to concrete runtime records, route only those WorkItemRuns to the registered executor, then provision project worktrees and return run events/artifacts. The daemon report token remains discovery-only and is not accepted as executor proof.

**Tech Stack:** FastAPI, SQLAlchemy, existing migration runner, Python runtime daemon, React/Vite, pytest, existing task/run and project resource tables.

**Spec:** `docs/superpowers/specs/2026-11-16-agentflow-code-executor-design.md`

## Global Constraints

- Machine credentials are per executor; store only a cryptographic digest and reveal a secret once.
- The daemon may act only on runs whose Agent is explicitly bound to that executor.
- The run's `originator_id` remains the authorization principal; daemon identity grants no user permissions.
- A claimed run uses an expiring lease plus a fencing token; an expired/replaced worker cannot write events or completion.
- Existing unbound Agents and local provider execution preserve their current behavior.
- The daemon never receives arbitrary host paths; local resources resolve through a machine-bound resource mapping and configured workspace root.
- Project worktree failure never silently falls back to editing the source checkout.
- No push, merge, or PR creation is automatic.

## Review Focus

- Executor credential replay/revocation: credentials stop authenticating after revoke/rotate; logs and API lists never expose them.
- Runtime ownership and visibility: Agent cannot bind to another user's private executor; public CLI discovery does not grant execution.
- Claim races and stale writes: two daemons cannot claim one run; expired workers cannot append events or complete.
- Caller revocation during execution: stop subsequent tool/resource access and reject final actions after access is revoked.
- Workspace path attacks and repository URLs: symlink escapes, internal URL targets, root/home/system directories and malformed Git metadata fail closed.

---

### Task 1: Per-machine executor identity and authenticated runtime registration

**Files:**
- Create: `backend/models/runtime_executor.py`
- Modify: `backend/models/__init__.py`
- Modify: `backend/migrations.py` (next migration 073 and rollback)
- Modify: `backend/routes/runtimes_api.py`
- Modify: `backend/services/runtime_registry.py`
- Modify: existing `scripts/runtime-daemon.py`
- Modify: `frontend/src/stores/runtimes.ts`, `frontend/src/pages/Runtimes.tsx`
- Test: `backend/tests/test_runtime_executor_identity.py`, `backend/tests/test_migrations.py`, frontend runtime tests

**Interfaces:**
- Add `RuntimeExecutor` with immutable executor UUID, owner ID, machine ID/name, token digest, revoked timestamp, last heartbeat and created timestamp.
- Add nullable `RuntimeRegistry.executor_id`; legacy shared-token rows remain unbound and cannot prove execution identity.
- `POST /api/runtimes/executors` returns the created executor plus one-time token; `GET /api/runtimes/executors` returns owner-visible safe records; `POST /api/runtimes/executors/{id}/rotate` replaces and reveals one token; `DELETE /api/runtimes/executors/{id}` revokes it and clears Agent bindings only after explicit confirmation semantics are represented in API response.
- Executor heartbeat authenticates a per-machine token with constant-time digest verification and may update only its own machine/CLI report.
- Do not expose Agent-to-executor binding until task claim and completion actually work; discovery alone is not executable capability.

- [x] Write failing tests for one-time token disclosure, digest-only storage, revoke/rotate rejection, machine identity bound to credential, and legacy report remaining unbound.
- [x] Run the tests and verify failures were the missing behavior.
- [x] Implement schema, CRUD, per-machine runtime report authentication, and a daemon credential configuration path.
- [x] Add runtime UI to create executor credentials, show the copy-once secret and runtime status, revoke/rotate; do not yet expose it as a task target.
- [x] Run migration, backend endpoint, and frontend interaction tests; verify API list output contains no token/digest/path.

**Task 1 implementation note:** `scripts/runtime-daemon.py` accepts `AF_EXECUTOR_ID` / `AF_EXECUTOR_TOKEN` (or `--executor-id` / `--executor-token`) and sends heartbeat reports to `/api/executor/report`. It reports discovery/model-list capability only. Revoked executor records appear offline. The runtime UI states that task dispatch is not enabled yet.

### Task 2: Atomic remote claim, lease, heartbeat and cancellation

**Files:**
- Modify: `backend/models/collab.py`
- Modify: `backend/models/agent.py`, Agent APIs and Agent configuration UI
- Modify: `backend/migrations.py` (next migration after Task 1)
- Create: `backend/services/executor_queue.py`
- Modify: `backend/routes/runtimes_api.py` (executor-only task endpoints)
- Modify: `backend/main.py`
- Modify: `backend/services/collab_service.py`, task dispatch entry points
- Test: `backend/tests/test_executor_claims.py`, `backend/tests/test_task_execution_identity.py`

**Interfaces:**
- Persist executor binding, lease expiry, lease generation/fencing value, cancellation timestamp and task event sequence on the existing run ledger.
- Add nullable Agent runtime binding and expose only online, task-capable executor rows owned by the Agent owner.
- Add machine-authenticated `POST /api/executor/claim`, `POST /api/executor/runs/{run_id}/heartbeat`, and `POST /api/executor/runs/{run_id}/cancel-ack`.
- Claim returns `{run, task, agent, caller_context, short_lived_run_token, fencing_token}` only after fresh checks of caller activity, task visibility, Agent visibility/status, project access, and exact executor binding.
- `collab_service.execute_queued_task_run` must skip remotely bound runs; only the matching executor may claim them. Unbound runs retain the local worker path.

- [ ] Write concurrency tests proving one claimant wins, wrong executor gets no run, offline executor leaves run queued, and old fencing token cannot write after lease replacement.
- [x] Implement conditional queued-run claim, short-lived run credential, lease heartbeat and cancel acknowledgement.
- [x] Route task dispatch to local or bound executor without double-running.
- [ ] Test worker restart and database claim races; lease expiry, cancellation and caller revocation have targeted coverage.

**Task 2 progress (partial):** migration 074 adds an exact `Agent.runtime_registry_id` binding and remote lease credentials/expiry/fencing columns. The authenticated executor API can claim one queued run, renew its lease while rechecking caller access, receive cancellation state and acknowledge cancellation. The local worker skips concretely bound Agents; expired remote leases fail the old run before a later queued run can claim the slot. Agent configuration now permits binding an owned, online executor advertising protocol v1. Concurrent database claim stress and worker restart acceptance remain outstanding.

Ruling: Agent binding is stored internally for claim routing, but stays out of the product UI until the daemon can execute and complete a run; exposing it now would make an incomplete dispatch path look operational.

### Task 3: Run-scoped identity, events and completion

**Files:**
- Create: `backend/models/execution_event.py`
- Modify: `backend/migrations.py`
- Create: `backend/services/executor_events.py`
- Modify: `backend/routes/executor_api.py`, `backend/routes/tasks_api.py`
- Modify: `frontend/src/pages/TaskDetail.tsx`, run event components/store
- Test: `backend/tests/test_executor_events.py`, task-detail event tests

**Interfaces:**
- Run token is opaque, short-lived, one-run scoped and revocable; it maps server-side to originator, Agent, task, project, executor and fencing generation.
- Event endpoint accepts monotonically sequenced `started`, `text`, `thinking`, `tool_call`, `tool_result`, `usage`, `workspace`, `warning`, and terminal events with strict size limits.
- Completion/failure is idempotent for the same live lease; stale or revoked lease receives 409 and cannot alter run/task state.
- Task detail reads events only after existing task visibility checks; event stream excludes credentials and private data outside caller scope.

- [x] Write tests for sequence replay, oversized payload rejection, event privacy, task visibility, idempotent finalization and stale-token rejection.
- [x] Implement persistent event append/read and terminal callback.
- [x] Present remote event timeline in the existing execution log panel; stop requests are stored for executor heartbeat to observe.
- [ ] Verify failure/cancellation, usage, comments and task status match the existing local worker contract end to end.

**Task 3 progress (partial):** Migration 075 adds an ordered event ledger plus terminal executor identity for idempotency. Executor endpoints enforce run token, executor, fencing generation, lease expiry and fresh caller access; event reads reuse task visibility. Completion writes summary/evidence/usage, an Agent comment and review state, and same-result retries are idempotent. The task detail sidebar now reads and polls remote events alongside the existing local transcript. A fake CLI now exercises claim → process → ordered events → completion through HTTP routes. Failure/result parity coverage and long-run pagination remain outstanding.

### Task 4: Daemon protocol client and cancellable DSh/Codex execution

**Files:**
- Modify: `scripts/runtime-daemon.py`
- Create: `scripts/runtime-executor.py` or focused modules under `backend/runtime_executor/`
- Create: protocol tests for framing, claim loop, cancellation and reconnect
- Modify: `backend/services/cli_provider.py` or dedicated runtime adapters

**Interfaces:**
- Poll with bounded backoff, renew lease before expiry, stop claiming when revoked/offline, and persist only non-secret local executor identity.
- Execute selected CLI with task-scoped workspace and caller context; forward structured events and acknowledge cancellation promptly.
- Support DSh and Codex separately; Codex project work uses supported app-server/session semantics or an explicitly verified equivalent, not the current ephemeral read-only chat command.

- [ ] Add fake-server protocol tests before implementation.
- [ ] Implement reconnect, heartbeat, cancellation and bounded event buffering.
- [ ] Add isolated runtime tests for DSh and Codex; no credentials are included in logs or reports.

**Task 4 progress (partial):** added a daemon claim loop and a separate local CLI runner for DSh/Codex. It uses allowlisted argv without a shell, a temporary working directory, bounded output, event streaming, lease heartbeat, cancellation process-group termination, and terminal callbacks; executor-authenticated runtime reports expose the versioned capability. Agent settings can select a ready owned executor, and the runtime page reflects readiness. A fake Codex executable completed through the real FastAPI claim/event/complete routes. Both installed CLIs were invoked in isolated temporary directories with mocked HTTP callbacks and returned `READY`; this does not prove project-repository execution. Full backend suite: 1052 passed + 18 subtests; frontend suite: 339 passed; TypeScript/production build passed; isolated browser acceptance passed with no console errors. A real daemon/server process run, DSh/Codex protocol reconnect tests, and project workspace/diff lifecycle are still outstanding.

### Task 5: Project resource mapping and isolated Git worktree

**Files:**
- Modify: `backend/models/project_resource.py`, `backend/routes/projects_api.py`, project resource UI
- Create: `backend/runtime_executor/workspace.py`
- Modify: run/result models and migrations
- Test: workspace path/URL/security tests and task-worktree lifecycle tests

**Interfaces:**
- Extend project resources with explicit `github_repo` and executor-bound `local_directory` types. Local path is created only by the bound daemon from its configured workspace root; API callers supply a resource ID, never a host path for execution.
- Validate URL schemes/hosts and reject credentials, loopback/private/link-local destinations, path traversal and symlink escapes before Git operations.
- Worktree is isolated per task/run, follows configured ref, and is finalized on success/failure/cancel. Failure to finalize preserves the workspace and records its safe locator.
- Run stores branch/commit/change summary and a size-limited reviewable diff artifact; no automatic push/merge.

- [ ] Test hostile path, symlink, malicious URL, empty/non-Git repo, concurrent worktree, cancellation, failed cleanup and no-change cleanup before implementation.
- [ ] Implement resource mapping, clone/cache and worktree lifecycle on the executor host.
- [x] Return branch/commit/diff metadata and render it in TaskDetail.
- [ ] Verify source checkout remains unchanged and concurrent runs do not share a write tree.

**Task 5 progress (partial):** `scripts/runtime_workspace.py` validates public Git hosts/refs, rejects non-public DNS targets and symlink workspace roots, maintains a URL-keyed bare Git cache, and creates a per-run Git worktree/branch without modifying the source or pushing remotely. Successful result persistence commits remaining agent edits to that local branch, removes the worktree, and retains the branch. A later sequential run on the same task/executor/resource resumes the latest completed branch; overlapping runs start separate branches. Claims disclose the project Git resource only when the executor owner also owns the project. DSh/Codex run with the checkout as cwd; Codex uses workspace-write sandbox and DSh's headless profile uses its sandbox backend with `DSH_PERMISSION_MODE=workspace-write` pinned by the runner. Branch, commit, changed files and bounded diff chunks are task-scoped run events; the task execution log renders them and offers a permission-gated patch download. The focused workspace/claim/event/client suite now has 25 passing tests; fake local DSh and Codex workspace/diff flows pass. Still missing: local directory/private Git credential mappings, repo-cache garbage collection, cancellation/failure cleanup lifecycle acceptance, merge behavior for overlapping task runs, multi-repository selection, real daemon/server acceptance, and actual project repository runs.

### Task 6: Full parity acceptance and regression

**Files:**
- Modify: `scripts/e2e/run_functional_acceptance.py` or add `scripts/e2e/run_executor_acceptance.py`
- Update: `docs/multica-functional-alignment.md`

- [x] Run real isolated HTTP + DB + daemon + DSh acceptance for project checkout, worktree, events, cancel, diff return and permission revocation.
- [x] Repeat with Codex; verify actual file modification and resulting branch/diff.
- [ ] Exercise two-user isolation, two-executor selection, offline queueing, duplicate claim, restart/fencing, failure preservation and resource removal.
- [ ] Run full backend/frontend/type/build/browser checks and document exact completed/partial/missing Mutica behaviors.

### Local directory resource follow-up (2026-11-16)

`docs/superpowers/plans/2026-11-16-local-directory-resources.md` now implements executor-bound local directories in both `in_place` and Git `worktree` modes. Current daemon capability reporting includes `local_directory_v1` and `local_directory_worktree_v1`; resource creation and task claim are capability-gated to prevent older executors from receiving paths or silently running with the wrong mode. Both DSh and Codex passed real isolated local-directory acceptance in both modes. This does not complete Task 6: private repository auth, multi-repository choice, crash/restart worktree recovery, concurrent task coordination, cache GC, PR/push and caller-checkout return remain open.

### Codex app-server follow-up (2026-11-16)

Codex now defaults to `codex app-server`; `AF_RUNTIME_CODEX_EXECUTION_MODE=exec` is an explicit compatibility mode for existing CLI deployments and deterministic legacy test doubles. The JSON-RPC runner initializes the server, starts or resumes a caller/task/Agent/executor-scoped thread, starts a turn with `approvalPolicy=never` and workspace-write limited to the active checkout, streams assistant deltas/token usage, and interrupts on a stop request. Thread bookmarks are stored under a mode-0700 directory with mode-0600 files. A missed interrupt terminal notification is bounded by a 12-second grace, after which the local app-server process is terminated and cancellation is acknowledged.

Evidence: installed Codex 0.169 completed two real consecutive turns on the same persisted thread; real isolated daemon + HTTP + SQLite acceptance passed for GitHub checkout/worktree, executor-bound local directory/worktree, and local directory/in-place. A real Codex stop request returned cancel-ack with the bounded interrupt fallback. The DSh matrix was rerun against the same code and passed GitHub checkout/worktree plus local-directory worktree and in-place. Backend full regression after updating the legacy test double: **1086 tests passed** with `DeprecationWarning` as errors. Task 6 remains incomplete: duplicate claim and offline queueing still need scenario-level acceptance; private Git credentials, multi-repository selection, cross-executor branch coordination, repository/snapshot GC, push/PR/checkout writeback, and broader Mutica lifecycle/features remain open.

### Worktree crash checkpoint follow-up (2026-11-16)

Worktree runs now persist a private `workspace_checkpoint` before CLI startup. Explicit retry can use it to find and reuse a still-registered dirty worktree; task-detail event reads hide this internal checkpoint. If the branch was committed but the final workspace event was lost, resume accepts only a current tip descended from the checkpoint commit. A resource/task OS lock is inherited by the direct CLI/app-server process, so an orphan that survives daemon death keeps retry from concurrently sharing its worktree. The expired-run dispatcher recovery runs independently from local worker capacity and still requires an explicit user retry.

Evidence: new workspace test covers dirty GitHub worktree reuse after simulated process crash and the commit-before-final-checkpoint gap; process-lock test proves the child retains the lock when the parent descriptor closes without unlock; API tests prove checkpoints can guide later claim resume but stay hidden from the task event endpoint. Extended isolated daemon + HTTP + SQLite acceptance killed the daemon while its fake CLI was still writing, expired the DB lease, restarted the daemon, verified retry waited for the inherited lock, then resumed the same dirty branch and completed. Report: `/tmp/agentflow-project-cancel-yi9k8fow`; DSh and Codex app-server local worktree acceptance reports are `/tmp/agentflow-project-executor-3jzrg9xy` and `/tmp/agentflow-project-executor-l0f_7nhk`. Stale worktree GC now uses private task/resource manifests, refreshes them on heartbeat, locks and validates before cleanup, commits dirty state on the retained task branch, and runs every six hours with a 30-day inactivity threshold. Real daemon + HTTP + SQLite + local-directory worktree execution passed with DSh at `/tmp/agentflow-project-executor-67h5ngjh` and Codex at `/tmp/agentflow-project-executor-qeoarl9n`. Backend regression: **1088 passed** with `DeprecationWarning` as errors. GC does not prune branches, local snapshot refs, or bare caches; clock skew between executor machines is not calibrated. The inherited lock is passed to the direct CLI/app-server process; grandchildren that escape it remain unproven.

### Executor Git credential helper follow-up

Git checkout/fetch now reads only global `credential.*.helper` entries from the executor account and injects them through the Git subprocess environment, while retaining `GIT_CONFIG_GLOBAL=/dev/null` for the Git operation so unrelated global aliases and config do not load. URL-embedded credentials remain rejected; credentials are not put in AgentFlow DB/event/CLI args. Regression uses a real temporary credential helper with `git credential fill`, verifies host-scoped matching and retained environment config. The workspace suite has 19 passing tests; the full backend suite has **1089 passing tests**. Post-change real daemon + HTTP + SQLite task acceptance passed local-directory worktree with DSh (`/tmp/agentflow-project-executor-ckb2dx2i`) and Codex (`/tmp/agentflow-project-executor-8t0_n69x`), plus public GitHub worktree checkout with DSh (`/tmp/agentflow-project-executor-evibkgon`) and Codex (`/tmp/agentflow-project-executor-8zj6w0m_`). This proves the credential helper reaches Git and public clone flows still work; a real private remote was not available, and no platform-scoped credential binding/revocation exists. The existing runtime sandbox/user identity remains the security boundary.

### Multi-repository execution follow-up

Projects can now run all selected GitHub and executor-bound local Git resources in one DSh/Codex run. Each repository gets its own task worktree and branch under a shared run directory (`repo-<resource_id>/`); mixed local/GitHub runs require local resources to use worktree mode. The agent receives the umbrella directory and an explicit repository-directory map. All worktree locks are acquired in stable resource order, preventing overlapping multi-repository tasks from deadlocking. Each repository emits its own checkpoint, workspace result, and diff chunks tagged with `resource_id`; patch download remains apply-ready because paths use the same `repo-<id>/` prefixes as the worktrees. Retry resumes all repositories from the latest terminal run only when that run has a valid checkpoint for every selected resource. Failed partial collection preserves the remaining worktrees for recovery.

Verification: runtime executor/workspace, executor claim/event tests pass, including two-repository Codex execution, resource-scoped changed-file/diff persistence, multi-repository retry restore, mixed local/GitHub claim selection, and refusal of mixed in-place mode. Final backend regression with `DeprecationWarning` as errors: **1094 tests passed**. Real isolated daemon + FastAPI + SQLite + public GitHub multi-repository acceptance now passes with DSh (`/tmp/agentflow-project-executor-wt7usxge`) and Codex (`/tmp/agentflow-project-executor-e6ncvzdc`): each changed one README in each separate worktree, emitted per-resource checkpoints/diffs, returned an apply-ready patch, denied patch download to another user, and cleaned worktrees. `git ls-remote` before/after confirmed both upstream HEAD hashes unchanged. A real private remote remains unverified.

### Remote task mounted-context parity

Remote DSh/Codex task claims now assemble the same caller-scoped Agent inputs as the in-process task/chat path: active mounted skills (including bounded attached-file contents), relevant Agent memory and indexed documents, mounted project memory-space entries, team role/instructions/material snippets and the `<team_actions>` protocol, plus project context. Each source is re-resolved at claim time with the initiating user's current access; context shares the existing 20,000-character claim-prompt bound. Executor claim regression proves an authorized private skill, an attached skill file, relevant Agent memory, team instructions, and team action syntax reach the remote Agent prompt. Backend full regression after this follow-up: **1095 tests passed** with `DeprecationWarning` as errors.

At the time this entry was written, a server-side tool-call bridge was not yet implemented; the follow-up below supersedes that status.

### Remote task AgentFlow tool bridge (2026-11-16, partial)

- Remote task claims now append the caller's authorized fixed tool catalog. A run-scoped endpoint rechecks the original caller, Agent/task access, lease/fencing token and tool permission, executes through the same `agent_chat_tools.execute` implementation used by chat, limits calls to three per run, and stores tool-call/result events. No caller cookie or broad user credential is sent to the executor.
- Codex app-server task turns recognize the strict `{"tool_call":{"name":"…","arguments":{}}}` response, call the server endpoint, and resume the same Codex thread with the bounded result. The API regression uses a real FastAPI/SQLite executor lease and a stubbed isolated tool action; claim, event and parser regressions pass.
- DSh headless tasks now use the same strict JSON tool envelope and run-scoped endpoint; after a tool result, the executor starts a continuation invocation with the original prompt and bounded prior tool history. The implementation keeps heartbeat/cancel handling active for every DSh round and returns only the final response to the user-facing stream.
- Fake Codex app-server and fake DSh process regressions both exercise a complete tool-request → server response → final answer loop. The API integration test separately verifies the real lease, executor identity, caller recheck and event writes. These prove protocol wiring but not model reliability.
- Real-model smoke acceptance has now completed on both CLIs for a read-only `list_projects` tool request. DSh discovered the per-run native MCP tool and returned the canary result; Codex app-server invoked a native dynamic tool using its `item/tool/call` request and continued to a final answer. These runs used a local HTTP response stub, not deployment data. The authenticated FastAPI/SQLite lease test separately verifies run-token-only authorization, caller-scoped tool execution and event persistence.
- **Still unverified:** a full single-chain real-model run through the actual FastAPI tool endpoint, an approved MCP write, permission revocation during execution, and multi-tool/read-write combinations. Native external MCP servers remain server-side; the bridge exposes the existing `list_mcp_tools` / `call_mcp_tool` functions so AgentFlow can enforce caller ACLs and approval before connecting.
- Codex app-server dynamic tool definitions are installed at `thread/start`; the persisted thread bookmark includes a tool-schema fingerprint so changed mounts/permissions start a fresh thread rather than reusing a stale tool set. Codex dynamic tools require the app-server experimental API capability to be negotiated during `initialize`.
- Regression: executor claim/API and runtime client tests pass; full backend suite **1099 passed** with `DeprecationWarning` treated as an error; `py_compile` and `git diff --check` pass. One initial DSh smoke attempt used an intentionally sparse test environment without the service `PATH` and selected the system's obsolete Node; rerunning with the installed Node 22.23.1 succeeded. Runtime deployments must keep `AF_RUNTIME_CLI_DSH_NODE` / service `PATH` pointed at Node 22.19+ or 24+ as required by the installed DSh package.

### Native tool event ordering and real HTTP acceptance (2026-11-16)

- Real DSh execution exposed a lease-expiry bug missed by the simulated CLI loop: the run-scoped tool API writes `tool_call` and `tool_result` into the shared event ledger, while the executor's local sequence counter did not advance. Its next text event got HTTP 409 (`事件序号必须为 5`), the daemon abandoned that run, and the lease later expired.
- The executor now recognizes only this explicit sequence-conflict response, resynchronizes to the server's expected sequence, and retries the same event (bounded to four attempts). Other 409 errors retain their existing handling. Regression simulates server-generated tool events between DSh's own events and verifies the stale event is retried at sequence 5.
- Real isolated FastAPI + SQLite + executor daemon + installed CLI acceptance now passes for both DSh and Codex. Each made one real `list_projects` call through the run-scoped HTTP tool endpoint, returned the isolated canary, persisted the tool call/result events, completed the task successfully, and removed the lease. Reports were printed by `scripts/e2e/run_runtime_tool_acceptance.py`; successful fixtures were cleaned automatically.
- Verification: targeted executor/event regressions **8 passed**; full backend regression with `DeprecationWarning` as errors **1106 passed, 34 subtests passed**; both real CLI acceptance runs passed. Task 6 remains incomplete: cancellation/revocation and write-tool scenarios need real CLI acceptance; cross-user/executor concurrency, offline queueing, and the broader Mutica feature matrix remain open.

### Approved writes, live permission revocation, and Codex lease heartbeats (2026-11-16)

- Extended the isolated CLI acceptance to cover `create_project` and MCP write approval. Both DSh and Codex created a project through the caller-scoped tool endpoint and verified it through `/api/projects`. Both also called a real temporary stdio MCP server: first invocation produced `approval_required`, the acceptance user approved through `/api/approvals/{id}/respond`, the Agent retried with the same arguments and approval ID, the external side effect happened exactly once, and the approval was consumed.
- A regression test found that Codex app-server heartbeat logic was unreachable due to indentation under the tool callback's `return`. Heartbeat polling now runs from `app_server_tick`; the Codex tool-loop regression forces a heartbeat and asserts the actual endpoint call.
- Tool execution now rechecks that the original caller still has the specific tool capability after the external tool returns. If permission was revoked mid-call, it records cancellation, rejects the result, and does not append `tool_result`. Regression first failed because execution returned the tool result; it now verifies the revoked capability is rejected and no result is persisted.
- Real slow read-only MCP revocation acceptance now passes with DSh (16.43s) and Codex (25.11s), both below the 45s lease expiry. Each run ends `cancelled`, has a terminal cancellation event, persists no `tool_result`, and releases the lease. This proves revocation handling for a slow in-flight read; an external side effect already committed before revocation cannot be rolled back.
- Task 6 still lacks scenario acceptance for two-user/two-executor concurrency, offline queueing, duplicate claims, resource removal, and several failure/restart combinations; general Mutica parity remains open.
- Final regression after the heartbeat and post-tool permission recheck: backend **1107 passed, 34 subtests passed** with `DeprecationWarning` as errors; Python compileall and `git diff --check` pass. The updated acceptance harness was rerun: approved MCP write succeeded on DSh (30.14s) and Codex (21.01s); the latest DSh/Codex permission-revocation runs succeeded at 16.43s / 25.11s.
- Concurrency/offline acceptance follow-up: two simultaneous authenticated claims for the same queued run were run against the isolated live API; exactly one returned the run, the other returned empty, and the database ended with one running run and one lease. Offline queueing was then exercised separately for both DSh and Codex: no claim was returned, the run stayed `queued`, and no lease was created. The first offline check caught a test-fixture timezone bug (local wall time written into a naive UTC DB column); the fixture now writes UTC explicitly. This closes the scenario-level duplicate-claim and offline-queue evidence, but not two-user/two-executor isolation or broader lifecycle parity.
- Executor isolation regression now exercises the API with two valid owners and two online executors owned by Alice: Bob cannot claim Alice's run, nor can Alice's second executor claim a run bound to her first executor. Both denied attempts leave the run queued and lease-free; the exact bound executor then claims it. The focused test and full backend regression pass (**1101 tests**, `DeprecationWarning` as errors); changed Python files compile and `git diff --check` passes. This covers claim isolation only; cross-user tool/event/patch access and the remaining Mutica feature matrix still require separate evidence.
- Project resource revocation follow-up: changing a repository ref/default-branch hint or local checkout path/mode, and deleting a resource, now invalidates remote DSh/Codex runs for that project's owner-bound Agents. Queued runs become `cancelled` with a terminal event; active runs receive a warning event and `cancel_requested_at`, and their authenticated executor observes the stop request on heartbeat. The route change and heartbeat were exercised through the isolated authenticated FastAPI/SQLite harness, including a simultaneously queued run. Resource API suite: **13 passed**; full backend regression: **1103 passed** with `DeprecationWarning` as errors; py_compile and `git diff --check` pass. This API-level test did not start the daemon or a CLI child; process-level daemon acceptance follows below.
- Task dispatch readiness follow-up: `queue_auto_dispatch` previously created runs even when a direct Agent had become `archived`/`disabled`; team/squad child transitions also occurred before this readiness was resolved. The local worker then failed such runs while the remote claim path left them unclaimable. It now declines the run for unavailable Agents/leaders and only advances the leader child after all queue/dedup gates pass; executor-offline tasks remain queueable. New direct Agent and archived squad-leader regressions reproduce both cases. Full backend regression: **1105 tests passed** with `DeprecationWarning` as errors; changed Python files compile and `git diff --check` passes.
