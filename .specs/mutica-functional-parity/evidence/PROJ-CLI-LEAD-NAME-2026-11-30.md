# Project CLI lead display-name resolution (2026-11-30)

## Scope

Implement the Mutica-compatible `--lead` display-name path for AgentFlow `project create` and `project update`. This closes only the name-resolution behavior slice; it does not sign off either CLI action or a T09 leaf.

## Frozen Mutica contract

- Baseline: `757732a205239357e8893ffbf20b8cb465bc1a83`.
- `server/cmd/multica/cmd_project.go::runProjectUpdate` resolves `--lead` through `resolveAssignee` in `cmd_issue.go`, using workspace members and Agents.
- Resolver precedence is identifier/alias, exact name, then partial name. Multiple matches at the winning precedence are an error. Failure to obtain a complete candidate directory must not silently pick a candidate.
- Mutica's member candidate includes an email alias. AgentFlow's workspace member endpoint does not expose member email, so this alias behavior remains an explicit difference.

## AgentFlow implementation

- `scripts/agentflow_cli.py::_project_lead` is shared by project create/update. Typed `user:<id>`, `member:<id>`, `agent:<id>`, and `team:<id>` forms keep their direct behavior (`user` maps to the API's `member` kind).
- Untyped input trims whitespace and leading `@`/`＠`, then fetches the caller's `/api/workspaces/{workspace_id}/members` directory and the existing visibility-filtered `/api/agents` list. The resolver checks ID, case-insensitive exact name, then case-insensitive substring; it returns only a unique result.
- Ambiguous, missing, malformed, or unavailable directory results fail before the project write. The project API validates the selected member/Agent again when persisting the lead.
- The Agent directory source is the existing visibility-filtered API rather than a workspace-filtered Agent query. This keeps lookup within the caller-visible set, but is not identical to Mutica's workspace-scoped listing and should remain visible in the parity decision.

## Evidence

- `backend/tests/test_agentflow_cli_project.py` exercises exact member resolution ahead of partial candidates, unique partial Agent resolution, ambiguity across a member and Agent with typed-ID guidance, missing names, directory HTTP failure, create-time member-name resolution, and workspace header propagation. The full focused file passed: **18/18**.
- `backend/tests/test_project_resources.py::ProjectResourceApiTests.test_project_cli_update_lead_display_names_round_trip` starts the real API, authenticates a real CLI subprocess with a PAT, updates a project using an exact member name and then a partial Agent name, and reads the final lead from MySQL. Passed against disposable MySQL: **1/1**.
- RED was recorded before the implementation: four focused fake-server cases and the live CLI/MySQL round-trip failed because names were rejected by the typed-ID-only parser. The focused tests passed after implementation.
- Help output was checked with `python3 scripts/agentflow_cli.py project update --help`; it describes member/Agent names and typed IDs.

## Verification commands

```text
PYTHONPATH=backend python3 -m unittest tests.test_agentflow_cli_project -v
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_project_resources.ProjectResourceApiTests.test_project_cli_update_lead_display_names_round_trip -v
python3 scripts/agentflow_cli.py project update --help
```

The command results above were captured before documentation-only ledger updates. After documentation updates, changed-file `py_compile` and scoped `git diff --check` passed; the new evidence file has no trailing whitespace and ends with a newline. `python3 scripts/check_mutica_acceptance_ledger.py` reported **80 unique leaves: 67 partial evidence / 6 unassessed / 5 verified aligned / 2 verified intentional difference; task summary matches**.

## Remaining limits

- The workspace member directory omits email, so `--lead <member-email>` cannot match as in Mutica.
- AgentFlow uses its visibility-filtered `/api/agents` result; this is not the same query scope as Mutica's workspace Agent directory.
- Mutica Go tests were not run. Other project create/update role and error tuples, explicit-empty behavior beyond the tested fields, concurrent updates, and in-flight execution-context effects remain open.
- Project CLI formal action signoff remains **0/10**; T09 remains **67 partial evidence / 6 unassessed / 5 verified aligned / 2 verified intentional difference**. No leaf status changed from this batch.

## 2026-11-30 source-scope adjudication

The email-alias and Agent-directory query differences above are now explicitly adjudicated as intentional AgentFlow access-model choices; see [lead lookup scope decision](PROJ-CLI-UPDATE-LEAD-LOOKUP-SCOPE-2026-11-30.md). Current project CLI action sign-off and T09 counts are recorded in [DELIVERY-STATUS.md](../../../DELIVERY-STATUS.md). The original test counts and source observations above remain historical evidence.
