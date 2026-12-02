> Status update (2026-11-30): the verification results below are reused as evidence for the current queued/running user contract. The later fixed-source status-model difference was explicitly accepted as intentional in [CHAT-QUEUE-READ-01 status decision](CHAT-QUEUE-READ-01-STATUS-MODEL-DECISION-2026-11-30.md); it is not covered by the historical test counts.

# CHAT-QUEUE-READ-01 AgentFlow implementation evidence

Date: 2026-11-27

## Implemented behavior

- Owner-private session snapshot: active queue head, wait reason, message IDs and input content; subsequent queued inputs are FIFO and include their user-message IDs so the UI can avoid duplicating transcript text.
- Workspace pending-run page and `has-any`: owner/workspace/current Agent visibility ACL; summary contains run ID, conversation ID, status and timestamp only, never user message content. The list uses server-side offset/limit pagination.
- Conversation Center shows the selected session queue state and a collapsible workspace queue summary. Scope changes discard stale fetch results; queue state refreshes from chat events and every ten seconds.

## Verification

| Layer | Command / flow | Result |
|---|---|---|
| MySQL backend | `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_chat_queue tests.test_chat_archive tests.test_chat_unread -v` | **39/39 OK**, 62.761s; disposable schema created and dropped by runner. Covers private owner access, FIFO/body visibility, redacted pagination, Agent ACL/has-any, terminal exclusion, archive/stop/recovery, and unread lifecycle. |
| Frontend | `npm test -- --run src/__tests__/ChatPendingRuns.test.tsx src/__tests__/ConversationCenter.test.tsx` | **14/14 passed**. Includes the regression for a queued head waiting on a worker (not a previous run). |
| Type/lint/build | `npm run typecheck`; `npm run lint`; `npm run build` | All exit 0 on current implementation. |
| Offline browser | `QUEUE_UI_ONLY=1 AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python3 scripts/e2e/run_browser_acceptance.py` | `passed=true`, queue UI check passed, `errors=[]`; input stays queued, session shows wait-for-runtime, workspace summary lists its conversation and omits the private canary text. |
| Online browser | Same command with `BROWSER_ACCEPTANCE_MODE=online` | `passed=true`, queue UI check passed, `errors=[]`; online empty state renders correctly. |
| Static | `py_compile`, `node --check`, scoped `git diff --check` | All passed. |

## Test correction

The existing two-turn context assertion expected the prior reply as an exact string. The actual prompt correctly prefixes it with `[此前由 <Agent> 回复]`; the assertion now checks that the reply text is present. The full queue/lifecycle MySQL suite passes with that semantic assertion.

## Remaining boundary

This closes the implementation and focused verification for CHAT-QUEUE-READ-01, not the overall Mutica parity leaf or T19. The fixed-revision comparison and final merged-version/deployment gates remain open.

## Current worktree revalidation — 2026-11-28

- `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' python scripts/run_backend_mysql_tests.py -m unittest tests.test_chat_queue -q`: **31/31 OK**, 54.899s; runner used a disposable MySQL schema.
- In `frontend/`, `npm test -- --run src/__tests__/ChatPendingRuns.test.tsx src/__tests__/ConversationCenter.test.tsx`: **16/16 passed**.
- Reconciliation: an older paragraph in `TASK.md` and the candidate status row still claimed AgentFlow lacked the three read routes/UI. Those were stale source-only findings and are corrected; the leaf stays partial solely because final same-version T19 verification remains open.
