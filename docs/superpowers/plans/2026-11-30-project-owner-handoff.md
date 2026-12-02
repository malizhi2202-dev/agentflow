# PRO-02-OWNER-HANDOFF-01 Project Owner Transfer

## Batch boundary

Maximum four active hours. Implement the selected conservative handoff design for project ownership within the current workspace. Do not alter workspace roles, Agent/scene/executor ownership, task assignments, or Team leads.

## Contract

- Current project owner or global admin may transfer to a different active member of the same workspace.
- Transfer updates project owner and project MemorySpace, entries, and documents atomically, preserving IDs/content/paths. The new owner is removed from `ProjectMember` if already present; the former owner is retained or added as a project member.
- Existing lead assignment remains separate from ownership. Never transfer a private Agent, scene, runtime executor, local directory, credential, or external account.
- Reject transfer with stable blocker codes and no mutations if a local-directory binding, queued/running project file operation, or private project Agent/scene reference unavailable to the recipient exists.
- Insert a database audit row in the same transaction with project identity and old/new owner IDs only. Avoid memory content, paths, and credential details.
- Serialize ownership transfer with project mutations that can create/alter handoff blockers; concurrent attempts must produce at most one successful transfer.
- Project Members UI shows current owner, offers only active workspace-member candidates, asks for explicit confirmation naming the recipient, renders blocker feedback, and refreshes owner/member/memory state after success.

## Implementation sequence

1. Add failing disposable-MySQL API cases to `tests.test_project_members` for successful transfer/readback, memory row ownership preservation, owner/member normalization, ineligible/unauthorized targets, each blocker with no side effects, audit rollback/contents, and concurrent attempts.
2. Run only the new focused tests and confirm expected failures.
3. Add a transaction-scoped handoff service/route, stable blocker response, row locks for project/memory/resource/file-operation writes, and transactional `AuditLog` insertion.
4. Add failing ProjectMembers UI tests for eligible candidates, named confirmation, blocker display, and refresh; then implement the owner transfer controls.
5. Run focused MySQL modules (`tests.test_project_members`, `tests.test_project_file_operations`), focused ProjectDetail component tests, frontend typecheck/build, Python compilation, scoped diff checks, and the T09 ledger checker. Do not rerun unrelated suites or T19 gates.

## Acceptance evidence and limits

Direct MySQL/API tests must prove the complete transfer transaction and non-transfer failure matrix; UI component tests must prove the offered operation and its feedback/readback. Full offline/online browser and deployment health remain T19. If an ownership blocker cannot be serialized with its writer, do not claim race-safe transfer; add the required shared row lock before signoff.

## Result

Accepted on 2026-11-30. `tests.test_project_members` passed **8/8**, `tests.test_project_file_operations` **8/8**, the focused ProjectMembers/ProjectDetail UI suites **13/13**, and the production frontend build passed. The new MySQL cases exercise the blocker and audit-failure rollback paths; file-operation tests exercise the lock-sharing regression. See [PRO-02 acceptance evidence](../../../.specs/mutica-functional-parity/evidence/PRO-02-OWNER-HANDOFF-2026-11-30.md). Browser and deployment health remain T19.
