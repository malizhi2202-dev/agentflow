# CHAT-03 same-conversation Agent ownership — browser signoff (2026-11-30)

## Scope

Verify one durable Web conversation with existing history can change its saved default Agent, send the next turn to that Agent under the same conversation ID, and retain the choice after a page reload. This signs off the frozen CHAT-03 Web-session Agent ownership contract. The optional cross-Agent handoff UI is exercised as an additional AgentFlow behavior; it is not treated as a Mutica parity requirement.

## Command and environment

```bash
BROWSER_ACCEPTANCE_MODE=offline CHAT_AGENT_HANDOFF_UI_ONLY=1 \
AGENTFLOW_TEST_DATABASE_URL='mysql+pymysql://root@127.0.0.1:3307/mysql' \
PYTHONPATH=backend:scripts/e2e python3 -u scripts/e2e/run_browser_acceptance.py
```

The runner created and dropped a disposable MySQL schema, started isolated Uvicorn/Vite and headless Chromium, and used the seeded Alice workspace plus two fixture Agents. No production model or persistent development database was used. Final targeted run exited successfully with `passed: true`, `errors: []`.

## Assertions passed

- The existing conversation opened with its persisted Agent and its two earlier messages remained visible.
- Saving a different default Agent returned HTTP 200 and the conversation list API read the new `agent_id` back.
- The next message POST used the selected Agent URL and retained the existing `conversation_id`; the offline API result was durably queued with the selected Agent ID.
- Message-history API readback contained the new user message and pending Agent message attributed to the selected Agent.
- After a full page reload, the conversation reopened with the selected default Agent and the new message still visible.

Browser assertion IDs: `existing-chat-history-visible`, `default-agent-change-persisted`, `next-message-uses-selected-agent-and-same-conversation`, `server-history-and-agent-attribution-persist`, `default-agent-survives-reload`.

Screenshot: `/tmp/agentflow-chat-agent-handoff-offline.png`.

## Reused evidence and limits

- Reused [CORE-PRIMARY-01](CORE-PRIMARY-01-2026-11-29.md) for MySQL/API persistence of the selected Agent on the queued `ChatRun`, and its `ConversationCenter.test.tsx` coverage of the picker.
- Reused [A1 browser evidence](../../conversation-agent-collaboration/evidence/A1-CHAT-2026-11-27.md) for Agent grouping/collapse and [A1 isolation evidence](../../conversation-agent-collaboration/evidence/A1-CHAT-ISOLATION-2026-11-30.md) for archived history and workspace privacy.
- Offline mode intentionally left the selected Agent run queued; this does not claim a real model response or cross-Agent fact recall. The failed real recall remains frozen in [A3 evidence](../../conversation-agent-collaboration/evidence/A3-LOCAL-CODEX-AGENT-HANDOFF-01-2026-11-30.md), and its prompt-boundary evidence remains separate.
- Final assembled-version checks remain at T19.

The acceptance runner now supports `CHAT_AGENT_HANDOFF_UI_ONLY=1` as a single offline slice and seeds the required workspace membership. An initial fixture lacked Alice's default-workspace membership, and the next attempt exposed the runner's automatic online rerun; both harness issues were corrected. The final targeted run above passed without starting the full online suite.
