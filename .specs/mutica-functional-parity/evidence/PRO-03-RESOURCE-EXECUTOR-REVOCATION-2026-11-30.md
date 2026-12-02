# PRO-03 bound resource executor revocation — 2026-11-30

## Decision and scope

The resource-bound executor revocation pair is now exercised end to end with a real DSh runtime and a disposable MySQL schema. Revocation cancels queued runs for Agents bound to that executor, requests stop for its in-flight runs, preserves durable output already returned, and prevents new claims. The separate credential contract was adjudicated as an intentional security difference; see [disposition](PRO-03-CREDENTIAL-CONTRACT-DISPOSITION-2026-11-30.md). The leaf status is now `verified intentional difference`; T19 remains a separate final gate.

## Implementation

- `runtime_executor_service.revoke` marks the credential revoked in the same transaction that finds affected runs. Queued runs become `cancelled` with reason `executor_revoked` and an execution event. Running runs receive a cancellation request and warning event; their run lease remains until the executor acknowledges stop or lease recovery takes over.
- A revoked executor cannot report, fetch profiles, claim tasks, emit run events, call tools, or complete work. Only the heartbeat and cancel-ack routes have a narrow exception: the old installation token, run token, executor ID, run ID, and fencing generation must all match an existing run already marked for cancellation.
- That restricted heartbeat returns the stop request without renewing the lease. The daemon can stop its process scope and acknowledge cancellation, while a stale or malicious client cannot keep the task slot alive.
- Existing summary and execution events are retained. The run token does not authorize another run or any general executor operation.

## Evidence

- TDD regression cases in `backend/tests/test_executor_claims.py` were observed failing before implementation: running revocation left `cancel_requested_at` empty; queued revocation left the run queued. After implementation both passed.
- Disposable-MySQL focused regression run passed **4/4**: running stop/output preservation, queued cancellation, existing heartbeat/cancel-ack, and existing token rotation/revocation behavior. Python compilation passed for changed services, routes, tests, and acceptance script.
- Real DSh headless acceptance command:

  ```sh
  ACCEPTANCE_RUNTIME=dsh ACCEPTANCE_CANCEL_MODE=executor_revoke \
    AGENTFLOW_TEST_DATABASE_URL=mysql+pymysql://root@127.0.0.1:3307/agentflow \
    PYTHONPATH=backend:scripts:scripts/e2e \
    python3 scripts/e2e/run_project_executor_real_cancel_acceptance.py
  ```

  Result: `passed=true`; local-directory project run was `cancelled` with `cancel_reason=executor_revoked`; the pre-revocation event sequences remained present; a second queued task was cancelled without starting; a new claim using the revoked credential returned **401**; the DSh child process and execution scope stopped; local-directory lock and temporary workspaces were cleaned. The final event types were `started`, `started`, `started`, `warning`, `cancelled`.
- The harness provisions only the acceptance identity's default-workspace member row inside its random `af_test_*` schema. It never writes the configured source schema. One earlier harness attempt exposed this missing fixture membership (project creation 404); after correcting the fixture, the full DSh acceptance passed.
- Cleanup reported success for the disposable schema, isolated DSh daemon, API server, execution scope, client, and temporary root. No Codex runtime or external project path was used.

## Limits and remaining work

- The real-DSh test proves the bound local-directory resource path. The Git resource remains covered by the separate browser attach-and-run evidence; this test does not repeat Git cloning.
- The executor-rotation API behavior is covered by the focused identity regression (old token rejected, new token accepted, then revoked token rejected). It does not establish a Mutica resource-credential rotation feature: the fixed Mutica source has no separate credential entity/API and permits inline URL user-info. AgentFlow intentionally rejects password-bearing Git URLs and rotates installation credentials, not repository secrets. This contract disposition must be recorded separately before changing PRO-03 leaf status.
- No broad suite, browser rerun, deployment check, T19 gate, or T09 promotion was performed.
