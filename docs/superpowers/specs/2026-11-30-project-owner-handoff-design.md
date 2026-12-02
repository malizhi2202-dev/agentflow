# Project Owner Handoff Design

## Intent

Allow a project owner to hand project ownership to another active member of the same workspace. This closes the `PRO-02` acceptance gap for owner transfer and readback while preserving the existing boundary between project ownership and project lead assignment.

## Goals

- The new owner can manage the project and its project memory after transfer.
- The former owner remains able to participate as an ordinary project member.
- The handoff cannot grant access to the former owner's private Agent, scene, runtime executor, or local directory.
- The project and memory ownership change atomically and are auditable.

## Non-goals

- Changing workspace membership or workspace roles.
- Transferring ownership of Agents, scenes, executors, Git credentials, or external accounts.
- Changing task assignees or Team/lead assignments.

## Approaches considered

1. **Conservative handoff (selected for `PRO-02-OWNER-HANDOFF-01`).** The target must be an active member of the same workspace. Transfer is rejected while owner-bound local-directory resources, active project file operations, or private Agent/scene references unavailable to the target remain. The project MemorySpace and its entries/documents move with the project. The former owner becomes a project member. This avoids silent data loss and privilege inheritance; the owner must explicitly remove or replace blocking links first.
2. **Automatic detach.** Transfer the project and memory, automatically clear inaccessible Agent/scene references and detach local directories. Local files remain on disk, but project configuration is changed during handoff. This is more convenient but can silently disrupt project execution.
3. **Two-party acceptance.** Use the conservative resource checks, but create a pending handoff that the target must accept. This reduces accidental transfers but adds a new state, expiry/recovery behavior, and more UI.

## Proposed contract

- The current project owner or an existing global administrator may initiate a transfer to a different, active member of the project's workspace, following the current project owner/admin authorization pattern.
- The route locks the project and validates target membership and all handoff blockers in the same transaction. A blocker returns `409` with stable blocker codes and readable descriptions; it makes no changes. Blockers include an owner-bound local-directory resource or active file operation, and a private Agent/scene reference the recipient cannot access.
- On success, update `Project.owner_id`; update the project's `MemorySpace.owner_id`, `MemorySpaceEntry.owner_id`, and `MemorySpaceDocument.owner_id`; remove the target's redundant ProjectMember row; add the former owner as a ProjectMember if absent. Keep content, document paths/chunks, visibility, project members, tasks, and Agent mounts unchanged.
- Keep `Project.lead_kind`/`lead_id` separate from `owner_id`. Preserve Team lead assignments because they are collaboration references, not ownership grants.
- Record an audit event naming the project and the old/new owner IDs. Do not include memory contents, local paths, credentials, or private runtime details in the event.
- Add a project-member panel action that selects only eligible workspace members, shows the current owner, requires a confirmation naming the recipient, and refreshes project/member/memory state after success.

## Acceptance

- Owner transfer to an active workspace member succeeds; project detail and member list read back the new owner; the former owner appears as a member and the recipient does not appear twice.
- MemorySpace, entries, and documents remain readable/editable by the new owner with their IDs/content unchanged; former-owner project membership follows the standard member rights.
- Reject cross-workspace, inactive, unknown, duplicate/current-owner, and unauthorized targets without mutation.
- Reject a handoff with an old-owner local-directory binding, queued/running file operation, or private Agent/scene reference unavailable to the target; assert project, memory, members, and audit state are unchanged.
- Concurrent attempts serialize: at most one new owner is recorded, with deterministic readback.
- UI only lists eligible recipients, confirms the handoff target, reports blockers, and refreshes the owner/member display.

## Constraints and implementation boundaries

- Follow existing project owner/admin checks, selected-workspace scoping, and audit patterns. The recipient must already be a member of the selected project workspace.
- No schema migration is expected: ownership columns already exist on Project and project-memory rows.
- Use the existing MySQL-backed project-member integration harness and focused Project Detail/ProjectMembers UI tests; do not rerun unrelated suites or T19 gates.
- Bounded batch `PRO-02-OWNER-HANDOFF-01` is implemented and accepted. The product choice is the conservative handoff described above; focused evidence and limits are recorded in [PRO-02 owner handoff acceptance](../../../.specs/mutica-functional-parity/evidence/PRO-02-OWNER-HANDOFF-2026-11-30.md). Full browser/deployment checks remain in T19.
