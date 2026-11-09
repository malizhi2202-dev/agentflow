"""Run the real Agent catalog browser flow against a temporary SQLite service."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from datetime import datetime

from isolated_stack import FRONTEND, IsolatedStack, TEST_PASSWORD


def main() -> int:
    if not (Path(FRONTEND) / "dist" / "index.html").is_file():
        print("Build frontend first: cd frontend && npm run build", file=sys.stderr)
        return 2
    with IsolatedStack(frontend=True, frontend_mode="preview") as stack:
        now = datetime.utcnow().isoformat(sep=" ")
        conn = sqlite3.connect(stack.root / "database.sqlite3")
        conn.execute(
            "INSERT INTO runtime_registry "
            "(machine_id,machine_name,cli,protocol_family,binary_path,source_file,version,models,"
            "models_error,capabilities,owner_id,visibility,last_seen,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("agent-browser-machine", "Isolated browser runtime", "hermes", "exec", "", "",
             "e2e", json.dumps(["test-model"]), "", json.dumps(["exec"]), "e2e", "private",
             now, now, now),
        )
        conn.commit()
        conn.close()

        env = os.environ.copy()
        env["AGENTFLOW_E2E_BASE_URL"] = f"http://127.0.0.1:{stack.frontend_port}"
        env["AGENTFLOW_E2E_PASSWORD"] = TEST_PASSWORD
        result = subprocess.run(
            ["npx", "playwright", "test", "--config", "playwright.real.config.ts",
             "e2e-real/agent-catalog.spec.ts"],
            cwd=FRONTEND, env=env, check=False,
        )
        return result.returncode


if __name__ == "__main__":
    sys.exit(main())
