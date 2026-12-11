"""Create the first administrator in a fresh 4A database.

Run once with ``python -m backend.bootstrap_admin`` from the project root.
The generated password is printed only to this process' terminal output.
"""

from __future__ import annotations

import secrets
import uuid

from backend import database
from backend.database import transaction
from backend.security import hash_password


def main() -> int:
    database.initialize()
    username = "admin"
    password = secrets.token_urlsafe(32)

    with transaction(immediate=True) as conn:
        user_count = conn.execute("SELECT count(*) FROM users").fetchone()[0]
        if user_count:
            raise SystemExit("Bootstrap refused: this database already contains a user.")

        role = conn.execute("SELECT id FROM roles WHERE name='admin' AND enabled=1").fetchone()
        if not role:
            raise SystemExit("Bootstrap refused: the enabled admin role is missing.")

        created = conn.execute(
            "INSERT INTO users(username,password_hash,active) VALUES (?,?,1)",
            (username, hash_password(password)),
        )
        user_id = created.lastrowid
        conn.execute("INSERT INTO user_roles(user_id,role_id) VALUES (?,?)", (user_id, role[0]))
        conn.execute(
            "INSERT INTO audit_events(actor_id,action,target,outcome,request_id) VALUES (NULL,?,?,?,?)",
            ("bootstrap.admin.create", str(user_id), "success", str(uuid.uuid4())),
        )

    print("Initial administrator created. Save these credentials now; the password cannot be shown again.")
    print(f"Username: {username}")
    print(f"Password: {password}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
