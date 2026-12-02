# Fine-tune Evaluation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Evaluate trained decision-model batches against their real base and LoRA artifacts and persist server-calculated accuracy, ECE, and baseline agreement.

**Architecture:** Store evaluation report metadata on `FinetuneBatch`. A worker starts isolated loopback LLaMA-Factory inference processes from the batch base and exact LoRA artifact, evaluates a deterministic benchmark, then computes metrics locally. An owner-scoped API and the fine-tuning page expose the workflow; submitted metrics are never trusted.

**Tech Stack:** FastAPI, SQLAlchemy, MySQL, httpx, React, Vitest, unittest.

**Spec:** `docs/superpowers/specs/2026-11-17-finetune-evaluation-design.md`

## Global Constraints

- Only MySQL is supported; schema changes use an additive numbered migration and the disposable MySQL test schema.
- Evaluation is domain-owner scoped, requires opt-in and a valid local artifact/CLI, and cannot accept client scores.
- Accuracy must be ≥80% and ECE ≤0.05 for gate eligibility; baseline agreement is reported independently.
- Never log model prompts, credentials, or raw evaluation content.

## Review Focus

- Client forges metrics or report fields: API rejects unknown fields; service computes from endpoint outputs.
- Cross-owner, cross-domain, disabled-domain, or unprobed models: reject before HTTP calls.
- Malformed or incomplete distributions: fail evaluation without changing gate to eligible.
- Endpoint timeout or error: persist no partial metrics and keep the batch blocked.
- Small or empty evaluation input: refuse to calculate misleading aggregate scores.

---

### Task 1: Metric calculation and deterministic benchmark

**Files:** Create `backend/services/finetune_evaluation.py`; modify `backend/tests/test_finetune_evaluation.py`.

- [x] Add tests for accuracy, ten-bin ECE, baseline agreement, invalid distributions, and empty input.
- [x] Add a versioned deterministic 12-case smoke set with stable choice IDs and expected answers. This is not the public benchmark subset required by AC-C1.
- [x] Implement pure validation and metric functions; run focused tests.

### Task 2: Persist reports and evaluate the batch artifact

**Files:** Modify `backend/models/decision.py`, `backend/migrations.py`; create `backend/tests/test_finetune_evaluation_api.py`.

- [x] Add MySQL tests for batch owner/domain/training artifact requirements and durable reports.
- [x] Add migration `090_finetune_evaluation` for report JSON, evaluation status/error, and timestamp.
- [x] Add migration `091_finetune_evaluation_sets` for replay-set IDs persisted with the queued job.
- [x] Implement owner/domain/status checks, safe loopback server lifecycle for base and adapter, bounded inference calls, and report persistence.
- [x] Verify model errors preserve blocked verdict and do not persist partial scores.

### Task 3: Expose owner-scoped API and UI

**Files:** Modify `backend/routes/decision_api.py`, `frontend/src/pages/Finetune.tsx`; modify `frontend/src/__tests__/ui-parity-pages.test.tsx`.

- [x] Add an API test proving client metrics are rejected and valid calls use server-generated results.
- [x] Add an evaluate action and report display. Candidate/base are derived server-side from the batch and adapter artifact; no client selectors are accepted.
- [x] Add private user-owned supplementary-set creation, automatic freeze, owner-scoped listing, and selection on evaluation.
- [x] Bind user replay sets to one opted-in domain; reject same-owner cross-domain evaluation.
- [x] Add owner/domain-scoped, PII-redacted historical Web triage candidates and require a human gold label before freezing them.
- [x] Preserve old unbound replay sets by backfilling only when the owner has exactly one domain; leave ambiguous sets unbound for explicit owner assignment.
- [x] Run focused backend/frontend tests, typecheck, and production build.

### Task 4: Verify and record

- [x] Run MySQL evaluation/API/migration suites and the complete backend suite.
- [x] Run full frontend tests, typecheck, build, `compileall`, and `git diff --check`.
- [ ] Run a real model evaluation when local LLaMA-Factory and compatible compute are available. This host currently has no NVIDIA utility detected; do not report a real model result without execution.
- [x] Add a pinned, attributed 64-case public BoolQ validation subset and report public-subset metrics separately from the smoke cases.
- [x] Add historical-run replay selection. User-authored cases can be manually entered or selected from completed triage runs and labeled by the domain owner.
- [x] Add AC-B5 version registration/promote/rollback lifecycle.
- [x] Update `docs/multica-functional-alignment.md` with implemented scope and remaining AC-C1/AC-B5 gaps.

Fine-tune evaluation verification before the subsequent automation concurrency fix (2026-11-17): backend MySQL regression **1251 tests passed** in 1723.172 seconds with `DeprecationWarning` treated as errors and `ResourceWarning` enabled. Frontend full suite **41 files / 371 tests**, typecheck, and production build passed; `compileall` and `git diff --check` passed. Isolated MySQL + FastAPI + Vite + Chromium browser acceptance passed **14 flows**, including `/help`, redacted history sampling, domain-bound human labels, and mobile scene layout; no console/HTTP errors. Backend service was restarted and applied migration `093_domain_scoped_decision_eval_sets`; `/api/health` is `consistent=true, issues=[]`, frontend returns HTTP 200, and no disposable `af_test_*` schemas remained. Latest cross-project backend regression after the automation concurrency change is recorded in `docs/multica-functional-alignment.md`. Real LLaMA-Factory training/logprob calibration remains unverified because the host lacks the required CLI/compute.
