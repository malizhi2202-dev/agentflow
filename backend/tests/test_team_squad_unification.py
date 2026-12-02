"""MySQL-only integration checks for the durable legacy squad identity."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import migrations
from models.collab import WorkItemRun
from tests.test_migrations import MySQLConnection
from tests._mysql_harness import disposable_mysql_database


class TestTeamSquadIdentityMigration(unittest.TestCase):
    def setUp(self):
        self.database = disposable_mysql_database()
        self.engine = self.database.__enter__()
        self.conn = MySQLConnection(self.engine.raw_connection())
        self._schema()

    def tearDown(self):
        self.conn.close()
        self.engine.dispose()
        self.database.__exit__(None, None, None)

    def _schema(self):
        self.conn.execute("CREATE TABLE agents (id INT PRIMARY KEY, owner_id VARCHAR(64), status VARCHAR(16)) ENGINE=InnoDB")
        self.conn.execute("CREATE TABLE teams (id INT AUTO_INCREMENT PRIMARY KEY, slug VARCHAR(32) NOT NULL UNIQUE, name VARCHAR(64) NOT NULL, description TEXT, owner_user_id VARCHAR(64) NOT NULL, status VARCHAR(16), visibility VARCHAR(16) DEFAULT 'private', leader_agent_id INT NULL, instructions TEXT, token_soft_limit INT DEFAULT 80000, token_hard_limit INT DEFAULT 100000, max_agents INT DEFAULT 10, max_workflows INT DEFAULT 5, max_members INT DEFAULT 20, created_at DATETIME, updated_at DATETIME) ENGINE=InnoDB")
        self.conn.execute("CREATE TABLE team_members (id INT AUTO_INCREMENT PRIMARY KEY, team_id INT NOT NULL, user_id VARCHAR(64) NOT NULL, role VARCHAR(16), created_at DATETIME, UNIQUE KEY ux_team_member (team_id, user_id)) ENGINE=InnoDB")
        self.conn.execute("CREATE TABLE team_agent_members (id INT AUTO_INCREMENT PRIMARY KEY, team_id INT NOT NULL, agent_id INT NOT NULL, role VARCHAR(32), created_at DATETIME, UNIQUE KEY ux_team_agent_member (team_id, agent_id)) ENGINE=InnoDB")
        self.conn.execute("CREATE TABLE squads (id INT AUTO_INCREMENT PRIMARY KEY, slug VARCHAR(32) NOT NULL UNIQUE, name VARCHAR(64) NOT NULL, leader_agent_id INT NOT NULL, instructions TEXT, status VARCHAR(16), created_by VARCHAR(64), created_at DATETIME, updated_at DATETIME) ENGINE=InnoDB")
        self.conn.execute("CREATE TABLE squad_members (id INT AUTO_INCREMENT PRIMARY KEY, squad_id INT NOT NULL, member_kind VARCHAR(16), member_id VARCHAR(64), role VARCHAR(32), created_by VARCHAR(64), created_at DATETIME, UNIQUE KEY ux_squad_member (squad_id, member_kind, member_id)) ENGINE=InnoDB")
        self.conn.execute("INSERT INTO agents VALUES (10, 'alice', 'active'), (11, 'alice', 'active')")
        self.conn.execute("INSERT INTO squads (id, slug, name, leader_agent_id, instructions, status, created_by) VALUES (1, 'legacy-one', 'Same name', 10, 'guide one', 'active', 'alice'), (2, 'legacy-two', 'Same name', 11, 'guide two', 'active', 'alice'), (3, 'orphan', 'Orphan', 99, 'unresolved', 'active', 'alice')")
        self.conn.execute("INSERT INTO squad_members (squad_id, member_kind, member_id, role) VALUES (1, 'member', 'bob', 'member'), (1, 'agent', '11', 'expert-reviewer'), (2, 'member', 'carol', 'member')")
        self.conn.commit()

    def test_migration_maps_duplicate_names_to_distinct_teams_and_copies_roster_once(self):
        migration = migrations.m097_team_legacy_squad_identity
        migration(self.conn, "mysql")
        migration(self.conn, "mysql")

        rows = self.conn.execute("SELECT legacy_squad_id, id, name, leader_agent_id, instructions FROM teams WHERE legacy_squad_id IS NOT NULL ORDER BY legacy_squad_id").fetchall()
        self.assertEqual([row[0] for row in rows], [1, 2])
        self.assertNotEqual(rows[0][1], rows[1][1])
        self.assertEqual([(row[2], row[3], row[4]) for row in rows],
                         [("Same name", 10, "guide one"), ("Same name", 11, "guide two")])
        team_one = rows[0][1]
        self.assertEqual(self.conn.execute("SELECT role FROM team_members WHERE team_id=%s AND user_id='bob'", (team_one,)).fetchone()[0], "member")
        self.assertEqual(self.conn.execute("SELECT role FROM team_agent_members WHERE team_id=%s AND agent_id=11", (team_one,)).fetchone()[0], "expert-reviewer")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM team_members WHERE team_id=%s AND user_id='bob'", (team_one,)).fetchone()[0], 1)

    def test_unresolvable_squad_is_recorded_and_not_mapped(self):
        migrations.m097_team_legacy_squad_identity(self.conn, "mysql")

        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM teams WHERE legacy_squad_id=3").fetchone()[0], 0)
        issue = self.conn.execute("SELECT reason FROM team_squad_migration_conflicts WHERE legacy_squad_id=3").fetchone()
        self.assertIsNotNone(issue)
        self.assertEqual(issue[0], "missing_leader_agent")

    def test_existing_m041_slug_provenance_is_mapped_without_fuzzy_name_match(self):
        self.conn.execute("INSERT INTO teams (slug, name, owner_user_id, status, leader_agent_id, instructions) VALUES ('legacy-one', 'Different current name', 'alice', 'active', 10, 'current guide')")
        self.conn.commit()
        migrations.m097_team_legacy_squad_identity(self.conn, "mysql")

        row = self.conn.execute("SELECT legacy_squad_id, name, instructions FROM teams WHERE slug='legacy-one'").fetchone()
        self.assertEqual(row, (1, "Different current name", "current guide"))
        self.assertEqual(self.conn.execute("SELECT id FROM teams WHERE legacy_squad_id=2").fetchone()[0] != row[0], True)

    def test_missing_leader_conflict_is_retained_and_resolved_after_agent_recovers(self):
        migrations.m097_team_legacy_squad_identity(self.conn, "mysql")
        issue = self.conn.execute(
            "SELECT reason, detail, resolution_status, resolved_at "
            "FROM team_squad_migration_conflicts WHERE legacy_squad_id=3"
        ).fetchone()
        self.assertEqual(issue, ("missing_leader_agent", "99", "open", None))

        self.conn.execute("INSERT INTO agents VALUES (99, 'alice', 'active')")
        self.conn.commit()
        migrations.m097_team_legacy_squad_identity(self.conn, "mysql")

        issue = self.conn.execute(
            "SELECT reason, detail, resolution_status, resolved_at "
            "FROM team_squad_migration_conflicts WHERE legacy_squad_id=3"
        ).fetchone()
        self.assertEqual(issue[0:3], ("missing_leader_agent", "99", "resolved"))
        self.assertIsNotNone(issue[3])
        team_id = self.conn.execute(
            "SELECT id FROM teams WHERE legacy_squad_id=3"
        ).fetchone()[0]
        self.assertEqual(self.conn.execute(
            "SELECT role FROM team_agent_members WHERE team_id=%s AND agent_id=99",
            (team_id,),
        ).fetchone()[0], "leader")

    def test_existing_conflict_audit_row_is_extended_and_resolved_without_deletion(self):
        self.conn.execute(
            "CREATE TABLE team_squad_migration_conflicts ("
            "legacy_squad_id INT PRIMARY KEY, reason VARCHAR(48) NOT NULL, "
            "detail TEXT NOT NULL, detected_at DATETIME NOT NULL) ENGINE=InnoDB"
        )
        self.conn.execute(
            "INSERT INTO team_squad_migration_conflicts "
            "(legacy_squad_id, reason, detail, detected_at) VALUES (2, 'previous_conflict', 'audit detail', '2024-01-02 03:04:05')"
        )
        self.conn.commit()

        migrations.m097_team_legacy_squad_identity(self.conn, "mysql")

        issue = self.conn.execute(
            "SELECT reason, detail, detected_at, resolution_status, resolved_at "
            "FROM team_squad_migration_conflicts WHERE legacy_squad_id=2"
        ).fetchone()
        self.assertEqual(issue[0:2], ("previous_conflict", "audit detail"))
        self.assertEqual(str(issue[2]), "2024-01-02 03:04:05")
        self.assertEqual(issue[3], "resolved")
        self.assertIsNotNone(issue[4])

    def test_rerun_repairs_mapped_roster_and_adds_leader_missing_from_snapshot(self):
        migrations.m097_team_legacy_squad_identity(self.conn, "mysql")
        team_id = self.conn.execute(
            "SELECT id FROM teams WHERE legacy_squad_id=1"
        ).fetchone()[0]
        leader = self.conn.execute(
            "SELECT role FROM team_agent_members WHERE team_id=%s AND agent_id=10",
            (team_id,),
        ).fetchone()
        self.assertEqual(leader[0], "leader")

        self.conn.execute("DELETE FROM team_agent_members WHERE team_id=%s AND agent_id=10", (team_id,))
        self.conn.execute(
            "INSERT INTO squad_members (squad_id, member_kind, member_id, role) "
            "VALUES (1, 'agent', '99', 'reviewer')"
        )
        self.conn.commit()
        migrations.m097_team_legacy_squad_identity(self.conn, "mysql")
        issue = self.conn.execute(
            "SELECT resolution_status, reason FROM team_squad_migration_conflicts WHERE legacy_squad_id=1"
        ).fetchone()
        self.assertEqual(issue, ("open", "incomplete_legacy_roster"))

        self.conn.execute("INSERT INTO agents VALUES (99, 'alice', 'active')")
        self.conn.commit()
        migrations.m097_team_legacy_squad_identity(self.conn, "mysql")
        leader = self.conn.execute(
            "SELECT role FROM team_agent_members WHERE team_id=%s AND agent_id=10", (team_id,),
        ).fetchone()
        reviewer = self.conn.execute(
            "SELECT role FROM team_agent_members WHERE team_id=%s AND agent_id=99", (team_id,),
        ).fetchone()
        self.assertEqual(leader[0], "leader")
        self.assertEqual(reviewer[0], "reviewer")
        issue = self.conn.execute(
            "SELECT resolution_status, resolved_at FROM team_squad_migration_conflicts WHERE legacy_squad_id=1"
        ).fetchone()
        self.assertEqual(issue[0], "resolved")
        self.assertIsNotNone(issue[1])


from tests._auth_harness import AuthHarness


class TestSquadCompatibilityAPI(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):
        super().setUp()
        from models.agent import Agent
        from models.teams import Squad, Team, TeamAgentMember
        from services import team_service
        agent = Agent(name="Leader", owner_id="alice", runtime="claude_code",
                      model_provider="deepseek", model_name="deepseek-flash",
                      api_key_encrypted="", status="active")
        self.agent = agent
        self.db.add(agent)
        self.db.commit()
        self.db.refresh(agent)
        self.team = team_service.create_team(self.db, {"id": "alice", "role": "member"},
                                             "stable-team", "Canonical Team", "alice")
        self.team.legacy_squad_id = 1001
        self.team.leader_agent_id = agent.id
        self.db.add(TeamAgentMember(team_id=self.team.id, agent_id=agent.id, role="leader"))
        self.db.add(Squad(id=1001, slug="legacy-squad", name="Old name",
                          leader_agent_id=agent.id, instructions="stale copy",
                          status="active", created_by="bob"))
        self.db.commit()

    def test_legacy_member_write_uses_team_acl_and_never_writes_squad_members(self):
        alice = self.client("alice")
        bob = self.client("bob")

        denied = bob.post("/api/squads/1001/members", json={
            "member_kind": "member", "member_id": "bob",
        })
        self.assertEqual(denied.status_code, 403)
        added = alice.post("/api/squads/1001/members", json={
            "member_kind": "member", "member_id": "bob",
        })
        self.assertEqual(added.status_code, 200, added.text)
        from models.teams import SquadMember, TeamMember
        self.assertEqual(self.db.query(TeamMember).filter_by(team_id=self.team.id,
                          user_id="bob", role="member").count(), 1)
        self.assertEqual(self.db.query(SquadMember).filter_by(squad_id=1001).count(), 0)

    def test_unmapped_squad_creator_cannot_read_via_legacy_authorization(self):
        from models.agent import Agent
        from models.teams import Squad
        agent = Agent(name="Other Leader", owner_id="bob", runtime="claude_code",
                      model_provider="deepseek", model_name="deepseek-flash",
                      api_key_encrypted="", status="active")
        self.db.add(agent)
        self.db.flush()
        self.db.add(Squad(id=1002, slug="unmapped", name="Unmapped",
                          leader_agent_id=agent.id, created_by="bob", status="active"))
        self.db.commit()

        response = self.client("bob").get("/api/squads/1002")
        self.assertEqual(response.status_code, 404)

    def test_public_legacy_detail_is_team_public_read_without_roster(self):
        alice = self.client("alice")
        bob = self.client("bob")
        changed = alice.put(f"/api/teams/{self.team.slug}/visibility", json={"visibility": "public"})
        self.assertEqual(changed.status_code, 200, changed.text)

        response = bob.get("/api/squads/1001")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["squad"]["team_id"], self.team.id)
        self.assertEqual(response.json()["squad"]["members"], [])

    def test_legacy_task_assignment_writes_canonical_team_and_keeps_history_id(self):
        response = self.client("alice").post("/api/tasks", json={
            "title": "Legacy assignment", "status": "backlog",
            "assignee_kind": "squad", "assignee_id": "1001",
        })
        self.assertEqual(response.status_code, 200, response.text)
        task = response.json()["task"]
        self.assertEqual(task["assignee_kind"], "team")
        self.assertEqual(task["assignee_id"], str(self.team.id))
        self.assertEqual(task["squad_id"], 1001)

    def test_legacy_project_lead_is_saved_as_team(self):
        response = self.client("alice").post("/api/projects", json={
            "name": "Legacy lead project", "lead_kind": "squad", "lead_id": "1001",
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["lead_kind"], "team")
        self.assertEqual(response.json()["lead_id"], str(self.team.id))

    def _legacy_assigned_task(self, squad_id=1001):
        from models.collab import WorkItem
        item = WorkItem(title="Legacy squad task", creator_id="alice", status="todo",
                        triage_state="triaged", assignee_kind="squad",
                        assignee_id=str(squad_id))
        self.db.add(item)
        self.db.commit()
        self.db.refresh(item)
        return item

    def _post_comment(self, task_id, user_id="alice"):
        with patch("routes.tasks_api.collab_service.execute_queued_task_run") as execute:
            response = self.client(user_id).post(f"/api/tasks/{task_id}/comment", json={
                "body": "continue with this task",
            })
        return response, execute

    def test_unmapped_legacy_squad_never_wakes_its_historical_leader(self):
        from models.teams import Squad
        unmapped_id = 1002
        self.db.add(Squad(id=unmapped_id, slug="unmapped-comment-target", name="Unmapped",
                          leader_agent_id=self.agent.id, created_by="alice", status="active"))
        self.db.commit()
        item = self._legacy_assigned_task(unmapped_id)

        response, execute = self._post_comment(item.id)

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["runs"], [])
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=item.id).count(), 0)
        execute.assert_not_called()

    def test_mapped_legacy_task_comment_wakes_team_leader_but_not_foreign_user(self):
        item = self._legacy_assigned_task()

        denied, denied_execute = self._post_comment(item.id, "bob")
        self.assertEqual(denied.status_code, 404)
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=item.id).count(), 0)
        denied_execute.assert_not_called()

        response, execute = self._post_comment(item.id)

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(response.json()["runs"]), 1)
        run = self.db.query(WorkItemRun).filter_by(work_item_id=item.id).one()
        self.assertEqual(run.agent_id, self.agent.id)
        execute.assert_called_once()

    def test_archived_team_or_disabled_leader_fails_closed_for_legacy_comments(self):
        from models.agent import Agent
        item = self._legacy_assigned_task()
        self.team.status = "archived"
        self.db.commit()
        response, execute = self._post_comment(item.id)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["runs"], [])
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=item.id).count(), 0)
        execute.assert_not_called()
        self.team.status = "active"
        self.db.query(Agent).filter_by(id=self.agent.id).update({Agent.status: "disabled"})
        self.db.commit()
        response, execute = self._post_comment(item.id)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["runs"], [])
        self.assertEqual(self.db.query(WorkItemRun).filter_by(work_item_id=item.id).count(), 0)
        execute.assert_not_called()

    def test_stale_squad_member_snapshot_neither_grants_access_nor_blocks_agent_delete(self):
        from models.agent import Agent
        from models.teams import SquadMember
        worker = Agent(name="Historical worker", owner_id="alice", runtime="claude_code",
                       model_provider="deepseek", model_name="deepseek-flash",
                       api_key_encrypted="", status="active")
        self.db.add(worker)
        self.db.flush()
        self.db.add(SquadMember(squad_id=1001, member_kind="agent", member_id=str(worker.id),
                                role="member"))
        self.db.commit()

        visible = self.client("alice").get("/api/squads/1001")
        self.assertEqual(visible.status_code, 200, visible.text)
        self.assertNotIn(str(worker.id), [row["member_id"] for row in visible.json()["squad"]["members"]])
        deleted = self.client("alice").delete(f"/api/agents/{worker.id}")
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertEqual(self.db.query(SquadMember).filter_by(
            squad_id=1001, member_id=str(worker.id)).count(), 1)


if __name__ == "__main__":
    unittest.main()
