"""Explicit maintenance operations; never called by startup schema migrations.

The caller owns the transaction and must commit only after an explicit apply request.
"""
from migrations import _table_exists, _columns


def cleanup_known_test_teams(conn, dialect: str, *, apply: bool = False) -> list[int]:
    """Preview by default; remove only the previously identified empty test teams."""
    if not _table_exists(conn, dialect, "teams"):
        return []
    slugs = (
        "mysql-888987", "mysql-094746", "mysql-215569", "mysql-052397",
        "mysql-104735", "mysql-189134", "mysql-269061", "mysql-443393",
        "mysql-501892", "mysql-554910", "mysql-339186", "mysql-405725",
        "mysql-469425",
    )
    ph = "%s" if dialect == "mysql" else "?"
    candidates = []
    for slug in slugs:
        cur = conn.cursor()
        cur.execute(f"SELECT id, name, status, leader_agent_id, owner_user_id FROM teams WHERE slug = {ph}", (slug,))
        row = cur.fetchone()
        if row is None:
            continue
        team_id, name, status, leader_id, owner_id = row
        if name != f"MySQL 团队 {slug.split('-')[1]}" or status != "paused" or leader_id is not None:
            continue
        if any(_table_exists(conn, dialect, table) and _count_refs(conn, table, "team_id", team_id, ph)
               for table in ("agents", "workflows", "tools", "knowledge_sources", "domains", "team_agent_members", "work_items")):
            continue
        if _table_exists(conn, dialect, "work_items"):
            check = conn.cursor()
            check.execute(f"SELECT 1 FROM work_items WHERE assignee_kind = 'team' AND assignee_id = {ph} LIMIT 1", (str(team_id),))
            if check.fetchone():
                continue
        if _table_exists(conn, dialect, "projects") and "lead_kind" in _columns(conn, dialect, "projects"):
            check = conn.cursor()
            check.execute(f"SELECT 1 FROM projects WHERE lead_kind = 'team' AND lead_id = {ph} LIMIT 1", (str(team_id),))
            if check.fetchone():
                continue
        if _table_exists(conn, dialect, "team_members"):
            check = conn.cursor()
            check.execute(f"SELECT 1 FROM team_members WHERE team_id = {ph} "
                          f"AND (user_id <> {ph} OR role <> 'owner') LIMIT 1", (team_id, owner_id))
            if check.fetchone():
                continue
        candidates.append(int(team_id))
        if apply:
            conn.cursor().execute(f"DELETE FROM team_members WHERE team_id = {ph}", (team_id,))
            conn.cursor().execute(f"DELETE FROM teams WHERE id = {ph}", (team_id,))
    return candidates


def _count_refs(conn, table: str, column: str, value, ph: str) -> bool:
    cur = conn.cursor()
    cur.execute(f"SELECT 1 FROM {table} WHERE {column} = {ph} LIMIT 1", (value,))
    return cur.fetchone() is not None

