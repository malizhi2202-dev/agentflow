# Agent Memory domain override boundary

## Finding

The authenticated Agent Memory list and search routes accepted `domain_id` overrides, and the write route accepted a caller-supplied domain. A disposable MySQL RED test demonstrated that a user could read a same-owner Agent memory outside the Agent's configured domain and create another row in that domain. This violated the intended Agent-level memory-domain boundary.

## Change

All three routes now derive the effective domain from the target Agent. An explicit query/body `domain_id` is accepted only when it is an integer exactly matching the Agent's configured domain; otherwise the API returns 400. Requests without an override retain existing behavior, and matching explicit domains continue to work. Reads remain scoped by both caller owner and Agent; this change does not grant access to another user's memory.

## Verification

- New disposable MySQL RED→GREEN regression module `tests.test_agent_memory_domain_override`: **2/2 passed**, covering cross-domain list/search denial, cross-domain write denial, and matching-domain compatibility.
- Existing focused memory regressions: **6/6 passed**, covering unassigned-domain filtering, bounded expiry cleanup and owner scoping, bounded read limits, and intentional same-owner/domain capability sharing.
- Python compile and `git diff --check`: passed.

## Scope boundary

This closes the explicit `domain_id` override in Agent Memory list/search/upsert. It is not a full authorization audit of every Domain, Agent, team, or mounted-memory path; T09/T15 remain open.
