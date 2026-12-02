# Team/Squad Unification Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Team the only mutable owner, membership, roster, visibility, lifecycle and authorization entity while keeping old squad identifiers resolvable during migration.

**Architecture:** Add a unique durable `legacy_squad_id` link from canonical Team to each migrated Squad. Migrate live Squad behavior and all compatibility API calls through Team services; old task/project/automation identifiers resolve through the stable mapping. Do not silently merge ambiguous records or drop historical references.

**Tech Stack:** FastAPI, SQLAlchemy, MySQL migrations, React, unittest/MySQL isolation runner, Playwright acceptance runner.

**Spec:** `.specs/mutica-functional-parity/DESIGN.md`

## Global Constraints

- Application, migration, tests and acceptance use MySQL only.
- Every mutation rechecks the actual caller's Team permission; public read never grants write.
- Migrations are idempotent and preserve historical task/project/automation references.
- Existing workspace edits are user work; never reset, clean, stage or commit unrelated files.
- No fuzzy name/leader/slug matching may authorize or resolve runtime operations.

## Review Focus

- Duplicate Team names or leaders must remain separate and map deterministically.
- A partially migrated database must resume without duplicate teams, memberships or runs.
- Public/private changes and archived/disabled leaders must affect old API and queued work consistently.
- Legacy task/project/automation references must retain their original history while resolving the current Team.
- Owner transfer and deleted/disabled members must not leave an alternate legacy authorization path.

---

### Task 1: Persist the stable legacy identity and backfill it safely

**Files:**
- Modify: `backend/models/teams.py`
- Modify: `backend/migrations.py`
- Test: `backend/tests/test_team_squad_unification.py`
- Modify: `backend/tests/test_migrations.py`

- [ ] Write MySQL tests for unambiguous legacy mapping, duplicate name/leader non-merging, unmappable records, and rerunning an interrupted migration.
- [ ] Run these tests and verify the mapping/data-loss assertions fail before implementation.
- [ ] Add unique nullable `Team.legacy_squad_id`, migration/backfill using only durable evidence; record unresolved/conflicting rows explicitly.
- [ ] Rerun tests on an isolated MySQL schema and verify no duplicate mapping or lost roster/owner data.

### Task 2: Route legacy squad reads and writes through Team authorization

**Files:**
- Modify: `backend/services/team_service.py`
- Modify: `backend/routes/teams_api.py`
- Modify: `backend/routes/projects_api.py`
- Modify: `backend/routes/agents_api.py`
- Test: `backend/tests/test_team_squad_unification.py`

- [ ] Add HTTP tests proving old squad list/detail/member/archive/assign routes resolve the same Team and enforce Team visibility/member roles.
- [ ] Verify the tests fail where an unmapped or foreign squad currently relies on heuristic matching or stale `SquadMember`.
- [ ] Change legacy API endpoints to adapt payloads at the boundary and perform all writes through canonical Team services and membership tables.
- [ ] Verify old squad deep links and project/Agent references resolve through the stable ID without name or leader guessing.

### Task 3: Unify task, project, automation and executor references

**Files:**
- Modify: `backend/models/collab.py`, `backend/models/scheduler_queue.py`, `backend/models/automation.py`
- Modify: `backend/services/collab_service.py`, `backend/services/automation_service.py`, `backend/services/automation_executor.py`
- Test: `backend/tests/test_team_squad_unification.py`

- [ ] Add MySQL tests for an existing squad-assigned task, project lead, automation owner, and queued run surviving rename, archive, and process restart.
- [ ] Verify a missing/deleted/archived Team or disabled leader fails closed and does not execute under another owner.
- [ ] Convert live resolution to canonical Team identity while preserving historical reference values and event attribution.
- [ ] Run linked project/task/automation/executor MySQL modules together to check transaction and dispatch interactions.

### Task 4: Unify Team UI and compatibility behavior

**Files:**
- Modify: `frontend/src/pages/Teams.tsx`
- Modify: `frontend/src/stores/teams.ts`
- Test: `frontend/src/__tests__/unified-teams.test.tsx`
- Modify: `scripts/e2e/browser_flow.cjs`

- [ ] Test that every migrated legacy squad is discoverable from the Team list, old deep links open that same Team, and edits are reflected in both routes.
- [ ] Remove stale empty/duplicate presentation paths without hiding unmapped data; surface migration conflicts as actionable records.
- [ ] Run page tests, typecheck/build, and browser flows for list/detail/owner/member/leader/archive and old deep link.

### Task 5: Full verification and retirement review

- [ ] Run full backend MySQL suite, full frontend suite, compileall, diff check, and browser acceptance against the merged implementation.
- [ ] Run DSh/Codex team task acceptance if the changed identity path reaches worker dispatch.
- [ ] Compare persisted IDs, memberships and trigger histories before/after migration; record unresolved conflicts and all acceptance counts.
- [ ] Keep compatibility table/columns until the evidence proves no current route, worker, task, project or automation depends on them.
