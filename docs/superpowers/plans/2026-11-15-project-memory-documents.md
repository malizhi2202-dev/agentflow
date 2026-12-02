# Project Memory Documents Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add project-owned file uploads, paginated document access, and permission-aware retrieval through Agent memory-space mounts.

**Architecture:** Store file metadata and indexed text chunks under `MemorySpace`, not `KnowledgeSource` or a specific Agent. Use shared extraction/chunking utilities, space owner/public access checks, and live permission checks during Agent context retrieval.

**Tech Stack:** FastAPI, SQLAlchemy, migration ledger, local file storage, existing PyPDF2/python-docx extractors, React/Vitest.

**Spec:** `docs/superpowers/specs/2026-11-15-project-memory-documents-design.md`

## Global Constraints

- Each project has exactly one memory space; files belong to that space.
- File types remain `.pdf`, `.docx`, `.txt`, `.md`, `.py`, `.js`, `.json`; maximum upload size is 10 MB.
- Only space owner/admin may upload or delete; owner/public/admin may read current space content.
- Agent retrieval requires explicit mount and rechecks caller's current visibility on each call.
- File paths never appear in responses or prompts; no deployment DB/server changes.
- Keep ordinary text entries and Agent-only knowledge sources working.

## Review Focus

- Public project but private memory space: do not reveal document names, content, status, or metadata; test the 404 path.
- Public memory space: allow read/preview but reject upload/delete for non-owner; test both API methods.
- Failed parse or invalid/oversized upload: remove partial files/rows/chunks; assert filesystem and DB are clean.
- File delete or visibility revocation: next Agent call excludes chunks; assert positive retrieval then negative retrieval.
- Repeated filenames and path traversal input: generate unique server-side paths and never escape the space upload root.

---

### Task 1: Shared document extraction and storage models

**Files:**
- Create: `backend/services/document_ingestion.py`
- Modify: `backend/routes/agent_knowledge_api.py`
- Modify: `backend/models/memory_space.py`
- Modify: `backend/models/__init__.py`
- Modify: `backend/migrations.py`
- Test: `backend/tests/test_project_memory_documents.py`
- Test: `backend/tests/test_migrations.py`

**Interfaces:**
- `document_ingestion.extract_text(file_path: str, ext: str) -> str`
- `document_ingestion.chunk_text(text: str, max_chars: int = 2000) -> list[str]`
- `MemorySpaceDocument` and `MemorySpaceDocumentChunk` with cascading document deletion.

- [x] **Step 1: Write tests** for shared extraction/chunking parity, migration idempotency and cascading document/chunk records.
- [x] **Step 2: Run tests and verify they fail** because the shared service/models/migration do not exist.
- [x] **Step 3: Implement shared extraction/chunking** and keep `_sanitize_filename`, `_extract_text`, `_chunk_text` import-compatible from `agent_knowledge_api`.
- [x] **Step 4: Add migration 063** for document metadata/chunk tables and indexes; add ORM models.
- [x] **Step 5: Run focused tests** for ingestion and migration idempotency.

### Task 2: Project document API and upload lifecycle

**Files:**
- Modify: `backend/routes/projects_api.py`
- Modify: `backend/tests/test_project_memory_documents.py`

**Interfaces:**
- `GET /api/projects/{project_id}/memory-space/documents?limit=&offset=` returns metadata only.
- `POST /api/projects/{project_id}/memory-space/documents/upload` accepts multipart `file` and optional `name`, `description`.
- `GET /api/projects/{project_id}/memory-space/documents/{document_id}/chunks?limit=&offset=` returns paginated extracted chunks.
- `DELETE /api/projects/{project_id}/memory-space/documents/{document_id}` deletes metadata, chunks and the confined local file.

- [ ] **Step 1: Add failing API tests** for upload/index success, page boundaries, private/public permissions, owner writes, deletion cleanup, invalid extensions, empty files, oversize files and parse failure cleanup.
- [ ] **Step 2: Run those tests and verify expected failures** before route implementation.
- [x] **Step 3: Implement space permission checks, safe unique file storage, synchronous extraction/indexing, paginated listing/preview and delete cleanup.** Parse failures must leave no record/file.
- [x] **Step 4: Run the API test module** and inspect temporary filesystem cleanup assertions.

### Task 3: Agent retrieval from mounted project files

**Files:**
- Modify: `backend/services/agent_execution_context.py`
- Modify: `backend/tests/test_agent_execution_context.py`
- Modify: `scripts/e2e/run_functional_acceptance.py`

**Interfaces:**
- Extend `_mounted_project_spaces` to include up to four relevant chunks per visible mounted space from indexed documents.
- Keep retrieval filtered by current `MemorySpace.owner_id` or `visibility == 'public'`; caller task permissions remain unchanged.

- [ ] **Step 1: Add failing context tests** for public mounted document retrieval, irrelevant chunk exclusion, unindexed documents, private space isolation and live revocation.
- [ ] **Step 2: Run focused tests and verify failure** is missing indexed document context.
- [x] **Step 3: Rank indexed chunks by the query terms** after mount/space permission filtering and bound output per chunk.
- [x] **Step 4: Extend the isolated DSH acceptance** with a file-derived canary, public access and post-revocation denial.
- [x] **Step 5: Run focused backend tests and the real DSH acceptance** with temporary DB/service only.

### Task 4: Project memory-space file UI

**Files:**
- Modify: `frontend/src/components/project/ProjectMemorySpace.tsx`
- Modify: `frontend/src/__tests__/project-memory-space.test.tsx`

**Interfaces:**
- Add a distinct “上传文件” view with upload progress/error, indexed/failed state, paginated file cards, paginated text preview and owner-only delete/upload controls.
- Public readers retain read-only file listing and preview.

- [ ] **Step 1: Add failing UI tests** for upload, pagination, preview, delete, read-only public access and server error rendering.
- [ ] **Step 2: Run the component tests and confirm expected failures.**
- [x] **Step 3: Implement the file view** using the project document API, keeping text-entry management as its own view.
- [x] **Step 4: Run component tests, TypeScript, frontend full suite and desktop/mobile browser smoke.**

### Task 5: Documentation and review

**Files:**
- Modify: `docs/resource-relationships.md`
- Modify: `docs/superpowers/plans/2026-11-14-multica-functional-alignment.md`

- [x] **Step 1: Record verified capability and exact remaining limits** (OCR, external sources, in-flight revocation) after all tests finish.
- [x] **Step 2: Run `git diff --check`; inspect migration/model/API/permission diffs and temporary process cleanup.
- [x] **Step 3: Run all backend and frontend suites.**


## Execution record — 2026-11-15

- Migration/model/ingestion utility and backwards-compatible Agent knowledge helpers implemented; migration idempotency and FK cascade verified.
- Project file API and UI implemented. API tests cover private/public access, public read-only behavior, upload/list/pagination/preview/delete, unsupported/empty/oversized files, index failure cleanup, and no file-path leakage.
- Agent retrieval ranks indexed chunks from explicitly mounted currently visible spaces. DSH acceptance with isolated SQLite and service passed all 11 checks, including reading a public file canary and denial after visibility revocation.
- Backend suite: 933 passed. Frontend full suite: 322 passed. Project memory component has 6 passing tests; TypeScript and production build pass. Browser acceptance passed login/team/project-task/scene-canvas flows and 390px mobile overflow check. Route pages and the scene canvas/YAML editor are lazy-loaded; initial JS is about 204 KB and production build has no bundle warning.
- Ollama is no longer the acceptance default: DSH is default, Codex/Ollama remain explicit options. The DSH acceptance exposed and fixed an overly strict calculation-result assertion that rejected correct answers with extra context. The E2E browser harness now imports Vite and its React plugin through their ESM entry points, removing the Vite CJS deprecation warning.
