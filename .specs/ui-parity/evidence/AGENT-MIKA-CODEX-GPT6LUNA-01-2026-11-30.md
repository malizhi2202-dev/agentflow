# AGENT-MIKA-CODEX-GPT6LUNA-01 — Workspace built-in Agent runtime

Date: 2026-11-30 (Asia/Shanghai)

## Scope and result

- Ordinary Agent creation already defaults to online Codex plus `gpt-6-luna`; the earlier `AGENT-CODEX-GPT6LUNA-01` batch updated 40 then-current admin-visible, non-system Agent rows. This batch closes the remaining workspace-built-in Mika path.
- Mika onboarding now offers only the current user's executable Codex runtime. Creation and legacy reconfiguration persist `runtime=codex`, `model_provider=cli`, and `model_name=gpt-6-luna`; the previous behavior accepted DSh and chose the first advertised model.
- A legacy Mika using another runtime/model is reported as needing configuration. Only its owner or an administrator can rebind it, and the selected Codex runtime must belong to the caller and pass the existing execution-readiness check. Other workspace members cannot replace its execution identity.
- Existing ordinary Agent runtime preferences are not rewritten by this batch.

## Evidence

- RED: before implementation, onboarding accepted DSh and persisted the advertised first model (`gpt-5`) instead of `gpt-6-luna`; the UI regression observed DSh selected ahead of Codex.
- MySQL-backed `tests.test_onboarding_api`: **8/8 passed** (64.868 s), covering private/idempotent Mika conversations, Codex/GPT-6 Luna persistence, rejection of non-Codex and wrong-machine executors, legacy owner rebind, parallel first-open, and conversation execution behavior. One initial full-suite attempt exposed the test fixture reading ORM IDs from a shared session inside worker threads; the fixture now snapshots IDs before starting threads, and the final full module passed.
- After strengthening the legacy rebind case to prove that a non-owner workspace member cannot replace Mika's runtime, that case passed again **1/1**.
- `frontend/src/__tests__/Onboarding.test.tsx`: **3/3 passed**; `frontend/src/__tests__/agent-model-from-runtime.test.tsx`: **13/13 passed**; `npm run typecheck`: passed.
- `python -m py_compile` and scoped `git diff --check`: passed.

## Limits

- No live Codex process/provider response, browser session, deployment health check, or T19 final gate was exercised here.
- No T09 leaf was promoted; its 80-leaf state remains 67 partial, 6 unassessed, 5 aligned, and 2 intentional differences.
