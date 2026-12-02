# SCX-LIFECYCLE-01 bounded acceptance plan

Date: 2026-11-29
Timebox: 19:05–20:05 Asia/Shanghai (60 minutes)
Reference Mutica commit: `757732a205239357e8893ffbf20b8cb465bc1a83`

## Acceptance slice

Add only the missing MySQL lifecycle tuples identified in the frozen SCX-01 evidence:

1. A project member can download a comment attachment while currently authorized; after project membership is revoked, a new download request is denied and does not delete the stored object.
2. Race deletion of a task against deletion of its unbound comment attachment using independent authenticated requests. Task deletion must succeed; attachment deletion may return 204 or 404 depending on lock order; no request may return 5xx; after durable cleanup processing there must be no task/attachment metadata or uploaded object left.

## Reused evidence

- Reuse `ISS-07-ATTACHMENTS-2026-11-29.md` for ordinary upload/download/delete, visibility denial, task deletion cleanup, and workspace-member read/delete rules.
- Reuse `SCX-01-COMMENT-ATTACHMENTS-2026-11-29.md` for comment upload/binding, source snapshot and child-owned clone, source deletion, durable cleanup worker, and offline/online browser behavior.
- Do not rerun either existing suite wholesale. Run only the new test methods; if a production change is required, run the directly affected regressions once.

## Commands / evidence boundary

- Add named focused tests in the existing MySQL test modules.
- Run the two new tests against the disposable MySQL test database through `scripts/run_backend_mysql_tests.py`.
- Run Python compile and scoped diff check for changed files.
- Record exact command output, outcome, and residuals in `SCX-LIFECYCLE-01-2026-11-29.md` and `DELIVERY-STATUS.md`.

## Explicit limits

This tests authorization revoked before a new download request, not revocation after an HTTP file stream has already been authorized/opened. It does not establish Mutica daemon-queue equivalence, snapshot retention signoff, or same-delivery-version acceptance. SCX-01 remains partial unless those separate gaps are ruled or accepted.

## Stop condition

At the end of the 60-minute timebox, stop this batch, record what passed or the blocking condition, and select the next bounded item. Do not expand into a broad attachment rewrite.
