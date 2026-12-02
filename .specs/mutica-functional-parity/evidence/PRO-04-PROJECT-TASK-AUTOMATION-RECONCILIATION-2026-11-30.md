# PRO-04 project tasks, automation and execution reconciliation — 2026-11-30

## Reconciliation decision

The initial comparison found a concrete gap: Mutica automations can bind a project and pass it into both task creation and `run_only` executor context; AgentFlow's `Automation` model had no `project_id`, and `_ensure_automation_task` created its WorkItem without a project association. The implementation checkpoint below closes that code gap. `PRO-04` remains **partial evidence** because a current-version offline/online browser flow, real-runtime failure/revocation outcome, and same-fixture Mutica comparison remain unverified. No T09 state/count changes.

Fixed Mutica target: SHA `757732a205239357e8893ffbf20b8cb465bc1a83`.

## Fixed Mutica project execution contract reviewed

- A Project is related to user work through `issue.project_id`; the issue APIs create/assign work and the normal task listener dispatches eligible assignments.
- Mutica Autopilot accepts an optional `project_id` and validates that the project belongs to the automation's workspace (`handler/autopilot.go::parseAutopilotProjectID`).
- In `create_issue` mode, `service/autopilot.go::dispatchCreateIssue` refreshes the Autopilot at dispatch time and writes its current `ProjectID` onto the newly created issue. The fixed source test `TestAutopilotCreateIssueAssociatesConfiguredProject` asserts the relationship; `TestAutopilotDispatchUsesCurrentProjectBinding` asserts it uses the latest binding after an edit.
- In `run_only` mode, the task has no issue row, but `ClaimTaskByRuntime` follows `autopilot_run_id` to the Autopilot and populates Project ID/title/description/resources in the executor claim. `handler/daemon_test.go::TestClaimTask_AutopilotRunOnly_PopulatesWorkspaceAndProjectContext` covers that path.
- This leaf covers only project association and project context propagation. Schedule/webhook delivery, retry/recovery, idempotency, and general automation lifecycle remain in `AUTO-03`; do not count them twice here.

## AgentFlow evidence reused without rerunning

- `CORE-PRIMARY-01` records disposable-MySQL project task access/assignment, Project→Scene API invocation with project memory/run scope, and chat `@Scene` output. Its React slice covered task detail and scene invocation.
- `CORE-BROWSER-01` covers Project creation without mandatory Agent/workflow, project task creation/detail, Project→Scene association and run history in offline and online modes, and chat `@Scene` with no task side effect. Its online runtime is a deterministic DSh fixture, not a real provider.
- `CORE-ASSIGN-BROWSER-01` verifies Project task detail, offline human assignment without an Agent run, and online Agent assignment with one queued run. `CORE-TEAM-ASSIGN-BROWSER-01` verifies a Project task assigned to a Team creates one Leader child retaining the Project ID and one queued Leader run. `CORE-TASK-TEAM-ASSIGN-UI-01` covers authorized Team selection in Task Detail.
- These records establish project-linked task creation and manual dispatch UI paths. They do not provide a same-fixture Mutica comparison or a real provider execution/failure/revocation pass.
- AgentFlow Project→Scene is an additional product path: `projects_api.py::api_invoke_project_scene` calls `execute_scene` with `trigger_source="project"`, project ID, and workspace ID. Keep this separate from Mutica's project-bound Autopilot; it does not fill the missing Automation→Project relationship.
- `models/automation.py::Automation` has no `project_id`. `services/automation_executor.py::_ensure_automation_task` calls `collab_service.create_item` without `project_id`, so an automation-derived task does not join the Project's task list or inherit its project execution context.

## 2026-11-30 implementation checkpoint

- Added nullable `Automation.project_id` with MySQL migration `205_automation_project_binding` and a restrictive Project foreign key. Create/update validate exact workspace and `can_use_project`; public read access alone cannot bind a Project. Project list readback now supplies `can_use` for the selector.
- `project_id` is part of every new immutable RuleVersion snapshot. Existing rule versions without that field remain unbound. A run therefore retains the project selected at admission even if the Automation is later rebound.
- Executor rechecks the originating user's workspace, Automation write access, and Project-use permission before creating a task. Both `create_issue` and `run_only` pass the snapshotted Project ID to the normal WorkItem queue. Project deletion returns 409 while an Automation still refers to it; clear/change the binding first.
- UI adds an optional usable-Project selector at creation and a separately saved binding section on existing Automations. It displays the current Project when readable and permits clearing a binding whose use grant was revoked. Project→Scene remains separate.
- New MySQL/API/executor/migration regressions first failed against the missing behavior, then passed. The affected backend modules plus fresh-schema/migration checks passed **110/110** in **508.205 s**. The full Automations React test file passed **27/27**; TypeScript `tsc --noEmit` passed. Existing project/task/Scene browser evidence was reused; no browser was run for this Automation-specific UI flow.
- Delivery evidence and implementation plan: [design](../../../docs/superpowers/specs/2026-11-30-automation-project-binding-design.md), [plan](../../../docs/superpowers/plans/2026-11-30-automation-project-binding.md). T09 remains **80 leaves: 67 partial / 6 unassessed / 5 aligned / 2 intentional differences**; `PRO-04` remains partial.

## Finite residuals

1. Run a current-version offline/online browser flow that creates or edits a Project-bound Automation, dispatches it, and reads the task under that Project. The React component tests are not browser evidence.
2. Compare the paired Mutica/AgentFlow execution using the same project, owner, trigger, and task fixture; the current MySQL tests establish AgentFlow behavior but not same-fixture parity.
3. Exercise real runtime failure and access revocation after queue admission; the new executor gate test uses the real MySQL queue and AgentFlow permission helpers, but not a live provider.
4. General schedule/webhook retry, recovery, and idempotency remain in AUTO-03 and are not counted here.
