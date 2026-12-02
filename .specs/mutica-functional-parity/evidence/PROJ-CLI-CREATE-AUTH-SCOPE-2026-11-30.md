# Project CLI create workspace authorization — 2026-11-30

## Fixed-source contract

At the pinned Mutica source, `/api/projects` is inside the `RequireWorkspaceMember` router group, not a `RequireWorkspaceRole` group. `CreateProject` requires an authenticated user, records that user as project owner, and does not impose an additional project-specific write permission.

AgentFlow's project router has a shared workspace-context dependency. It requires membership in the selected workspace before dispatching `api_create_project`; the route does not add a `project:write` check and assigns the creator as `Project.owner_id`. The separate project ACL governs access after creation.

## Evidence reused

- The real ten-action CLI→PAT→Uvicorn/FastAPI→MySQL round trip uses Alice's identity-only PAT (`scopes: []`) as a default-workspace member. `project create` succeeds and persists Alice as the owner. This is the member-create tuple.
- [Non-member workspace denial](PROJ-CLI-CREATE-WORKSPACE-PAT-2026-11-30.md) uses the same identity-only PAT against a workspace where Bob is the only member. The real CLI receives HTTP 404 and no Project, MemorySpace, or ProjectResource row is created. This is the non-member tuple.
- No test was rerun. The records above establish the selected-workspace membership boundary and match Mutica's workspace-member route contract.

## Disposition

There is no create-specific privilege mismatch to change: workspace membership is the create gate in both systems; a member may create a project and becomes its owner, while a non-member cannot create in another workspace. `project:create` is not a separate scope in either fixed Mutica's route contract or AgentFlow's permission catalog. No production code changed.

This closes only the project-create authority tuple. The project create action remains open for remaining bundle/database failure behavior; no T09 leaf is promoted.
