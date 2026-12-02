# A1 archived-Agent history and workspace isolation — 2026-11-30

## Scope

Close two A1 browser gaps with the current application: the owner can still read a private Web conversation after its Agent is archived but cannot send new input; and switching that same account to another workspace hides the old conversation and denies direct history reads. The check uses an isolated disposable MySQL schema, FastAPI, Vite, and Chromium. It does not call a runtime.

Previously accepted evidence is reused for the other A1 axes: [A1 grouping/fold browser check](A1-CHAT-2026-11-27.md) covers Agent grouping and fold persistence; [D swarm browser isolation](D-SWARM-PERSISTENCE-2026-11-28.md) covers Alice/Bob in a shared workspace, including a separate Bob browser context that cannot list or read Alice's conversation. Existing MySQL owner-ACL tests are unchanged and were not rerun.

## Command and result

```bash
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
  BROWSER_ACCEPTANCE_MODE=offline A1_CHAT_ISOLATION_UI_ONLY=1 \
  python3 -u scripts/e2e/run_browser_acceptance.py
```

Result: exit 0; `{"passed":true,"mode":"offline","errors":[],"conversationId":1,"agentId":1,"checks":["archived-agent-history-readable-and-send-blocked","same-account-cross-workspace-chat-isolation"]}`. The runner applied the disposable database migrations and removed the temporary database/process on exit.

## Verified behavior

- Alice's archived-Agent conversation remains in the conversation list. The browser opens it and renders the prior user and Agent messages.
- The message editor is disabled and explains that the Agent cannot run. An authenticated API attempt to send returns HTTP 409 with the archived/unavailable Agent response; a subsequent history read has the same two message IDs and contents.
- Alice creates and switches to a second workspace. The old conversation disappears from the conversation-list UI. Under the second workspace header, the conversation list returns 200 without the old ID and direct `GET /api/chat/{conversation_id}/messages` returns 404.
- Screenshot: `/tmp/agentflow-a1-chat-isolation-offline.png`.

## Boundary

This closes the archived-Agent history and same-account cross-workspace browser assertions for A1. It does not exercise actual online runtime execution; the distinct same-workspace Alice/Bob browser case is reused from the frozen D evidence above. No production code changed in this batch; only the isolated acceptance fixture/flow was extended.
