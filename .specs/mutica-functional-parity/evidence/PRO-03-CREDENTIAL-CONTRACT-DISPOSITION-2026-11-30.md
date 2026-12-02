# PRO-03 credential contract disposition — 2026-11-30

## Decision

`PRO-03` is **verified intentional difference** for the frozen Project-resource credential contract. AgentFlow does not accept or persist Git passwords embedded in Project resource URLs. It relies on the project owner's bound executor and that machine's Git credential configuration for private repository access. This keeps secrets out of project metadata, task claim payloads, and ordinary resource read APIs. No repository credential vault, shareable secret entity, or Git-password rotation API is required by the fixed Mutica contract, which has no such entity/API either.

The separate AgentFlow **executor installation token** has a create/rotate/revoke lifecycle. It authenticates one machine to AgentFlow; it is not a repository credential. Rotation invalidates the prior token, returns a new one-time token, and the Runtimes page shows the corresponding new daemon command. The operator must update/restart that machine's daemon using the new command. This distinction is explicit; executor-token rotation is not represented as Git credential rotation.

This status accepts the security boundary as an intentional difference, not as evidence that AgentFlow manages repository secrets. T19 same-version delivery gates remain open independently.

## Source and behavior evidence

- Fixed Mutica target SHA: `757732a205239357e8893ffbf20b8cb465bc1a83`. Its project resource handler stores resource URL/ref metadata; URL validation accepts user-info, and resource update can change the URL. No separate repository credential model or credential-rotation endpoint exists.
- AgentFlow's Git URL validator rejects password-bearing URLs. The behavior and rejection responses are covered by the project resource add/update validation signoffs and their source-linked fixed-target comparison. Resource reads redact local paths and do not expose executor token material.
- AgentFlow's per-installation credential is a separate `RuntimeExecutor.token_digest`. The disposable-MySQL identity regression verifies create returns the token once/no-store, storage contains only a digest, rotate returns a distinct token, the old token returns 401, the new token succeeds, and revoke returns 401. This focused case passed in the [executor revocation batch](PRO-03-RESOURCE-EXECUTOR-REVOCATION-2026-11-30.md).
- `frontend/src/pages/Runtimes.tsx` displays the generated daemon command only for the immediate create/rotate response; the executor list never returns the token. `scripts/runtime-daemon.py` reads `AF_EXECUTOR_ID`/`AF_EXECUTOR_TOKEN` at process startup. Rotation therefore requires restarting the local daemon with the new one-time command; there is no silent hot credential replacement.
- Real DSh browser evidence proves Git repository and executor-bound local-directory attachment each lead to a returned project-task patch. Real DSh revocation evidence proves the local-directory-bound task stops on executor revocation, queued work is cancelled, previously returned execution events remain, and the revoked credential cannot claim new work.

## Acceptance disposition

- Git/local resource association and execution: accepted with linked browser and runtime evidence.
- Resource update/removal, permissions, redaction, queue effects, in-flight behavior, and transaction failure: accepted with linked action-level MySQL and executor evidence.
- Embedded repository passwords: intentionally unsupported and rejected; no secret is persisted or returned.
- Executor token create/rotate/revoke: separate supported lifecycle with owner scope, one-time display, old-token invalidation, new-token acceptance, and real-DSh revoke stop/deny evidence.
- No unsatisfied `PRO-03` leaf behavior remains after this explicit security-difference disposition. The fixed Mutica behavior, AgentFlow behavior, and trade-off are recorded above and in [the leaf reconciliation](PRO-03-RESOURCE-LEAF-RECONCILIATION-2026-11-30.md).

## Limits

No private Git remote authenticated through an executor's host credential helper was added to this bounded acceptance, because the application does not own or transmit those secrets. No credential vault was implemented. No broad suite, new browser session, deployment check, or T19 gate ran.
