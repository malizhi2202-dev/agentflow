"""MySQL regressions for Team pause/archive runtime gates."""
import unittest
from unittest.mock import patch

from sqlalchemy.orm import sessionmaker

from models.agent import Agent
from models.automation import Automation
from models.collab import WorkItemRun
from models.teams import Team, TeamMember
from services import automation_service, collab_service, team_service
from tests._mysql_harness import reset_mysql_test_engine


class TeamRuntimeGateTests(unittest.TestCase):
    def setUp(self):
        self.engine = reset_mysql_test_engine()
        self.sessions = sessionmaker(bind=self.engine)
        self.db = self.sessions()
        self.actor = {"id": "owner", "role": "member", "active": True}
        self.team = Team(slug="runtime-gates", name="Runtime gates", owner_user_id="owner")
        self.db.add(self.team)
        self.db.flush()
        self.db.add(TeamMember(team_id=self.team.id, user_id="owner", role="owner"))
        self.agent = Agent(owner_id="owner", name="Team worker", visibility="public",
                           model_provider="openai", model_name="test", api_key_encrypted="",
                           status="standby")
        self.db.add(self.agent)
        self.db.flush()
        self.team.leader_agent_id = self.agent.id
        self.automation = Automation(owner_id="owner", name="Team automation",
                                     owner_track="team", owner_id_ref=str(self.team.id),
                                     status="enabled", enabled=True)
        self.db.add(self.automation)
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def test_pausing_team_disables_its_automation_and_resume_does_not_reenable_it(self):
        team_service.set_status(self.db, self.team, "paused")
        self.db.refresh(self.automation)
        self.assertEqual(self.automation.status, "disabled")
        self.assertFalse(self.automation.enabled)
        allowed, reason, detail = automation_service.run_gate(self.automation)
        self.assertFalse(allowed)
        self.assertEqual(reason, "disabled")
        self.assertIn("团队已暂停", detail)
        self.assertIn("人工恢复", detail)

        team_service.set_status(self.db, self.team, "active")
        self.db.refresh(self.automation)
        self.assertEqual(self.automation.status, "disabled")
        self.assertFalse(self.automation.enabled)

    def test_archiving_team_disables_legacy_and_canonical_automation_refs(self):
        self.team.legacy_squad_id = 77
        legacy = Automation(owner_id="owner", name="Legacy automation", owner_track="squad",
                            owner_id_ref="77", status="enabled", enabled=True)
        self.db.add(legacy)
        self.db.commit()

        team_service.set_status(self.db, self.team, "archived")
        self.db.refresh(self.automation)
        self.db.refresh(legacy)
        self.assertEqual((self.automation.status, self.automation.enabled), ("disabled", False))
        self.assertEqual((legacy.status, legacy.enabled), ("disabled", False))

    def test_queued_team_run_is_cancelled_without_calling_agent_after_pause(self):
        item = collab_service.create_item(
            self.db, creator="owner", title="Team work", assignee_kind="agent",
            assignee_id=str(self.agent.id), team_id=str(self.team.id), status="todo",
            triage_state="triaged",
        )
        run = collab_service.record_run(self.db, item, "team-gated-run",
                                        agent_id=self.agent.id, originator_id="owner")
        team_service.set_status(self.db, self.team, "paused")

        with patch("database.SessionLocal", self.sessions), \
             patch("auth.get_user", return_value=self.actor), \
             patch("services.llm_providers.get_provider") as provider, \
             patch("services.chat_service.ChatService.send_message") as send:
            collab_service.execute_queued_task_run(run.run_id, item.id, self.agent.id)

        self.db.refresh(run)
        self.assertEqual(run.status, "cancelled")
        provider.assert_not_called()
        send.assert_not_called()

    def test_queued_team_run_is_cancelled_without_calling_agent_after_archive(self):
        item = collab_service.create_item(
            self.db, creator="owner", title="Archived team work", assignee_kind="agent",
            assignee_id=str(self.agent.id), team_id=str(self.team.id), status="todo",
            triage_state="triaged",
        )
        run = collab_service.record_run(self.db, item, "archived-team-gated-run",
                                        agent_id=self.agent.id, originator_id="owner")
        team_service.set_status(self.db, self.team, "archived")

        with patch("database.SessionLocal", self.sessions), \
             patch("auth.get_user", return_value=self.actor), \
             patch("services.llm_providers.get_provider") as provider, \
             patch("services.chat_service.ChatService.send_message") as send:
            collab_service.execute_queued_task_run(run.run_id, item.id, self.agent.id)

        self.db.refresh(run)
        self.assertEqual(run.status, "cancelled")
        provider.assert_not_called()
        send.assert_not_called()

    def test_canonical_team_assignee_is_checked_even_without_task_team_id(self):
        item = collab_service.create_item(
            self.db, creator="owner", title="Assigned team work", assignee_kind="team",
            assignee_id=str(self.team.id), status="todo", triage_state="triaged",
        )
        run = collab_service.record_run(self.db, item, "canonical-team-gated-run",
                                        agent_id=self.agent.id, originator_id="owner")
        team_service.set_status(self.db, self.team, "paused")

        with patch("database.SessionLocal", self.sessions), \
             patch("auth.get_user", return_value=self.actor), \
             patch("services.llm_providers.get_provider") as provider, \
             patch("services.chat_service.ChatService.send_message") as send:
            collab_service.execute_queued_task_run(run.run_id, item.id, self.agent.id)

        self.db.refresh(run)
        self.assertEqual(run.status, "cancelled")
        provider.assert_not_called()
        send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
