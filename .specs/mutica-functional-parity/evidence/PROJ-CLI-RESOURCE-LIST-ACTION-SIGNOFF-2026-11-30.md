# `project resource list` CLI action sign-off — 2026-11-30

## Decision

`project resource list` is signed off as **2 of 10** AgentFlow project CLI actions. This action sign-off does not promote a T09 leaf or seal T09.

## Fixed-source contract

At Mutica SHA `757732a205239357e8893ffbf20b8cb465bc1a83`, the CLI resolves a project, calls its workspace-scoped resource-list endpoint, and renders:

- JSON as the `resources` array, dropping the API envelope's `total`.
- Table columns `ID / TYPE / REF / LABEL`; Git refs summarize URL and optional branch, local-directory refs summarize the path.
- Typed reference fields `resource_type` and `resource_ref`.

## AgentFlow acceptance evidence

- [Resource list shape evidence](PROJ-CLI-RESOURCE-LIST-SHAPE-2026-11-30.md): CLI JSON array, typed aliases with Mutica-compatible omission of empty/default optional ref fields, retained native fields, exact table summaries, empty array/header, visible/hidden local paths, and public redaction. CLI fake-server suite **29/29** plus the four focused list cases in the post-mapper **8/8** add/list run and disposable-MySQL API ACL matrix **1/1** are credited.
- The live CLI case is `ProjectResourceApiTests.test_project_cli_all_ten_actions_round_trip_through_live_api_and_mysql` (1/1 in the project action review's “live CLI round trip” section); it invokes `project resource list` as a real PAT-backed subprocess. The resource-list-specific shape and role tests above provide the remaining contracts without rerunning the broader round trip.
- The MySQL ACL matrix covers owner, ProjectMember, public reader, admin, empty list, ordering, totals, local-path/URL/identifier redaction, and missing/cross-workspace project 404s.

## Intentional differences

- AgentFlow preserves integer resource/project IDs and additive native JSON fields instead of converting to Mutica UUIDs or dropping AgentFlow metadata. The project resolver's positive-integer/exact-name model is separately documented; this is an architecture difference.
- AgentFlow applies the accepted owner/member/public project ACL. A ProjectMember may read resources but cannot see the owner's machine-local path. A public reader may see safe resource labels and type/configured state, but not resource IDs, executor/creator IDs, repository URLs, or local paths. This is narrower than Mutica's workspace-member resource visibility and follows the accepted PRO-02 security model.
- AgentFlow retains execution-mode metadata for local directories as a native extension.

These differences are explicitly documented and the list action's output, empty state, ordering, error boundary, and reader/redaction conditions have evidence. Resource add/update/remove authorization and lifecycle side effects remain separate action gates.

No tests were rerun in this sign-off slice. No T09 leaf state/count changed.
