# CHAT-SUGGEST-01 Persistence Acceptance (2026-11-30)

## Change

- Migration `194_chat_message_quick_actions` adds nullable MySQL JSON `messages.quick_actions_json`; legacy rows serialize as `quick_actions: []`.
- Suggestion refresh persists/replaces the array on the target latest assistant message only after fresh owner/workspace membership, Agent invoke permission, active-run and latest-turn revalidation. Workspace and conversation locks follow the existing admission lock order to prevent a new turn from being admitted between revalidation and write.
- Existing history endpoints return the message-bound array. ChatWindow renders it after history load/reload; transient component state only covers the immediate response. Selecting a pill still sends through the existing user chat path and same conversation.
- Refresh creates no extra user message or `ChatRun`. Provider, stale-turn, active-run, revoked-Agent and other-owner paths cannot overwrite or expose persisted suggestions.

## TDD and focused verification

- RED: before implementation, the MySQL API test failed with missing `quick_actions` in history (2 persistence assertions failed). Before the UI fix, ChatWindow's persisted-history test failed because the suggestion button was absent (1 failed / 24 passed).
- MySQL API: `AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' PYTHONPATH=backend python3 scripts/run_backend_mysql_tests.py -m unittest tests.test_chat_suggestions -v` — **8/8 OK**. Covers history readback, same-message replacement, no extra Message/ChatRun, stale/active-run rejection, previous-value preservation on provider failure/revocation, and foreign-owner 404 for refresh/history.
- Migration discipline: same runner with `-m unittest tests.test_migrations_discipline -v` — **16/16 OK**; migration 194 was also applied by the isolated browser backend.
- Frontend: `cd frontend && npm test -- --run src/__tests__/ChatWindow.test.tsx` — **25/25 passed**; `npm run typecheck` and `npm run build` — passed.
- Browser plugin was not available; used the repository Playwright runner. `CHAT_SUGGESTION_UI_ONLY=1` exercised the local deterministic DSh fixture in both offline and online modes. Both returned `passed=true`, `errors=[]`, and checked refresh persistence, assistant-message history readback after page reload, rendered pills, and send into the same conversation ID. Screenshots: `/tmp/agentflow-chat-suggestions-persisted-offline.png` and `/tmp/agentflow-chat-suggestions-persisted-online.png`.
- `python3 -m py_compile` for changed Python files, `node --check scripts/e2e/browser_flow.cjs`, and scoped `git diff --check` passed.

## Acceptance

`CHAT-SUGGEST-01` is **verified aligned** for the frozen refresh/persistence contract. Real production-model execution is not a leaf requirement. The assembled-delivery backend/frontend/browser/deployment gates remain separate at T19.
