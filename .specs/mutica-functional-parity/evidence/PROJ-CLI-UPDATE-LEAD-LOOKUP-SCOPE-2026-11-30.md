# Project lead lookup privacy and visibility scope (2026-11-30)

## Scope

Adjudicate the two known `project create/update --lead` directory differences: member email aliases and the workspace scope of Agent lookup. Reuse the frozen resolver tests; no resolver or API data shape changed.

## Fixed-source comparison

- Baseline Mutica source: `757732a205239357e8893ffbf20b8cb465bc1a83`.
- Mutica `cmd_issue.go::resolveAssignee` calls `/api/workspaces/{id}/members`, whose response contains a member email alias, and `/api/agents?workspace_id={id}`. `ListAgents` first requires current workspace membership and queries agents in that workspace.
- AgentFlow `list_workspace_members` returns only workspace-member ID, display name and role. It does not expose email. Its existing `/api/agents` directory returns only Agents visible to the caller: owned/private Agents and public Agents; the lead write endpoint revalidates that the selected Agent is owned by the caller or currently public.

## Disposition

- **Member email alias is an intentional privacy difference.** AgentFlow does not add account email to a workspace directory that otherwise omits it. CLI resolution remains available by typed member ID or display name. Adding email lookup would require an explicit product decision and a separate authorized PII surface; this parity task will not broaden the workspace response.
- **Visible public Agent lookup is an intentional sharing-model difference.** Mutica confines the candidate list to one workspace. AgentFlow supports public Agents as cross-workspace resources, consistent with the accepted public-resource model; the update API rechecks the owner/public predicate and runtime execution rechecks current visibility. The CLI cannot resolve another user's private Agent.
- The resolver's exact-name/partial-name precedence, ambiguity failure, directory failure behavior and live persistence are covered by the frozen [lead-name evidence](PROJ-CLI-LEAD-NAME-2026-11-30.md). Reuse those results; no tests were rerun.
- `--clear-lead` remains a separate AgentFlow extension. These lookup decisions do not promote a T09 leaf by themselves.
