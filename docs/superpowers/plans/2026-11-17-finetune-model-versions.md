# Fine-tuned model versioning implementation plan

Spec: `docs/superpowers/specs/2026-11-17-finetune-model-versions-design.md`  
Requirement: `.specs/small-model-decisions/REQUIREMENT.md` AC-B5 / AC-C2

## Task 1 — Durable version lineage

- [x] Add the ORM and idempotent MySQL migration for version records.
- [x] Add owner-scoped service operations for version listing, candidate registration, promotion, baseline snapshot, and rollback.
- [x] Never accept artifact path, lineage, evaluation metrics, or endpoint URL from clients.
- [x] Verify forbidden transitions and cross-owner/domain cases with MySQL tests.

## Task 2 — API and audit

- [x] Expose version listing, register, promote, and rollback routes under `/api/decision-models`.
- [x] Probe candidate served model names before recording or switching.
- [x] Audit every registration and state transition.
- [x] Verify actual `DecisionModel` fields change on promotion and return on rollback.

## Task 3 — Product UI and docs

- [x] Add controls to the fine-tune page for registering a tested served version, promotion, and rollback.
- [x] Show lineage, metrics, and production state; explain the serving prerequisite.
- [x] Update the alignment ledger with verified behavior and remaining host limitation.
- [x] Run focused MySQL and frontend tests, typecheck/build, and full suites on the final code.

## Verification and boundary

- MySQL version/migration/evaluation focused suite: 24 tests passed after the BoolQ subset-metrics correction.
- Full backend MySQL suite: 1238 tests passed in 1687.020 seconds with deprecation warnings treated as errors and resource warnings displayed.
- Frontend: 41 test files / 368 tests passed; TypeScript check and production build passed.
- Isolated MySQL + FastAPI + Playwright browser acceptance: 12 flows passed without console or HTTP errors.
- `compileall` and `git diff --check` passed.
- This host still lacks the LLaMA-Factory CLI and required local model serving environment; the release path is verified with endpoint probes/tests, not with a real trained adapter. AC-C1 historical-run sample selection and trustworthy token-logprob calibration remain open.
