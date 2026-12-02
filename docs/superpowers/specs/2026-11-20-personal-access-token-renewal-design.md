# Personal Access Token Renewal Design

## Intent

Close the Mutica PAT renewal lifecycle gap so a long-running AgentFlow daemon can keep an optional user PAT alive without an interactive login, while retaining its separate machine credential for executor operations.

## Goals

- Add `POST /api/auth/tokens/current/renew` for the currently authenticated PAT only.
- Renew in place when the PAT has at most seven days remaining, setting expiry to 90 days from renewal time.
- Return the authoritative expiry and whether this call changed it; a call outside the window is a successful no-op.
- Preserve current PAT scopes, hash-only storage, owner isolation, and revocation behavior.
- Reject cookie sessions, debug-header identities, missing/invalid credentials, expired tokens, and revoked tokens.
- Let an installed runtime daemon opt in to renewal with `AF_PAT_TOKEN`; call once on startup and every three days while running.
- Keep the PAT strictly separate from executor authentication and never pass it to a probed CLI or task runtime child process.
- Treat renewal as best effort: transient failure does not stop the executor daemon; a 401 produces a clear reconfiguration warning.

## Non-goals

- Do not rotate the PAT or return its secret again.
- Do not extend arbitrary PATs by ID; renewal must be authorized by possession of the same live PAT.
- Do not renew browser sessions, task tokens, channel credentials, or other token types.
- Do not add a PAT management UI as part of this CLI renewal endpoint.
- Do not replace `AF_EXECUTOR_ID` / `AF_EXECUTOR_TOKEN` with PAT auth or include PAT credentials in runtime discovery/report payloads.

## Constraints

- Mutica's router exposes a current-token renewal endpoint; the daemon calls it with the PAT it already holds.
- AgentFlow PATs use `af_pat_`, store only a SHA-256 hash, and can be created with a caller-selected lifetime from 1 to 3650 days.
- AgentFlow authentication resolves cookie session before Bearer PAT and records the selected source on `request.state.auth_source`; renewal must therefore require that the selected source is `pat`.
- Renewal must not shorten a token: an eligible token has at most seven days left, and the 90-day extension is later than its current expiry.
- The AgentFlow runtime daemon uses executor credentials for runtime report/claim/complete APIs. Its optional PAT is used only for the current-token renewal endpoint.

## Approaches

1. **Mint a replacement PAT on each renewal.** Rejected because the raw secret is intentionally returned only once and installed daemon processes keep using the existing credential.
2. **Let the caller renew any token by ID.** Rejected because knowing another token's ID must not grant renewal authority.
3. **Renew the authenticating PAT in place.** Chosen to match Mutica and AgentFlow's existing hash-only credential model. The server identifies the row from the Bearer secret, verifies its owner against the authenticated identity, and conditionally extends only near-expiry rows.

For the renewal consumer, three options were considered:

1. **Replace executor credentials with a user PAT.** Rejected because executor identity is machine-scoped and gates task execution; a user PAT is not an executor credential and must not silently change that authorization model.
2. **Add a second standalone PAT CLI.** Rejected because it would create a renewal-only executable with no existing lifecycle or useful operation of its own.
3. **Add optional `AF_PAT_TOKEN` renewal to the existing runtime daemon.** Chosen: it supplies the real long-running renewal consumer while keeping the PAT in a separate, purpose-limited path. The daemon still uses executor credentials for registration and task operations.

## Behavior

- A missing, malformed, non-PAT, expired, or revoked credential is not renewed.
- A valid PAT outside the seven-day window returns HTTP 200 with its current `expires_at` and `renewed=false`.
- A valid PAT at or inside the seven-day window returns HTTP 200 with its new expiry and `renewed=true`.
- Concurrent renewals serialize on the PAT row; at most one call changes expiry, while subsequent calls return the current expiry as a no-op.
- The endpoint never returns a token secret and never broadens permissions.
- If `AF_PAT_TOKEN` is absent, the daemon behaves as before and makes no renewal call. `--dry-run` never sends the PAT.
- With a PAT configured, the daemon makes a best-effort renewal request before its first report and then on a three-day cadence independent of long-running task execution. No-op and success are logged without the secret; 401 tells the operator to replace the PAT; other errors are retryable and do not block executor work.
- The probe process and DSh/Codex runtime child environments explicitly exclude `AF_PAT_TOKEN`, including task custom-environment attempts to set that key.

## Acceptance

- Disposable MySQL API and service tests cover inside/outside threshold, exact boundary, owner mismatch, cookie/session auth, revoked/expired token, no secret reissue, and concurrent renewal.
- Runtime-daemon tests cover request method/path/body/header, startup ordering, three-day periodic loop, no-token/dry-run behavior, 401 and transient errors, and PAT non-inheritance by probe/runtime child processes.
- Existing PAT create/list/revoke tests remain green.
- API route, frontend/backend static checks, and full current backend suite are verified before claiming parity progress complete.
