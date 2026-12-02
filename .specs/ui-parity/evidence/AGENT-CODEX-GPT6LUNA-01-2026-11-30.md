# Agent Codex and GPT-6 Luna configuration

Date: 2026-11-30 Asia/Shanghai

Scope: current admin-visible Agent records and the new Agent creation default.

## Change

- The current admin-visible list contained 40 ordinary Agent rows (`system_key IS NULL`): Hermes 36, custom 1, Codex 3.
- All 40 rows now use `runtime=codex`, `model_provider=cli`, and `model_name=gpt-6-luna`.
- Workspace association, owner, access permissions, prompts, MCP/memory configuration, executor/profile bindings, and other fields were preserved. No Agent run was started. One audit event records the bulk change.
- New Agent creation prefers an online Codex runtime and defaults its model to `gpt-6-luna`; if Codex is unavailable, it retains the local-CLI fallback behavior.
- The requested model ID is present in the official [OpenAI model catalog](https://developers.openai.com/api/docs/models).

## Verification

- Precondition query confirmed 40 admin-visible ordinary Agent rows and no incompatible runtime/executor bindings or configured thinking/service tiers.
- Post-update database readback: 40 rows, 0 runtime/model/provider mismatches; at least one audit record for `agent.bulk_runtime_model_update`.
- `cd frontend && npm test -- --run src/__tests__/agent-model-from-runtime.test.tsx` — **13/13 passed**.
- `cd frontend && npm run build` — TypeScript and Vite passed; 2907 modules transformed.

## Limit

No real Codex Agent call was made. This confirms the saved settings and UI default, not an end-to-end model invocation or model-quality result.
