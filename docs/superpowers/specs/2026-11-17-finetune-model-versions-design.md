# Fine-tuned decision model versions

## Intent

Complete AC-B5 by retaining every evaluated fine-tune as an owner- and domain-scoped model version, keeping base model / recipe / dataset fingerprint / evaluation lineage, and changing the actual decision-model endpoint only through a server-side evaluation gate. Operators must be able to restore an earlier registered version.

## Current constraint

Training writes a LoRA artifact to a private local directory, while decision inference calls an OpenAI-compatible endpoint. This host has no LLaMA-Factory CLI or inference engine, so AgentFlow cannot honestly claim it has loaded or served a LoRA artifact. Registration therefore binds a successfully probed served model name to an existing decision-model endpoint; the UI must say the artifact must already be served by that endpoint. The switch itself changes the `DecisionModel` used by the existing router.

## Design

- Add a MySQL `decision_model_versions` table with `decision_model_id`, `domain_id`, owner, source batch (nullable for the baseline snapshot), served model name, base URL snapshot, base model, recipe snapshot, dataset fingerprint, metrics snapshot, state, and timestamps.
- First promotion snapshots the current endpoint as a baseline version. Fine-tuned versions are created only from an owner-owned batch with a private artifact, a completed fresh evaluation, and a passing server-calculated gate.
- The candidate uses the selected decision model's existing endpoint; the service probes the candidate model name before registration. Promotion rechecks ownership, domain, evaluation state, and gate inside a transaction, then updates the existing decision model row so current route bindings use the new served model.
- Rollback selects any previously registered version of the same decision model, probes its served name, then atomically restores its endpoint/model name and updates version states. No client may submit metrics, fingerprints, artifact paths, or arbitrary endpoint URLs.
- APIs list versions for visible decision models and register/promote/rollback using the current user's permissions. Every state change is audited. The fine-tune page exposes these actions and clearly distinguishes a passing evaluation from an active production version.

## Alternatives considered

1. Store only a `production_batch_id` on the domain: rejected because it cannot restore endpoint configuration or retain multiple model versions.
2. Point production directly at a local adapter directory: rejected because the current inference router accepts HTTP endpoints, not adapters, and no supported serving engine is installed on the host.
3. Version the served OpenAI-compatible model behind the existing decision-model endpoint (chosen): it makes the switch real for the existing router, preserves endpoint compatibility, and fails closed if the candidate cannot be probed. It requires the operator to serve the trained adapter under the chosen model name first.

## Acceptance

- A candidate cannot register or promote without an artifact, completed evaluation, and passing server-side accuracy/ECE gate.
- A non-owner, cross-domain model, unserved candidate name, stale evaluation, or client-forged metrics is rejected.
- Promotion updates the model selected by real route inference; rollback restores the prior model name and endpoint from the version record.
- MySQL migration is idempotent and preserves existing decision-model rows; tests use disposable MySQL schemas.
- API, audit, and UI show version lineage, active state, and the external serving prerequisite without claiming AgentFlow starts an unavailable engine.
