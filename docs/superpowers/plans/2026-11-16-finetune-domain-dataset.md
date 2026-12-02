# Domain Fine-tune Dataset Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Generate immutable, redacted training snapshots from only the requesting domain owner's eligible conversations and memories, with an auditable source manifest.

**Architecture:** Add a pure redaction/sample-building service and persist the resulting JSONL snapshot plus source manifest on `FinetuneBatch`. Add Owner-only create/read dataset endpoints; keep ordinary batch responses free of snapshot contents and source identifiers. A migration adds nullable JSON/text storage without rewriting existing batches.

**Tech Stack:** Python 3.10, FastAPI, SQLAlchemy, existing `Conversation`/`Message`/`AgentMemory` models, MySQL migrations, unittest.

**Spec:** `docs/superpowers/specs/2026-11-16-finetune-domain-dataset-design.md`

## Global Constraints

- AC-B2 in `.specs/small-model-decisions/REQUIREMENT.md`: domain-only data, PII redaction, dataset fingerprint, source scope in ledger.
- MySQL is the only supported database; tests use disposable MySQL databases and never the live application database.
- Domain fine-tuning is opt-in; only the domain Owner can generate or read its dataset.
- Never export unredacted source content or place it in logs.
- Ordinary batch DTOs must not include training data or source IDs.

## Review Focus

- A conversation belonging to another user but using a public/shared Agent must never enter the dataset; test cross-owner exclusion.
- Scene/automation/internal channel messages must never enter the dataset; test channel exclusion.
- A deleted/expired memory or memory attached to another domain must never enter the sample context; test domain and expiry filters.
- PII matching may over-redact short text; test common labels and stable placeholders while ensuring non-PII Chinese text survives.
- Repeated or concurrent dataset generation must not silently replace a reviewed snapshot; test immutability/idempotent conflict behavior.

---

### Task 1: Build a deterministic private dataset snapshot

**Files:**
- Modify: `backend/models/decision.py`
- Modify: `backend/migrations.py`
- Create: `backend/services/finetune_dataset.py`
- Test: `backend/tests/test_finetune_dataset.py`
- Test: `backend/tests/test_migrations.py`

**Interfaces:**
- Produces `build_dataset_snapshot(db, domain_id, owner_id) -> dict` with `jsonl`, `manifest`, `data_sessions`, `data_memories`, and `fingerprint`.
- `FinetuneBatch` stores snapshot content and source manifest privately; `to_dict()` remains unchanged.

- [ ] **Step 1: Write failing tests** for deterministic PII redaction, eligible user/agent pairs, memory context, source manifest, cross-owner/internal-channel exclusion, and same-content fingerprint.
- [ ] **Step 2: Run the focused tests** and confirm failures describe missing snapshot generation/storage.
- [ ] **Step 3: Add migration and model fields** for private snapshot JSONL and source manifest, preserving existing batch rows.
- [ ] **Step 4: Implement deterministic redaction and snapshot building** using domain-owner scoping, Agent domain membership, completed ordinary conversations, and non-expired same-domain memories.
- [ ] **Step 5: Run the focused tests** and migration tests; confirm snapshot counts, IDs, and fingerprint match selected rows.

### Task 2: Add Owner-only dataset generation and review APIs

**Files:**
- Modify: `backend/services/finetune.py`
- Modify: `backend/routes/decision_api.py`
- Test: `backend/tests/test_decision_api.py`

**Interfaces:**
- Produces `create_dataset(db, owner_id, batch_id) -> FinetuneBatch`; only registered, owner-owned batch and enabled owner-owned domain are eligible.
- Adds `POST /api/decision-models/finetune/batches/{batch_id}/dataset` to create once and `GET .../{batch_id}/dataset` to read redacted JSONL + source session IDs.

- [ ] **Step 1: Write failing API tests** for valid Owner creation/read, disabled domain, another Owner, admin-as-non-owner, existing snapshot immutability, and no data in list responses.
- [ ] **Step 2: Run focused tests** and confirm the routes are absent or incorrectly authorize.
- [ ] **Step 3: Implement service-level revalidation and immutable snapshot persistence**; map authorization failures to non-enumerating 404 and domain opt-out to 403.
- [ ] **Step 4: Implement Owner-only create/read routes** and audit generation without logging data or source identifiers.
- [ ] **Step 5: Run decision API and dataset suites** and confirm response schemas expose only redacted data to the owning user.

### Task 3: Verify full backend and document boundary

**Files:**
- Modify: `docs/multica-functional-alignment.md`

- [ ] **Step 1: Run full backend unit suite** with DeprecationWarning as error and ResourceWarning visible.
- [ ] **Step 2: Run `compileall` and `git diff --check`.**
- [ ] **Step 3: Record exactly what AC-B2 evidence passed and keep B3/B4/C unimplemented status explicit.**
