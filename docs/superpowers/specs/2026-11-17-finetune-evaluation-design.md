# Decision Model Fine-tune Evaluation Design

## Intent

Close the missing AC-C1 evaluation path. A domain owner needs a reproducible report for a trained candidate, using real model responses, with accuracy, expected calibration error (ECE), agreement against the previous baseline, and per-case evidence.

## Goals

- Run evaluation only for a trained batch owned by the caller and whose domain still has fine-tuning enabled.
- Resolve candidate and baseline directly from the batch's recorded base model and exact LoRA artifact.
- Ask both local model processes for a complete probability distribution over fixed evaluation choices; reject missing, malformed, non-finite, or incomplete distributions.
- Compute and persist metrics server-side, with an immutable summary and input hashes; never accept client-submitted scores.
- Keep the production gate blocked until a real report exists and meets existing server thresholds.

## Non-goals

- Version registration, promotion, production binding changes, and rollback were outside this evaluation slice and have since been implemented under AC-B5 in `docs/superpowers/plans/2026-11-17-finetune-model-versions.md`.
- It does not claim local model training has run on this host. Evaluation requires the LLaMA-Factory CLI, model files, and a compatible local compute environment.
- The 12 hand-authored cases remain a smoke set. A pinned, balanced 64-case subset of BoolQ's labeled validation split is bundled with CC BY-SA 3.0 attribution. User-owned frozen supplementary sets support both manual entry and selection from the current owner's completed Web triage runs; retrieved inputs are PII-redacted and require a human gold label before freezing.
- The current model contract asks the model to generate its option distribution. ECE therefore measures model-reported confidence and is not token-logprob calibration; this limitation is explicit in reports/UI and requires stronger probability evidence before treating the score as a scientific calibration result.

## Approach

The evaluator starts two local LLaMA-Factory API processes on loopback: one loads the batch's exact base model plus its stored LoRA adapter; the other loads the same base without an adapter. The fixed evaluation set combines a deterministic 12-case internal smoke set and 64 balanced BoolQ validation examples from a pinned revision. Owner-scoped, opted-in domains can append frozen `decision_eval` GoldenSets. A domain owner can enter private cases manually or select completed Web triage runs; selected inputs are redacted, the model's previous decision is only a hint, and a human must choose the gold label. Evaluation snapshots selected set IDs when queued. The backend computes overall and public-subset accuracy, 10-bin ECE, and candidate/base agreement. The report records the pinned dataset and combined fingerprints and aggregate counts, not raw prompts, paths, or credentials. Real local model execution and token-logprob calibration remain unverified on hosts without the required runtime environment.

## Interfaces

- `POST /api/decision-models/finetune/batches/{batch_id}/evaluate` accepts only `{evaluation_set_ids: number[]}`; candidate and baseline are derived from the batch artifact and base model.
- `GET/POST /api/decision-models/finetune/evaluation-sets` lists/creates private user-authored supplementary sets, which are validated and frozen on creation.
- Success returns and persists `{accuracy, ece, baseline_agreement, sample_count, dataset_fingerprint, bins}` plus metric verdict; persisted `FinetuneBatch` fields remain owner-only.
- The batch and selected replay sets must be owner-owned; the batch must be trained, have a local artifact inside the configured finetune root, and belong to a domain whose opt-in is still enabled. Admin status does not bypass ownership.

## Constraints

- No model call occurs before ownership, domain opt-in, status, artifact, and CLI checks pass.
- Processes bind only to 127.0.0.1, use a random per-run API token, bounded startup/request timeouts, and sanitized child environments. No prompts are written to audit/runtime logs, and model failures leave the batch blocked.
- Evaluation repeats are deterministic for the same pinned smoke/public sets and artifact; report timestamps and batch lineage are persisted.
- Accuracy gate remains ≥80%; ECE remains ≤0.05; baseline agreement is reported but does not replace either gate.
