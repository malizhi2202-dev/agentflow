# Decision Model Routing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make an explicitly configured and healthy decision model choose only from the already-authorized, capability-matched, available Agents in the domain and gateway routing paths, while preserving deterministic routing whenever the model is not eligible or fails.

**Architecture:** Keep capability and capacity filtering in `k8s_routing_service`; insert an optional typed decision between filtering and least-loaded selection. Decision models remain owner-scoped and may optionally be scoped to one domain; `domain_id=null` is the owner's cross-domain model. Store endpoint credentials encrypted, probe the endpoint before allowing a binding, validate a complete normalized probability distribution, and append privacy-minimized audit events to a dedicated hidden `.specs` `runtime.jsonl` path.

**Tech Stack:** FastAPI, SQLAlchemy, SQLite/MySQL migrations, httpx, existing AES-GCM encryption service, React/TypeScript.

**Spec:** `.specs/small-model-decisions/REQUIREMENT.md`; `docs/resource-relationships.md` §5; `docs/multica-functional-alignment.md` routing requirements.

## Global Constraints

- Unregistered or unbound decision models must not be called.
- Registration does not imply health or activation; route binding requires a successful probe.
- Candidate authorization, capability matching, availability, task policy, and execution permission remain deterministic and are completed before model inference.
- The model may select only an ID present in the candidate set; it cannot create or add candidates.
- Invalid output, timeout, or endpoint failure falls back to the existing least-loaded route and records the reason. Confidence below threshold escalates from a local model to an explicitly bound cloud route model when one is healthy; otherwise it deterministically falls back.
- If the primary is a local model and confidence is below threshold, an explicitly enabled, healthy cloud route model in the same domain (or the owner's global scope) is attempted first; this is the configured large-model escalation. No cloud model means deterministic fallback and must not increment the escalation count.
- Endpoint secrets are encrypted at rest and never returned, logged, or included in runtime events.
- Route inference timeout is at most 300 ms. It does not block the legacy deterministic route beyond this bound.
- Tests use isolated databases and injected HTTP transports; production services and data are not touched.

## Review Focus

- A malicious or malformed model response names an Agent outside the candidate set: reject it and deterministically route within the original set.
- A user tries to use another user's model or private Agent: scope models by owner and filter candidates by current caller/domain access.
- An unprobed, disabled, unbound, or unhealthy model exists: make zero inference requests and preserve legacy route behavior.
- The endpoint times out or returns an incomplete, non-finite, negative, or unnormalized distribution: record fallback and preserve legacy routing.
- The chosen candidate is full or disabled between filtering and routing: never return it as a successful route; use a still-valid deterministic candidate or queue.

---

### Task 1: Secure endpoint configuration and domain-scoped binding

**Files:**
- Modify: `backend/models/decision.py`
- Modify: `backend/migrations.py`
- Modify: `backend/services/decision_models.py`
- Modify: `backend/routes/decision_api.py`
- Modify: `frontend/src/pages/DecisionModels.tsx`
- Test: `backend/tests/test_decision_api.py`
- Test: `backend/tests/test_migrations.py`
- Test: `frontend/src/__tests__/ui-parity-pages.test.tsx`

**Interfaces:**
- `DecisionModel.domain_id: int | None`; `None` means owner-wide model.
- `DecisionModel.api_key_encrypted: str`; API response exposes only `api_key_configured: bool`.
- Registration accepts `domain_id`, `api_key`; the secret is encrypted immediately and omitted from every response.
- A route binding is rejected unless the model has a base URL and current health is `healthy`.

- [x] Add migration 064 and tests proving old rows remain unbound/unprobed and rerunning migration is safe.
- [x] Add tests for encrypted secret persistence, response redaction, owner visibility, domain ownership, and binding gate.
- [x] Run the new tests and verify they fail for the missing fields/behavior.
- [x] Implement model, service, route, and registration UI changes with `domain_id` selection and secret entry.
- [x] Run decision API (24), migration, and frontend decision-model (12) tests; frontend typecheck passes.

### Task 2: Real endpoint probe and typed routing decision

**Files:**
- Create: `backend/services/decision_inference.py`
- Modify: `backend/services/decision_models.py`
- Modify: `backend/routes/decision_api.py`
- Test: `backend/tests/test_decision_inference.py`
- Test: `backend/tests/test_decision_api.py`

**Interfaces:**
- `probe_model(db, row) -> dict` sends a bounded authenticated, read-only request to the configured OpenAI-compatible model endpoint and records health/latency.
- `choose_candidate(db, *, owner_id, domain_id, question, candidates) -> DecisionResult | None` performs no request when no eligible bound model exists; on primary low confidence it attempts a healthy explicitly bound cloud route model. If escalation fails, it returns `None` with a persisted fallback event.
- Candidate inputs are bounded to 26 options and contain only ID, name, role/description summary, and load ratio.
- Decision response contract contains a probability for every candidate ID; scores must be finite, nonnegative, and sum to 1 within tolerance. Top-1 confidence is compared to the model's threshold.

- [x] Add tests for no-call when unbound, healthy-model selection, complete distribution validation, out-of-set IDs, low-confidence cloud escalation/success/failure, timeout, endpoint errors, and no secret leakage.
- [x] Run the new service tests and verify expected failures (initial RED: inference module absent).
- [x] Implement bounded HTTP inference and real probe, with injectable transport only at the HTTP boundary.
- [x] Append redacted `decision_route` events to `.specs/.decision-models/runtime.jsonl`, covering model/version, candidate IDs, probabilities, selected ID, latency, and fallback/escalation reason without task body or credentials.
- [x] Run the new service/API tests (decision, migration, inference and escalation tests pass).

### Task 3: Integrate domain and gateway routing

**Files:**
- Modify: `backend/services/k8s_routing_service.py`
- Modify: `backend/routes/domain_api.py`
- Modify: `backend/routes/gateway_api.py`
- Test: `backend/tests/test_domain_route_permissions.py`
- Test: `backend/tests/test_gateway_candidate_permissions.py`

**Interfaces:**
- Extend `route_to_agent(agents, capability, *, db=None, owner_id=None, domain_id=None)`; callers without decision-model context preserve current behavior.
- Filter to caller-invokable Agents before inference using existing `can_invoke` policy (owner or public, and not archived/disabled); capability match and available capacity are mandatory. Admin visibility does not bypass private-Agent invocation ACLs.
- Domain routing prefers the caller's model scoped to that domain, then the caller's owner-wide model; gateway routing uses the caller's owner-wide model across only that user's callable candidates.
- If decision selection fails, or low confidence has no healthy bound cloud escalation model, retain the current least-loaded route. If no candidate is available, preserve existing durable queue behavior.

- [x] Add a service test proving model choice is applied only to available, capability-matched candidates.
- [x] Add domain/gateway permission tests: private cross-owner Agents are excluded, callable public Agents remain available, archived public Agents are excluded, and admin visibility does not bypass private-Agent invocation ACLs.
- [x] Verify the new permission tests against real SQLite-backed endpoint/service helpers (12 decision/router/domain/gateway permission tests passed).
- [x] Wire the optional decision service into the common route selector and scope both route callers; gateway candidates use `can_invoke`, and domain candidates match domain owner plus caller invocation permission.
- [x] Add dedicated HTTP tests for gateway owner isolation and model-choice/fallback behavior (real authenticated API, SQLite and loopback OpenAI-compatible endpoint).

### Task 4: Acceptance and gap record

**Files:**
- Modify: `docs/resource-relationships.md`
- Modify: `docs/superpowers/plans/2026-11-14-multica-functional-alignment.md`
- Test: backend full suite; frontend decision-model suite; browser/API route acceptance.

- [x] Run backend decision/API/migration regressions (32), related route/API integration regressions (81), frontend decision-model page tests (12), TypeScript typecheck, compileall, and `git diff --check`.
- [x] Run the full backend suite after chat triage, online-run and execution-gate ordering changes: 967 tests, 0 failures / 0 errors (`python -W error::DeprecationWarning -m unittest discover -s backend/tests`).
- [x] Run the full frontend suite: 38 files, 325 tests passed; TypeScript typecheck passed.
- [x] Run isolated HTTP acceptance with real login, real SQLite, a loopback OpenAI-compatible HTTP endpoint, and real model registration → probe → binding → domain route calls; prove non-least-loaded model choice, low-confidence cloud escalation, malformed-ID fallback, owner isolation, response metadata, counter updates, and audit redaction.
- [x] Update docs with route and chat-triage behaviors directly proven by tests; retain remaining model-use cases (simple_task, training, and evaluation) as incomplete.

### Cross-cutting chat-triage integration (2026-11-15)

- [x] Call optional `chat_triage` only after the offline-queue return and after execution-contract authorization; rejected executions do not send user text to the classifier endpoint.
- [x] Persist typed intent/probabilities/model metadata on the Agent reply; resumed queued runs reuse the persisted decision.
- [x] Direct-answer intent suppresses workspace tools; workspace actions retain caller-derived authorization; scene intent points to visible scene lookup/invocation.
- [x] Verify triage service, ChatService boundary, API and migration regressions (33 tests), frontend message display (12 tests), full backend (967), full frontend (325), and TypeScript typecheck.
- [ ] Evaluate intent accuracy, false positives, and latency against real user-message samples before recommending activation.

### Explicit `simple_task` use (2026-11-16)

- Added a server-side fixed-prefix whitelist for one-sentence polish, rewrite, and Chinese/English translation. Multi-sentence, multiline, empty, or >500-character input does not enter the small-model path.
- `simple_task` calls only an explicitly bound, enabled, healthy, owner/domain-scoped endpoint. The response must be exactly `{ "text": <non-empty single-line string> }`; timeout or schema failure records a redacted audit fallback and continues with the Agent's configured runtime. For DSh/Codex Agents that means their local CLI runtime; simple-task fallback never receives workspace tools.
- The chat reply exposes whether the small model completed the operation or the Agent runtime handled a fallback. Ollama remains optional; the decision endpoint is any configured OpenAI-compatible service.
- Targeted backend coverage: `backend.tests.test_simple_task_decisions`, `backend.tests.test_simple_task_chat`, and `backend.tests.test_chat_triage_runtime`. File creation, training, evaluation, gateway HTTP acceptance, and real sample-based triage accuracy/latency remain incomplete.
- Verification on this implementation: backend full suite **994 passed** with deprecations treated as errors; frontend full suite **41 files / 334 tests passed**; TypeScript, production build, Python compile, and diff checks passed. The final second server-side sentence guard is covered in the 994-test run.
