# Project local-directory daemon/executor identity adjudication

Date: 2026-11-30 Asia/Shanghai  
Batch: `PROJ-CLI-RESOURCE-EXECUTOR-ID-DIFF-01`  
Mutica source: `/home/malizhi/ai/multica`, fixed SHA `757732a205239357e8893ffbf20b8cb465bc1a83`

## Findings

- Mutica's `localDirectoryRef` stores `local_path` plus `daemon_id`; the fixed-source comment says the daemon ID scopes the path to one daemon registration. The worktree gate looks up that daemon's runtime in the selected workspace. The project-resource add/update handler publishes resource data using that same workspace-scoped identity.
- AgentFlow's `RuntimeExecutor.id` is also a per-installation identity, used for authenticated daemon reports and task leases. The CLI's `--daemon-id` and typed `daemon_id` are input aliases for the exact AgentFlow `executor_id`; they do not translate or discover identifiers from a separate Mutica/AgentFlow deployment. The CLI help already calls this an AgentFlow executor ID.
- AgentFlow adds an owner-bound authorization check: the executor must be active, capable, and owned by the Project owner. Frozen evidence verifies the CLI alias and typed ref mapping, owner/capability validation and foreign-owner denial, and PRO-02 transfer behavior blocks handoff when a local directory remains bound. These existing tests were reused; none were rerun for this source/documentation batch.

## Adjudication

The identity concepts align at the per-installation level; the CLI alias is a naming compatibility layer, not a cross-installation ID translator. Do not add a mapping table for IDs from a different server/database: the fixed scope contains no cross-deployment import contract.

The narrower executor ACL is an intentional AgentFlow security difference under the already verified PRO-02 owner/member model. A Project's machine-local path stays with its owner, and owner transfer is blocked while that private execution link exists. This preserves local-directory capability while preventing an unrelated project writer from binding an arbitrary workspace machine and preventing a handoff from implicitly transferring machine-path authority.

## Acceptance boundaries

Existing evidence reused: [typed-ref/daemon alias](PROJ-CLI-RESOURCE-ADD-REF-COMPAT-2026-11-30.md), [resource mutation RBAC](PROJ-CLI-RESOURCE-MUTATION-RBAC-2026-11-30.md), and [PRO-02 owner handoff](PRO-02-OWNER-HANDOFF-2026-11-30.md). This resolves only the identifier/ownership interpretation. It does not sign off the complete `project resource add/update` CLI actions or promote a T09 leaf; project CLI formal action signoff remains **0/10**.
