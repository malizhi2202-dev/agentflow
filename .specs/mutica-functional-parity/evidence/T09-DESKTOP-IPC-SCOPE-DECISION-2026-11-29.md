# T09 Desktop IPC scope decision

Date: 2026-11-29
Reference: Mutica `757732a205239357e8893ffbf20b8cb465bc1a83`
Related audits: [Desktop IPC static index](../DESKTOP-IPC.md), [high-risk behavior audit](T09-DESKTOP-IPC-SIGNOFF-2026-11-29.md), [entrypoint crosswalk](T09-ENTRYPOINT-SOURCE-CROSSWALK-2026-11-29.md).

## Decision

AgentFlow's frozen delivery profile is the existing self-hosted Web application backed by MySQL, HTTP API, workers, and local/remote executors. It has no Electron desktop application. Do not add an Electron shell or duplicate its host IPC solely to match Mutica's renderer/main-process channel topology.

The 39 Main registrations, 53 preload calls, and 14 Main-to-Renderer events are an entrypoint inventory, not 106 separate product requirements. Per the frozen mapping rule in `ENTRYPOINTS.md`, any IPC that performs a user capability maps to its shared product leaf; pure OS/window shell behavior has no separate parity ID. The four audited high-risk families are ruled as intentional platform differences at the IPC layer:

| Mutica IPC family | AgentFlow contract | Shared product acceptance still required |
|---|---|---|
| `auth:token`, auth session/account switch | No deep-link token handoff to a renderer. Web identity uses server-issued HttpOnly cookies, explicit logout/revocation, and opaque cross-tab change signals. | `AUTH-LOGIN-01`, `AUTH-SESSION-01` |
| `daemon:*` host process, token and target URL control | No renderer-managed local daemon credential or arbitrary target API URL. Runtime execution uses owner/workspace-bound executor identity, claim leases, run token and fencing. | `AG-02`, `DMN-01`–`DMN-05`, `RTP-01` as applicable |
| `local-directory:pick` / `validate` | No arbitrary local filesystem probe or desktop directory picker IPC. Project paths are attached to a selected owner-authorized executor and checked on that executor host. | `PRO-03` |
| `notification:show` / `inbox:open` native OS notification | No native notification banner/click bridge. Notifications remain inside the authenticated Web inbox and are read under current workspace/user authorization. | `INB-01` |

Window management, native update UI, shell navigation, and other OS-only presentation are also platform-shell differences. Client telemetry and analytics are not excluded by this decision: their Web behavior remains in `TELEMETRY-01` and `ANALYTICS-01` because the frozen scope explicitly includes those shared behaviors.

## Required guardrails

- This decision closes only the question of whether AgentFlow must implement Mutica's Electron IPC surface. It does not mark any shared leaf above aligned or accepted.
- Continue to enforce the shared leaf's user/workspace ACL, owner-bound executor identity, current run fencing, URL validation at actual supported boundaries, and revocation behavior. Never accept a Mutica IPC's weaker sender/token checks as a reason to weaken AgentFlow.
- Reopen this ruling only if an Electron desktop client is added to the product scope or a concrete requirement cannot be met through the Web/executor product paths.

## Evidence and result

- The frozen 80-leaf ledger contains no standalone Desktop IPC leaf. Desktop page routes map to shared feature leaves; `ENTRYPOINTS.md` explicitly says OS/window/notification shell does not add parity IDs.
- The IPC audit found no AgentFlow Main/preload/Renderer counterpart and documented the existing Web-cookie, executor, project-resource, and inbox contracts.
- Scope result: **intentional platform difference accepted for the IPC layer; shared leaf behavior remains independently partial until its own evidence and T19.** This is not a T09 closure or an overall completion percentage.
