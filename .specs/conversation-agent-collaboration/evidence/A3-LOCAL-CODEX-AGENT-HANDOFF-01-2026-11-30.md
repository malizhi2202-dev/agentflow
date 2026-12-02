# A3 local Codex Agent handoff — result (2026-11-30)

## Scope

One authenticated private Web conversation, two distinct Agents using the local Codex CLI, and two durable queued turns on a disposable MySQL database. This was a bounded Codex→Codex handoff sample, not full A3 acceptance.

## Environment and safety boundary

- Codex CLI: `0.171.0-alpha.13.2`; login status reported `Logged in using ChatGPT`.
- The acceptance ran through `scripts/run_backend_mysql_tests.py`; the randomly named MySQL test database was dropped when the harness exited.
- Only statuses and marker-presence assertions were emitted. Raw model replies and credentials were not retained.
- No retry or fallback provider call was made after the handoff assertion failed.

## Result

- Agent 1's request was accepted and consumed by the real queue worker. Its persisted run and message reached `done`; the unique handoff marker was present in its persisted reply. Its selected Agent and requested/actual Codex runtime assertions passed.
- Agent 2's request in the same conversation was accepted and consumed by the real queue worker. Its persisted run and message reached `done`, but its reply did **not** contain Agent 1's marker. The acceptance stopped at that assertion. The later history API attribution and final no-WorkItem assertions were therefore not reached.
- **Outcome: failed for real cross-Agent fact recall. A3 remains partial.**

## Read-only source trace

The current resume path queries up to 40 earlier `done` messages in the conversation, in reverse chronological order, then appends them to the model message list in chronological order. Prior Agent replies are prefixed with the speaker name. `CliProvider.chat` serializes the supplied role/content list into the Codex prompt. The existing deterministic test `backend/tests/test_chat_queue.py::ChatQueueTests.test_handoff_context_includes_prior_agent_speaker_and_reply` checks that the previous Agent's reply reaches `_generate`.

The failed live sample did not instrument the exact prompt boundary with a marker-presence boolean, and its disposable database was dropped. The cause is therefore **not proven**: the source path includes completed prior messages, but this run cannot distinguish model non-adherence from a context-boundary issue. No product fix is claimed from this evidence.

## Limits and next action

Do not rerun this same live acceptance or expose the raw reply. Keep A3 partial. A later bounded A3 batch must first add safe boundary evidence for whether the previous marker is present in the actual Codex prompt, then decide whether a product change is warranted. Other A–D work may continue independently; this result does not reopen frozen suites or the T09 arithmetic snapshot.
