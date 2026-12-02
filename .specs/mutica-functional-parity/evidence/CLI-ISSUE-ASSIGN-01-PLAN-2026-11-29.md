# CLI-ISSUE-ASSIGN-01 implementation plan

**Goal:** Add a user-scoped CLI task assignment action that preserves Mutica's assignment, unassignment, actor resolution, and no-start behavior through AgentFlow's task API.

**Architecture:** Extend the existing Python `agentflow_cli.py` parser with `issue assign`. Resolve an actor name or ID from the selected workspace's member, Agent, and Team directories, then use the authenticated task assignment endpoint as the authority for visibility and mutation. A Team is the canonical AgentFlow equivalent of Mutica's Squad; `--no-start` maps to `start:false`, which records the assignment and suppresses run admission.

**Tech stack:** Python argparse, urllib, unittest subprocess harness, FastAPI task assignment endpoint, disposable MySQL test runner.

**Spec:** `.specs/AGENTFLOW-DELIVERY-GOAL.md`; Mutica action contract: `.specs/mutica-functional-parity/evidence/T09-CLI-TASK-FAMILY-2026-11-29.md`.

## Global constraints

- Use the caller's PAT and workspace; do not add privilege escalation or bypass API ACLs.
- Keep explicit `--to` and `--to-id` mutually exclusive; reject ambiguous actors.
- Unassignment must send both actor fields as explicit null; `--no-start` with unassignment is invalid.
- A normal Agent/Team assignment can queue work according to the existing API gate; `--no-start` must leave assignment durable and create no run.
- This batch adds one CLI action only; it does not sign off ISS-02, other CLI actions, T09, or the whole delivery goal.

## Review focus

- Missing/invalid workspace and unavailable directory endpoints fail without assignment writes.
- Ambiguous actor name/ID is rejected without choosing an arbitrary actor.
- Caller authorization remains enforced by workspace-scoped reads and `POST /api/tasks/{id}/assign`.
- `--no-start` and `--unassign` preserve the exact queue/no-run side effects.
- HTTP errors do not echo the bearer token.

## Task 1 — CLI contract tests

**Files:** Create `backend/tests/test_agentflow_cli_issue.py`; test `scripts/agentflow_cli.py` through the existing subprocess + local HTTP-server pattern.

- [ ] Add tests for name lookup, exact ID lookup, ambiguous lookup, normal assignment payload, explicit unassignment payload, `--no-start` mapping to `start:false`, invalid flag combinations, workspace header/bearer authorization, missing or invalid workspace, unavailable directories, and non-leaking HTTP errors.
- [ ] Run the new tests and confirm they fail because `issue assign` is not a recognized command.

## Task 2 — CLI implementation

**Files:** Modify `scripts/agentflow_cli.py` and the existing CLI section in `README.md`.

- [ ] Add the nested `issue assign` parser with positional task ID, workspace ID, `--to`, `--to-id`, `--unassign`, `--no-start`, expected revision, and JSON/table output.
- [ ] Add bounded directory readers and deterministic ID → exact-name → unique-substring resolution over members, Agents, and active Teams; reject all-failed directory reads and ambiguity.
- [ ] Send explicit null assignment fields for unassign, map `--no-start` to `start:false`, and pass through expected revision when supplied.
- [ ] Run the CLI test module and confirm all assertions pass.
- [ ] Document Agent/Team/member assignment, ID selection, unassign, and `--no-start` usage.

## Task 3 — Live CLI-to-API acceptance

**Files:** Create `backend/tests/test_agentflow_cli_issue_mysql.py` using `AuthHarness`; bridge the CLI HTTP calls into the real authenticated FastAPI `TestClient` and disposable MySQL fixture.

- [ ] Invoke the production `issue_assign` path for an accepted Agent task with `--no-start`; assert workspace scoping, persisted assignment, and zero runs.
- [ ] Invoke `--unassign` through the production path; assert both assignee fields clear without creating a run.
- [ ] Invoke the production path for a second accepted Agent task without `--no-start`; assert a durable queued run with the selected Agent.
- [ ] Invoke the production path for an owned Team target; assert the Leader child/run is queued exactly once.
- [ ] Reject a stale expected revision through the real API and assert there is no assignment or run side effect.
- [ ] Reject assignment to another user's invisible task and assert there is no assignment or run side effect.
- [ ] Run the test and inspect persisted task/run rows, not only returned CLI JSON.

## Task 4 — Queue/API regression acceptance

**Files:** Reuse existing task assignment tests; no unrelated source changes.

- [ ] Run only the existing disposable-MySQL route cases for `start:false`, normal queued assignment, member assignment/revision update, and Team Leader dispatch/deduplication.
- [ ] Record commands, exact pass counts, test fixtures, and the CLI-vs-Mutica Team/Squad vocabulary mapping in `CLI-ISSUE-ASSIGN-01-2026-11-29.md`.
- [ ] Reopen only if this command or the API contract changes.

**Out of scope:** task name/key resolution, all other Mutica CLI commands, full CLI role/error matrix, real provider execution, and T19.

**Timebox:** 2026-11-29 18:05–19:35 Asia/Shanghai.
