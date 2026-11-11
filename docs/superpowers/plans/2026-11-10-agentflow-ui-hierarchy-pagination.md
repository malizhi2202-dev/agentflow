# AgentFlow UI Hierarchy and Pagination Implementation Plan

> **For agentic workers:** Implement inline in this session, task by task. This plan tracks the first UI pass only.

**Goal:** Make the platform's daily workflow and resource lists easier to understand without changing API or permission semantics.

**Architecture:** Reorder the existing app navigation around daily work, build, run, observe, knowledge, platform settings, and governance. Replace the Change-only workbench with a real-data overview, and add a small reusable client-side pagination pattern to long resource lists. Keep boards and graph surfaces in their native interaction model.

**Tech Stack:** React 18, TypeScript, Vite, Zustand, existing CSS variables and lucide-react.

**Spec:** `docs/superpowers/specs/2026-11-10-agentflow-ux-design.md`

## Global Constraints

- Do not change backend APIs, data models, authorization, or execution behavior in this first pass.
- Preserve every existing navigation destination and permission gate.
- Do not turn task boards, chat history, or orchestration graphs into generic tables.
- Use local pagination only for arrays already returned in full by current endpoints.
- Do not add or run tests unless explicitly requested; use typecheck, lint, and diff checks.

## Review Focus

- Empty or single-page lists must not show confusing pagination controls.
- Changing a search/status filter must return the list to page one.
- Deleting or filtering the last row on a page must clamp to the new last page.
- Sidebar changes must preserve access to advanced configuration and permission-gated pages.
- Dashboard summaries and links must come from current stores and respect their existing API visibility.

## Files

- `frontend/src/App.tsx`: navigation grouping/order and destination mapping.
- `frontend/src/pages/Workbench.tsx`: real-data work overview and primary paths.
- `frontend/src/components/ui/Pagination.tsx`: shared accessible pagination controls.
- `frontend/src/components/ui/useClientPagination.ts`: generic client-side page slicing/reset helpers.
- `frontend/src/pages/AgentBuilder.tsx`, `ProjectManager.tsx`, `WorkflowList.tsx`, `ToolMarket.tsx`: search/filters and pagination.
- `frontend/src/pages/AuditLog.tsx`, `AlertsPage.tsx`: paginate long audit and alert feeds.
- `frontend/src/pages/Tasks.tsx`: reduce long static explanation and give each board column bounded scrolling/load-more behavior.
- `frontend/src/pages/ConversationCenter.tsx`, `frontend/src/components/ChatWindow.tsx`: make the conversation pane a bounded flex layout so message history scrolls while the composer stays at the bottom.
- `frontend/src/styles/ui.css`: shared list and text hierarchy rules only where needed.
- `frontend/src/styles/tokens.css`: readable high-contrast neutral surfaces and semantic colors.

## Tasks

### Task 1: Reorder navigation by work sequence

- Move Workbench and collaboration destinations to the first group.
- Group Agent/workflow/tool/role creation under Build.
- Keep execution controls under Run; place cross-cutting environment and model settings in Platform configuration.
- Keep monitor/replay/alerts and approvals/audit/users reachable under their own groups.
- Preserve existing route IDs and permission checks.

### Task 2: Build shared pagination and list controls

- Add `useClientPagination<T>(items, pageSize)` returning current page, page count, visible items, and `setPage`/`reset`.
- Add `Pagination` accepting `page`, `pageCount`, `total`, `pageSize`, and `onPageChange`; use accessible button labels and hide controls for zero/one page.
- Use a page size of 20 and reset page when search or active filter changes.

### Task 3: Apply pagination to core resource lists

- Add search to Agent, Project, and Workflow lists; retain Tool type filter and search.
- Render only the current page and show result count plus pagination.
- Replace oversized repeated entity cards with compact rows where the current action model permits, preserving status and primary actions.

### Task 4: Refocus Workbench on current work

- Load Projects, Agents, Workflows, and Tasks through existing stores.
- Show concise counts, a short actionable task list, recent projects, and links to the owning pages.
- Keep empty, loading, and error states distinct; do not fabricate run metrics or statuses.

### Task 5: Reduce task-board prose and bound long columns

- Remove permanent paragraph-length rules from above the board and columns.
- Keep short state labels and place lifecycle guidance in a collapsible help disclosure.
- Initially render a bounded number of tasks per column with a per-column “加载更多” action.

### Task 6: Apply the same hierarchy to operational feeds and conversation layout

- Paginate audit and alert lists while preserving existing filters and table fields.
- Clamp long alert messages so one record cannot dominate the page.
- Give the conversation center explicit flex bounds; keep only the message region scrollable and anchor the composer to the bottom row.
- Keep implementation and governance semantics out of the main conversation and task flows unless the user opens a relevant detail.

### Task 7: Verify

- Run `npm run typecheck`, `npm run lint`, and `git diff --check`.
- If an existing browser or local Playwright runtime is available, inspect desktop and narrow viewport; do not install browser dependencies.
- Do not claim screenshot validation if no browser capture is available.
