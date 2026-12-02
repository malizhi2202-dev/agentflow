"""MySQL regressions: canonical Teams with retained legacy identity cannot be hard-deleted."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from tests._auth_harness import AuthHarness


class TestTeamLegacyDeleteGuard(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member")]

    def _team(self, slug: str, legacy_id: int | None = None):
        from models.agent import Agent
        from models.teams import Squad, Team
        from services.team_service import create_team

        team = create_team(self.db, {"id": "alice", "role": "member"},
                           slug, slug, owner_user_id="alice")
        if legacy_id is not None:
            leader = Agent(name=f"{slug} historical leader", owner_id="alice",
                           model_provider="deepseek", model_name="deepseek-flash",
                           api_key_encrypted="x", status="active")
            self.db.add(leader)
            self.db.flush()
            team.legacy_squad_id = legacy_id
            self.db.add(Squad(id=legacy_id, slug=f"legacy-{slug}", name=slug,
                              leader_agent_id=leader.id, created_by="alice", status="active"))
            self.db.commit()
        self.db.refresh(team)
        return team

    def _assert_delete_rejected(self, team, expected_text: str):
        from services.team_service import TeamConflict, delete_empty_team

        with self.assertRaisesRegex(TeamConflict, expected_text):
            delete_empty_team(self.db, team)

    def test_mapped_team_is_retained_even_without_any_legacy_reference(self):
        team = self._team("legacy-empty", legacy_id=9101)
        self._assert_delete_rejected(team, "旧小队身份")

    def test_legacy_task_reference_blocks_team_delete(self):
        from models.collab import WorkItem

        team = self._team("legacy-task", legacy_id=9102)
        self.db.add(WorkItem(title="Historical task", creator_id="alice",
                             assignee_kind="squad", assignee_id="9102", squad_id=9102))
        self.db.commit()

        self._assert_delete_rejected(team, "旧小队任务")

    def test_legacy_project_reference_blocks_team_delete(self):
        from models.project import Project

        team = self._team("legacy-project", legacy_id=9103)
        self.db.add(Project(owner_id="alice", name="Historical project",
                            lead_kind="squad", lead_id="9103"))
        self.db.commit()

        self._assert_delete_rejected(team, "旧小队项目")

    def test_legacy_automation_reference_blocks_team_delete(self):
        from models.automation import Automation

        team = self._team("legacy-automation", legacy_id=9104)
        self.db.add(Automation(owner_id="alice", name="Historical automation",
                               owner_track="squad", owner_id_ref="9104"))
        self.db.commit()

        self._assert_delete_rejected(team, "旧小队自动化")

    def test_canonical_automation_reference_blocks_team_delete(self):
        from models.automation import Automation

        team = self._team("canonical-automation")
        self.db.add(Automation(owner_id="alice", name="Team automation",
                               owner_track="team", owner_id_ref=str(team.id)))
        self.db.commit()

        self._assert_delete_rejected(team, "自动化")

    def test_unmapped_unreferenced_empty_team_can_still_be_deleted(self):
        from services.team_service import delete_empty_team

        team = self._team("empty-team")
        team_id = team.id
        delete_empty_team(self.db, team)
        self.assertIsNone(self.db.get(type(team), team_id))


if __name__ == "__main__":
    unittest.main()
