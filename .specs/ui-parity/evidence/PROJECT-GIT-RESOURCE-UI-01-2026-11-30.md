# Project Git resource layout acceptance

Date: 2026-11-30 Asia/Shanghai

Scope: Project detail → Code Resources rendering only.

## Contract and root cause

After a Git repository is associated, the full repository URL must remain legible at desktop and narrow viewport sizes. Resource actions must not reduce the URL to one character per line.

The old resources panel capped itself at 840px, used auto-fill multi-column cards and placed the URL-bearing content beside three action buttons in the same flex row. The action controls squeezed the link to a tiny width.

## Change

- Resource rows now use the available content width and a single-column list.
- Resource actions sit in a separate header row; the Git URL and repository metadata use the full row below it.
- Long URLs wrap only as needed and keep a monospace, padded link surface.

Files: `frontend/src/pages/ProjectDetail.tsx`, `frontend/src/styles/project-resources.css`, `frontend/src/__tests__/project-detail-tabs.test.tsx`.

## Verification

- TDD RED: the new focused test failed against the previous panel because it had `maxWidth: 840px` rather than a full-width layout.
- GREEN: `cd frontend && npm test -- --run src/__tests__/project-detail-tabs.test.tsx` — **11/11 passed**.
- Rendered flow: open Project list → open `Git 资源展示验收` → open Code Resources. Browser plugin was not available; Playwright 1.65.1 used the already-installed Chromium 1254 against `http://192.168.36.129:5173/`, with isolated API fixture responses.
- Desktop 1440×960: resource card 1192px, URL 1158px, URL rendered as 1 line.
- Narrow 640×900: resource card 538px, URL 512px, URL rendered as 2 lines.
- Interaction opened the Project, switched to Code Resources, and confirmed the Git link and controls rendered in separate regions. Console/page errors: 0.
- Screenshots: `/tmp/agentflow-git-resource-after-desktop.png` and `/tmp/agentflow-git-resource-after-narrow.png`.
- The later production build, after the Agent default change too, passed TypeScript and Vite (2907 modules). Scoped `git diff --check` exited 0 before final documentation replacement.

## Limits

The browser used fixture API data; this batch verified layout and navigation, not Git remote reachability. Existing resource CRUD behavior was not changed.
