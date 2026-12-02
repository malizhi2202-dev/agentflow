# CORE-TASK-TEAM-ASSIGN-UI-01 bounded plan

Date: 2026-11-29
Timebox: 19:58–20:38 Asia/Shanghai (maximum 40 minutes)

## Scope

Close the Task Detail assignee-editor gap for Team assignment. The task API already accepts an authorized active Team and the task board has Team assignment; Task Detail currently lists only humans and Agents.

1. Load the current user's Teams from the existing `/api/teams` directory.
2. Offer only active Teams with a visible runnable leader (the API omits leader identity for public Teams the caller cannot use).
3. Render the selected Team name and submit `{assignee_kind: "team", assignee_id}` through the existing revision-aware action.
4. Add a focused React regression proving the Team is selectable and assignment is persisted through `/api/tasks/:id/assign`.

## Reuse and limits

- Reuse existing task detail assignment action, Team API authorization, and board Team-assignment evidence.
- Do not rerun the previously accepted CORE-ASSIGN-BROWSER-01 offline/online paths.
- Do not change dispatch policy, team membership authorization, or task semantics.
- If current assignment API behavior reveals a product-side failure, stop and record that boundary instead of broadening this batch.

## Stop condition

Run only the new focused test, TaskDetail test file if directly needed, targeted typecheck/lint, and whitespace checks. Record exact output and residuals by 20:38.
