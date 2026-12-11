# REQUIREMENTS.md

## Goal
Deliver a minimal web app that sends a question to two independent role analyses, then requests a separate synthesis from the real platform inference endpoint. Show progress, failures, the analyses, final answer, and a local history of completed/failed question attempts.

## Acceptance criteria
1. A user can enter a non-empty question and submit it; the UI visibly reports processing and prevents duplicate submission.
2. `POST /api/ask` invokes exactly two distinct role prompts and then a third, separate synthesis prompt through the injected platform inference endpoint; no mock, canned answer, or local credentials.
3. Success response contains non-empty answer and at least two `agents` entries, each with role and non-empty analysis.
4. UI renders both role analyses and the synthesis answer; question attempts are recorded in browser local storage and can be revisited after reload.
5. Invalid input returns 422; upstream timeout, non-2xx, malformed JSON, or empty answer returns a clear non-2xx error without fabricating results. UI shows an actionable failure and preserves history.
6. Frontend build, backend health check, persistent hosting probe, real `/api/ask` request, and browser end-to-end verification pass.

## Out of scope
Authentication, shared/server-side history, streaming, configurable roles, and 4A project creation.
