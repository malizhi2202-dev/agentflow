# WSP-02 Workspace Share Links

## Intent

Let workspace owners and admins invite people with a revocable URL when the recipient's account is not yet known. This closes the WSP-02 gap recorded in `.specs/mutica-functional-parity/DEV.md` and follows the fixed Mutica revision `757732a20`.

## Goals

- Create, list, rotate, and revoke a workspace share link. Creating a new link atomically deactivates the previous active link.
- Allow role `member` or `admin`, optional expiry in hours, and optional positive max-use count.
- Provide an anonymous preview containing only workspace name, workspace slug, inviter display name, and granted role.
- Require an authenticated account to join. Reject expired, revoked, exhausted, malformed, and duplicate membership attempts.
- Claim the final use and add membership atomically so concurrent joins cannot exceed `max_uses`.
- Settle a matching pending email invitation in the same join transaction; the share link's selected role is authoritative.
- Add management UI and a public `/join?code=...` flow that returns the signed-in user to the join page after login.

## Non-goals

- Sending invitation emails; the recipient receives the share URL out of band.
- SaaS seat purchase/capacity accounting, which has no AgentFlow workspace billing contract yet and is audited separately under BILL-01.
- Granting workspace access to anonymous visitors or exposing workspace/user IDs or email addresses in the public preview.

## Approaches

- Persisted MySQL record with atomic use count and revocation: chosen. It supports bounded uses and revocation and matches Mutica's single-active-link lifecycle.
- Stateless signed URL: rejected because revocation and max-use enforcement would still require a server-side record.
- Multiple active links: rejected because it diverges from Mutica's rotation behavior and makes access policy harder to inspect.

## Design

- Add `workspace_share_links` with an opaque random code, workspace, creator, role, optional expiry/use limit, usage count, active flag, and creation time. Use a reversible MySQL migration.
- Serialize create/rotate and join operations on the workspace row, then lock the link row. Join additionally locks a matching pending invitation before inserting `WorkspaceMember`, keeping its lock order consistent with invitation settlement.
- Keep preview anonymous only after the deployment source gate; all other share-link actions use the existing session authentication. The join route never trusts a workspace ID from the request body.
- The UI manages links in the existing workspace member dialog, copies an origin-relative `/join?code=...` URL, and renders a small join page before workspace selection. Login already reloads the same URL, preserving the code.

## Verification

- Disposable MySQL API tests cover roles, expiry, limit validation, rotation/revocation, preview disclosure, authenticated join, duplicate join, pending-invitation settlement, and concurrent last-use claims.
- Frontend tests cover manager controls, copy/revoke, anonymous preview, login continuation, and join success/error states.
- Run migration rollback/idempotence, scoped backend and frontend tests, typecheck/build, and static checks. Do not apply migration to the business database in this change.
