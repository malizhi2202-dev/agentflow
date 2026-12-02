# Project CLI create empty-title rejection (2026-11-30)

## Scope

Prove the CLI rejects an explicitly empty `--title` before making any HTTP request. The API route itself does not validate a nonempty project name at its handler, so this is specifically a client-side CLI contract.

## Verification

`ProjectCliTests.test_create_rejects_empty_title_before_network_request` uses a local request-counting HTTP server and invokes:

```text
python3 scripts/agentflow_cli.py project create --title "" --output json
```

The CLI exits with code 1 and reports `项目标题不能为空`; the server observes **zero requests**. Result: focused fake-server test **1/1 passed** in 0.503 seconds.

## Disposition

- Explicit empty-title input is rejected before create can reach the API.
- This does not cover absent `--title` (argparse requires the option), whitespace-only title is covered by the same `strip()` guard, or server-side API callers bypassing the CLI.
- No production code changed. Project CLI formal signoff remains **0/10** and no T09 leaf changed.
