# AgentFlow UI Second Pass: Dense Operations and Collaboration Pages

## Goal

Apply the first-pass hierarchy and list patterns to the next set of high-density workflows without changing APIs, permission decisions, or run behavior.

## Scope

- Automations: searchable rule list, concise operating guidance, pagination for rules and long run/delivery histories.
- Runtimes: searchable registry and session lists with local pagination.
- Teams and squads: compact search and pagination while preserving the team detail pane and squad actions.
- Approvals: status filter and pagination while keeping pending decisions easy to find.
- Knowledge: select one content area at a time, simplify project-space rows, and keep external-source controls close to the filtered list.

## UI Rules

- Keep each screen's existing information model: tabs for automation, registry/session sections for runtimes, master/detail for teams, decision cards and modal for approvals.
- Put list controls next to the list they affect; do not add another layer of navigation.
- Use existing client pagination because these endpoints already return the rows currently shown.
- Keep long history rows readable and preserve existing actions and permission gates.
- Replace implementation-heavy headings and repeated explanatory paragraphs with short product labels where the copy is redundant.

## Verification

- Run frontend typecheck, lint, and `git diff --check`.
- Do not run tests unless requested; do not claim browser visual QA without a browser capture.
