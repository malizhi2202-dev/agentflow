# Automation → Project Binding Design

## Contract

AgentFlow Automation has one optional Project association (`project_id`, nullable). It is a live configured reference for future runs, but each run uses the immutable rule-version snapshot captured when it was queued. Existing pre-binding rule versions have no Project, so they remain unbound.

The selected Project must belong to the Automation workspace and the editing/creating human must pass `can_use_project`; public visibility alone grants read access, not use. The executor rechecks the run initiator's current workspace membership, Automation write permission, and Project-use permission immediately before dispatch. Loss of Project access fails the run closed and creates no WorkItem.

Both `create_issue` and `run_only` use the normal WorkItem pipeline with the snapshotted Project ID. This gives the task Project readback, task-list placement, and the normal project execution context. Project→Scene remains a separate feature.

Project deletion is rejected with HTTP 409 while an Automation references it. The owner must first clear or change the Automation binding; this preserves rule-version history and avoids silently changing future run behavior.

## Boundaries

- No many-to-many association, task auto-creation at configuration time, or implicit project permission grant.
- No changes to schedule/webhook idempotency, retry, recovery, or scene invocation; those remain in AUTO-03 and the Scene path.
- Existing Automation versions lacking `project_id` resolve as unbound.
- Persistence remains MySQL-only.

## Acceptance

- Create, change, and clear a Project binding through the API; each effective change creates an immutable rule version.
- Reject nonnumeric, cross-workspace, public-read-only, and revoked Project use.
- Snapshot selection at enqueue time; later rebinding does not move an already queued run.
- At execution, deny a run whose initiator has lost Project-use permission; allow a currently authorized initiator.
- Both execution modes create a WorkItem with the snapshotted Project ID and normal queue dispatch.
- Project deletion returns 409 until the binding is cleared.
- UI allows selecting/clearing only usable Projects and shows the current binding.
