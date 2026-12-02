# Same-value project resource update event

Date: 2026-11-30 Asia/Shanghai  
Batch: `PROJ-CLI-RESOURCE-SAME-VALUE-EVENT-01`  
Mutica source: `/home/malizhi/ai/multica`, fixed SHA `757732a205239357e8893ffbf20b8cb465bc1a83`

## Contract and evidence

Mutica's `UpdateProjectResource` writes the update and publishes `EventProjectResourceUpdated` for every successful request; the fixed handler has no same-value early return. AgentFlow now has a durable `project/update` ChangeLog notification in the resource mutation transaction. The update route appends it after validation even when the submitted Git URL/ref/branch/label/position equal the stored values.

The focused disposable-MySQL test `ProjectResourceApiTests.test_same_value_resource_update_emits_id_only_project_event` passed **1/1** (**12.977 s**). It created a Git resource, submitted an identical PUT, then used a fresh ORM read to confirm all fields were unchanged and verified exactly one new ChangeLog row with action `update` and payload `{"project_id": ...}`. Existing frozen [same-value resource run-state evidence](PROJ-CLI-RESOURCE-UPDATE-SAME-VALUE-2026-11-30.md) proves an equal configuration does not cancel queued/running work or append execution events; those cases were not rerun.

Changed Python compile, scoped diff check, and the ledger checker passed; the checker remains at **80 unique leaves: 67 partial evidence / 6 unassessed / 5 verified aligned / 2 verified intentional difference**.

## Boundaries

This closes only the same-value resource update notification tuple. It does not sign off the project resource update CLI action or any T09 leaf. Project CLI formal action signoff remains **0/10**.
