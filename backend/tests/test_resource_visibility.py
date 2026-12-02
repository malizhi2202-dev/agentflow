import unittest
import datetime
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from models.orchestration import OrchestrationInstance, OrchestrationTemplate
from models.agent import Agent
from models.project import Project
from models.rsi import Memory
from routes import agent_knowledge_api as agent_knowledge
from routes import orchestration_api
from routes.orchestration_api import (api_delete, api_deploy_template, api_detail,
                                      api_set_visibility)
from routes.projects_api import (api_create_project, api_get_project, api_update_project,
                                 api_update_memory_space, api_list_memory_entries,
                                 api_create_memory_entry, api_update_memory_entry,
                                 api_delete_memory_entry)
from routes.agent_knowledge_api import (list_agent_memory_spaces, mount_agent_memory_space,
                                        unmount_agent_memory_space)
from services.rsi_service import list_memories
from tests._auth_harness import AuthHarness
from time_utils import utcnow


def request(user_id: str):
    actor = {"id": user_id, "role": "member", "workspace_id": 1}
    return SimpleNamespace(state=SimpleNamespace(user=actor, workspace_user=actor), client=None)


class ResourceVisibilityTests(AuthHarness, unittest.TestCase):
    users = [("alice", "member"), ("bob", "member")]

    def test_private_scene_cannot_be_read_or_deleted_by_other_user(self):
        scene = OrchestrationInstance(owner_id="alice", name="s", yaml_raw="spec: {}", visibility="private")
        self.db.add(scene)
        self.db.commit()
        with self.assertRaises(HTTPException) as read_error:
            api_detail(scene.id, request("bob"), self.db)
        self.assertEqual(read_error.exception.status_code, 404)
        with self.assertRaises(HTTPException) as delete_error:
            api_delete(scene.id, request("bob"), self.db)
        self.assertEqual(delete_error.exception.status_code, 404)
        api_set_visibility(scene.id, {"visibility": "public"}, request("alice"), self.db)
        self.assertEqual(api_detail(scene.id, request("bob"), self.db)["id"], scene.id)
        with self.assertRaises(HTTPException):
            api_delete(scene.id, request("bob"), self.db)

    def test_non_owner_cannot_deploy_private_orchestration_template(self):
        template = OrchestrationTemplate(
            owner_id="alice", name="Alice private scene", yaml_raw="spec: {}",
            params_schema=[], published=False,
        )
        self.db.add(template)
        self.db.commit()

        with patch.object(orchestration_api, "api_apply", return_value={"ok": True}) as apply_scene:
            with self.assertRaises(HTTPException) as error:
                api_deploy_template(template.id, {"values": {}}, request("bob"), self.db)

        self.assertEqual(error.exception.status_code, 404)
        apply_scene.assert_not_called()
        self.assertEqual(template.deploy_count, 0)
        self.assertEqual(self.db.query(OrchestrationInstance).count(), 0)

    def test_template_owner_can_deploy_private_template(self):
        template = OrchestrationTemplate(
            owner_id="alice", name="Alice private scene", yaml_raw="spec: {}",
            params_schema=[], published=False,
        )
        self.db.add(template)
        self.db.commit()

        with patch.object(orchestration_api, "api_apply", return_value={"ok": True}) as apply_scene:
            result = api_deploy_template(template.id, {"values": {}}, request("alice"), self.db)

        self.assertEqual(result, {"ok": True})
        apply_scene.assert_called_once()
        self.assertEqual(template.deploy_count, 1)

    def test_any_user_can_deploy_published_template(self):
        template = OrchestrationTemplate(
            owner_id="alice", name="Shared scene", yaml_raw="spec: {}",
            params_schema=[], published=True,
        )
        self.db.add(template)
        self.db.commit()

        with patch.object(orchestration_api, "api_apply", return_value={"ok": True}) as apply_scene:
            result = api_deploy_template(template.id, {"values": {}}, request("bob"), self.db)

        self.assertEqual(result, {"ok": True})
        apply_scene.assert_called_once()
        self.assertEqual(template.deploy_count, 1)

    def test_public_project_is_read_only_for_other_user(self):
        project = Project(owner_id="alice", name="p", visibility="public")
        self.db.add(project)
        self.db.commit()
        self.assertEqual(api_get_project(project.id, request("bob"), self.db)["id"], project.id)
        with self.assertRaises(HTTPException) as error:
            api_update_project(project.id, {"name": "hijack"}, request("bob"), self.db)
        self.assertEqual(error.exception.status_code, 404)

    def test_project_has_one_memory_space_created_and_returned(self):
        created = api_create_project({"name": "memory-space-project"}, request("alice"), self.db)
        self.assertIsNotNone(created.get("memory_space"))
        space = created["memory_space"]
        self.assertEqual(space["project_id"], created["id"])
        self.assertEqual(space["owner_id"], "alice")
        self.assertEqual(space["visibility"], "private")

        detail = api_get_project(created["id"], request("alice"), self.db)
        self.assertEqual(detail["memory_space"]["id"], space["id"])

    def test_project_visibility_does_not_expose_private_memory_space(self):
        created = api_create_project({"name": "public-but-private-space", "visibility": "public"},
                                     request("alice"), self.db)
        self.assertIsNone(api_get_project(created["id"], request("bob"), self.db)["memory_space"])

        api_update_memory_space(created["id"], {"visibility": "public"}, request("alice"), self.db)
        shared = api_get_project(created["id"], request("bob"), self.db)["memory_space"]
        self.assertEqual(shared["visibility"], "public")

        with self.assertRaises(HTTPException) as error:
            api_update_memory_space(created["id"], {"visibility": "private"}, request("bob"), self.db)
        self.assertEqual(error.exception.status_code, 404)

    def test_agent_mount_allows_project_members_and_rechecks_membership(self):
        from models.agent import Agent
        from models.memory_space import MemorySpace
        from models.project import ProjectMember
        agent = Agent(owner_id="bob", name="bob-agent", runtime="dsh", model_provider="cli",
                      model_name="", api_key_encrypted="")
        private_space = MemorySpace(project_id=1, owner_id="alice", name="private", visibility="private")
        public_space = MemorySpace(project_id=2, owner_id="alice", name="public", visibility="public")
        # Spaces reference real projects; create them first.
        private_project = Project(owner_id="alice", name="private-project")
        public_project = Project(owner_id="alice", name="public-project")
        self.db.add_all([private_project, public_project, agent])
        self.db.flush()
        private_space.project_id = private_project.id
        public_space.project_id = public_project.id
        self.db.add_all([private_space, public_space])
        self.db.commit()

        with self.assertRaises(HTTPException) as denied:
            mount_agent_memory_space(agent.id, {"memory_space_id": private_space.id}, request("bob"), self.db)
        self.assertEqual(denied.exception.status_code, 404)

        self.db.add(ProjectMember(project_id=private_project.id, user_id="bob", added_by="alice"))
        self.db.commit()
        member_mounted = mount_agent_memory_space(
            agent.id, {"memory_space_id": private_space.id}, request("bob"), self.db,
        )
        self.assertEqual(member_mounted["memory_space"]["id"], private_space.id)
        self.assertTrue(list_agent_memory_spaces(agent.id, request("bob"), self.db)[0]["available"])

        self.db.query(ProjectMember).filter_by(project_id=private_project.id, user_id="bob").delete()
        self.db.commit()
        revoked_private = list_agent_memory_spaces(agent.id, request("bob"), self.db)
        self.assertFalse(revoked_private[0]["available"])
        self.assertEqual(unmount_agent_memory_space(agent.id, private_space.id, request("bob"), self.db), {"ok": True})

        mounted = mount_agent_memory_space(agent.id, {"memory_space_id": public_space.id}, request("bob"), self.db)
        self.assertEqual(mounted["memory_space"]["id"], public_space.id)
        self.assertEqual(len(list_agent_memory_spaces(agent.id, request("bob"), self.db)), 1)

        public_space.visibility = "private"
        self.db.commit()
        revoked = list_agent_memory_spaces(agent.id, request("bob"), self.db)
        self.assertEqual(len(revoked), 1)
        self.assertFalse(revoked[0]["available"])
        self.assertIsNone(revoked[0]["memory_space"])
        self.assertEqual(unmount_agent_memory_space(agent.id, public_space.id, request("bob"), self.db), {"ok": True})
        self.assertEqual(list_agent_memory_spaces(agent.id, request("bob"), self.db), [])

    def test_public_memory_space_mount_hides_unreadable_parent_project_identity(self):
        from models.agent import Agent
        from models.project import ProjectMember

        project = api_create_project({"name": "仅成员可见的项目"}, request("alice"), self.db)
        space_id = project["memory_space"]["id"]
        api_update_memory_space(project["id"], {"visibility": "public"}, request("alice"), self.db)
        with self.assertRaises(HTTPException) as hidden_project:
            api_get_project(project["id"], request("bob"), self.db)
        self.assertEqual(hidden_project.exception.status_code, 404)

        bob_agent = Agent(owner_id="bob", name="bob-agent", runtime="dsh",
                          model_provider="cli", model_name="", api_key_encrypted="")
        alice_agent = Agent(owner_id="alice", name="alice-agent", runtime="dsh",
                            model_provider="cli", model_name="", api_key_encrypted="")
        self.db.add_all([bob_agent, alice_agent])
        self.db.commit()

        bob_mount = mount_agent_memory_space(
            bob_agent.id, {"memory_space_id": space_id}, request("bob"), self.db,
        )
        self.assertTrue(bob_mount["available"])
        self.assertEqual(bob_mount["memory_space"]["id"], space_id)
        self.assertNotIn("project_id", bob_mount["memory_space"])
        self.assertNotIn("owner_id", bob_mount["memory_space"])
        bob_list = list_agent_memory_spaces(bob_agent.id, request("bob"), self.db)
        self.assertTrue(bob_list[0]["available"])
        self.assertEqual(bob_list[0]["memory_space"]["name"], "仅成员可见的项目 记忆空间")
        self.assertNotIn("project_id", bob_list[0]["memory_space"])
        self.assertNotIn("owner_id", bob_list[0]["memory_space"])

        alice_mount = mount_agent_memory_space(
            alice_agent.id, {"memory_space_id": space_id}, request("alice"), self.db,
        )
        self.assertEqual(alice_mount["memory_space"]["project_id"], project["id"])
        self.assertEqual(alice_mount["memory_space"]["owner_id"], "alice")

        self.db.add(ProjectMember(project_id=project["id"], user_id="bob", added_by="alice"))
        self.db.commit()
        bob_member_space = list_agent_memory_spaces(bob_agent.id, request("bob"), self.db)[0]["memory_space"]
        self.assertEqual(bob_member_space["project_id"], project["id"])
        self.assertEqual(bob_member_space["owner_id"], "alice")

    def test_project_memory_entries_follow_space_visibility_and_owner_write_access(self):
        project = api_create_project({"name": "资料项目", "visibility": "public"}, request("alice"), self.db)
        entry = api_create_memory_entry(project["id"], {
            "title": "报销规则", "content": "差旅预算编号填写在费用说明栏。",
        }, request("alice"), self.db)
        second = api_create_memory_entry(project["id"], {
            "title": "差旅审批", "content": "提交前需要负责人审批。",
        }, request("alice"), self.db)
        with self.assertRaises(HTTPException) as private_error:
            api_list_memory_entries(project["id"], request("bob"), db=self.db, limit=20, offset=0)
        self.assertEqual(private_error.exception.status_code, 404)

        api_update_memory_space(project["id"], {"visibility": "public"}, request("alice"), self.db)
        rows = api_list_memory_entries(project["id"], request("bob"), db=self.db, limit=20, offset=0)
        self.assertEqual(rows["total"], 2)
        self.assertEqual({row["id"] for row in rows["entries"]}, {entry["id"], second["id"]})
        page = api_list_memory_entries(project["id"], request("bob"), db=self.db, limit=1, offset=1)
        self.assertEqual(page["total"], 2)
        self.assertEqual(len(page["entries"]), 1)
        self.assertEqual(page["entries"][0]["id"], entry["id"])
        with self.assertRaises(HTTPException):
            api_update_memory_entry(project["id"], entry["id"], {"content": "被篡改"}, request("bob"), self.db)
        with self.assertRaises(HTTPException):
            api_delete_memory_entry(project["id"], entry["id"], request("bob"), self.db)

        updated = api_update_memory_entry(project["id"], entry["id"], {
            "content": "差旅预算编号填写在费用说明栏，提交时附预算审批单。",
        }, request("alice"), self.db)
        self.assertIn("审批单", updated["content"])
        api_update_memory_space(project["id"], {"visibility": "private"}, request("alice"), self.db)
        with self.assertRaises(HTTPException):
            api_list_memory_entries(project["id"], request("bob"), db=self.db, limit=20, offset=0)
        self.assertEqual(api_list_memory_entries(project["id"], request("alice"), db=self.db,
                                                 limit=20, offset=0)["total"], 2)

    def test_memory_visibility_rechecked_on_each_read(self):
        memory = Memory(owner_id="alice", cue="cue", lesson="lesson", visibility="public")
        self.db.add(memory)
        self.db.commit()
        self.assertEqual(len(list_memories(self.db, owner_id="bob")), 1)
        memory.visibility = "private"
        self.db.commit()
        self.assertEqual(list_memories(self.db, owner_id="bob"), [])

    def test_public_memory_hides_owner_and_provenance_fields_from_other_users(self):
        memory = Memory(
            owner_id="alice", cue="公开提示", lesson="公开经验", content="可复用正文",
            visibility="public", source_ref="private://conversation/secret-123",
            evidence_json='[{"source":"private conversation","excerpt":"private quote"}]',
            status="promoted", life_status="active", confounded=1,
            source_seq=12, cites_seq=3, pollution_flagged=1,
        )
        self.db.add(memory)
        self.db.commit()

        owner_row = list_memories(self.db, owner_id="alice")[0]
        public_row = list_memories(self.db, owner_id="bob")[0]

        self.assertEqual(owner_row["owner_id"], "alice")
        self.assertEqual(owner_row["source_ref"], "private://conversation/secret-123")
        self.assertIn("evidence", owner_row)
        self.assertEqual(public_row["cue"], "公开提示")
        self.assertEqual(public_row["lesson"], "公开经验")
        self.assertEqual(public_row["content"], "可复用正文")
        self.assertTrue(public_row["mountable"])
        for key in (
            "owner_id", "evidence", "source_ref", "source_run_id",
            "source_conversation_id", "status", "life_status", "quarantine_until",
            "confounded", "source_seq", "cites_seq", "pollution_flagged",
            "post_ingest_scan", "decay_score", "last_used_at",
        ):
            self.assertNotIn(key, public_row)

    def test_public_non_promoted_memory_is_visible_but_not_mountable(self):
        memory = Memory(owner_id="alice", cue="draft", lesson="draft", visibility="public",
                        status="confounded", life_status="active")
        self.db.add(memory)
        self.db.commit()

        public_row = list_memories(self.db, owner_id="bob")[0]

        self.assertNotIn("status", public_row)
        self.assertFalse(public_row["mountable"])

    def test_agent_rsi_memory_mount_is_owner_managed_and_revocation_is_live(self):
        from models.rsi import AgentRsiMemoryMount

        agent = Agent(owner_id="alice", name="Alice public assistant", runtime="codex",
                      model_provider="openai", model_name="test", api_key_encrypted="",
                      visibility="public")
        alice_private = Memory(owner_id="alice", cue="private", lesson="private lesson",
                              content="ALICE_PRIVATE_MEMORY", status="promoted", life_status="active")
        bob_public = Memory(owner_id="bob", cue="public", lesson="public lesson",
                            content="BOB_PUBLIC_MEMORY", visibility="public",
                            status="promoted", life_status="active")
        bob_private = Memory(owner_id="bob", cue="private", lesson="private lesson",
                             content="BOB_PRIVATE_MEMORY", status="promoted", life_status="active")
        unpromoted = Memory(owner_id="alice", cue="draft", lesson="draft lesson",
                            content="DRAFT_MEMORY", status="confounded", life_status="active")
        quarantined = Memory(owner_id="alice", cue="quarantined", lesson="quarantined lesson",
                             content="QUARANTINED_MEMORY", status="promoted", life_status="active",
                             quarantine_until=utcnow() + datetime.timedelta(minutes=5))
        self.db.add_all([agent, alice_private, bob_public, bob_private, unpromoted, quarantined])
        self.db.commit()

        own_mount = agent_knowledge.mount_agent_rsi_memory(
            agent.id, {"memory_id": alice_private.id}, request("alice"), self.db)
        public_mount = agent_knowledge.mount_agent_rsi_memory(
            agent.id, {"memory_id": bob_public.id}, request("alice"), self.db)
        duplicate = agent_knowledge.mount_agent_rsi_memory(
            agent.id, {"memory_id": bob_public.id}, request("alice"), self.db)
        self.assertEqual(duplicate["id"], public_mount["id"])
        self.assertTrue(own_mount["available"])
        self.assertEqual(public_mount["memory"]["content"], "BOB_PUBLIC_MEMORY")
        self.assertNotIn("owner_id", public_mount["memory"])
        self.assertNotIn("source_ref", public_mount["memory"])

        with self.assertRaises(HTTPException) as private_error:
            agent_knowledge.mount_agent_rsi_memory(
                agent.id, {"memory_id": bob_private.id}, request("alice"), self.db)
        self.assertEqual(private_error.exception.status_code, 404)
        with self.assertRaises(HTTPException) as state_error:
            agent_knowledge.mount_agent_rsi_memory(
                agent.id, {"memory_id": unpromoted.id}, request("alice"), self.db)
        self.assertEqual(state_error.exception.status_code, 404)
        with self.assertRaises(HTTPException) as quarantine_error:
            agent_knowledge.mount_agent_rsi_memory(
                agent.id, {"memory_id": quarantined.id}, request("alice"), self.db)
        self.assertEqual(quarantine_error.exception.status_code, 404)
        with self.assertRaises(HTTPException) as actor_error:
            agent_knowledge.list_agent_mounted_memories(agent.id, request("bob"), self.db)
        self.assertEqual(actor_error.exception.status_code, 404)

        bob_list = agent_knowledge.list_agent_mounted_memories(agent.id, request("alice"), self.db)
        self.assertTrue(next(row for row in bob_list if row["memory_id"] == bob_public.id)["available"])
        bob_public.visibility = "private"
        self.db.commit()
        revoked = agent_knowledge.list_agent_mounted_memories(agent.id, request("alice"), self.db)
        revoked_mount = next(row for row in revoked if row["memory_id"] == bob_public.id)
        self.assertFalse(revoked_mount["available"])
        self.assertIsNone(revoked_mount["memory"])
        self.assertEqual(agent_knowledge.unmount_agent_rsi_memory(
            agent.id, bob_public.id, request("alice"), self.db), {"ok": True})
        self.assertEqual(self.db.query(AgentRsiMemoryMount).filter_by(
            agent_id=agent.id, memory_id=bob_public.id).count(), 0)
