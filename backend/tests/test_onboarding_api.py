"""ONB-01 durable user onboarding state and idempotent completion."""
import unittest
import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import auth
import config
from models.workspace import Workspace
from models.workspace import WorkspaceMember
from models.runtime_registry import RuntimeRegistry
from models.agent import Agent
from models.chat_run import ChatRun
from models.user import AppUser
from services.chat_queue import consume_one_queued_chat, runtime_is_offline
from services import runtime_registry
from services import user_store
from tests._auth_harness import AuthHarness


class OnboardingApiTests(AuthHarness, unittest.TestCase):
    users = [("root", "admin"), ("alice", "member"), ("bob", "member")]

    def setUp(self):
        super().setUp()
        user_store.replace_all(auth.load_users()["users"], db=self.db)
        self.db.expire_all()

    def test_questionnaire_survives_reload_and_completion_is_idempotent(self):
        client = self.client("alice")
        self.assertIsNone(client.get("/api/auth/me").json()["user"]["onboarded_at"])
        questionnaire = {"version": 2, "role": "developer", "use_case": ["coding"],
                         "role_skipped": False, "use_case_skipped": False}
        response = client.patch("/api/me/onboarding", json={"questionnaire": questionnaire})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(client.get("/api/auth/me").json()["user"]["onboarding_questionnaire"], questionnaire)
        workspace_id = self.db.query(Workspace).filter_by(slug="default").one().id
        first = client.post("/api/me/onboarding/complete", json={
            "workspace_id": workspace_id, "completion_path": "runtime_skipped"})
        self.assertEqual(first.status_code, 200, first.text)
        second = client.post("/api/me/onboarding/complete", json={
            "workspace_id": workspace_id, "completion_path": "runtime_skipped"})
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(first.json()["onboarded_at"], second.json()["onboarded_at"])

    def test_file_backed_users_bootstrap_once_and_new_user_stays_unfinished(self):
        self.db.query(AppUser).delete()
        self.db.commit()
        with patch.object(user_store, "engine", self.engine):
            self.assertEqual(user_store.bootstrap_legacy_users(), 3)
            self.assertEqual(user_store.bootstrap_legacy_users(), 0)
        self.db.expire_all()
        self.assertEqual(self.db.query(AppUser).count(), 3)
        self.assertTrue(all(row.onboarded_at is not None for row in self.db.query(AppUser).all()))
        user_store.upsert({"id": "new", "name": "new", "role": "member", "active": True}, db=self.db)
        self.db.expire_all()
        self.assertIsNone(self.db.query(AppUser).filter_by(id="new").one().onboarded_at)

    def test_invalid_questionnaire_and_foreign_workspace_do_not_complete(self):
        client = self.client("alice")
        bad = client.patch("/api/me/onboarding", json={"questionnaire": {
            "version": 2, "role": "developer", "use_case": ["secret" * 100]}})
        self.assertEqual(bad.status_code, 400, bad.text)
        other = Workspace(name="Foreign", slug="foreign", created_by="bob")
        self.db.add(other)
        self.db.commit()
        response = client.post("/api/me/onboarding/complete", json={"workspace_id": other.id})
        self.assertIn(response.status_code, (403, 404), response.text)
        self.assertIsNone(client.get("/api/auth/me").json()["user"]["onboarded_at"])

    def test_mika_opening_is_private_workspace_scoped_and_idempotent(self):
        workspace_id = self.db.query(Workspace).filter_by(slug="default").one().id
        runtime = RuntimeRegistry(machine_id="mika-machine", cli="dsh", owner_id="alice",
                                  models_json='["gpt-5"]', capabilities_json='["task_execute_v1"]')
        self.db.add(runtime)
        self.db.commit()
        alice = self.client("alice")
        bob = self.client("bob")
        payload = {"workspace_id": workspace_id, "runtime_id": runtime.id, "language": "zh"}
        with patch("services.runtime_registry.chat_execution_ready", return_value=True):
            first = alice.post("/api/me/onboarding/mika", json=payload)
            self.assertEqual(first.status_code, 200, first.text)
            self.assertTrue(first.json()["started"])
            repeated = alice.post("/api/me/onboarding/mika", json=payload)
            self.assertEqual(repeated.status_code, 200, repeated.text)
            self.assertFalse(repeated.json()["started"])
            self.assertEqual(first.json()["conversation_id"], repeated.json()["conversation_id"])
            other_member = bob.post("/api/me/onboarding/mika", json={**payload, "runtime_id": 0})
            self.assertEqual(other_member.status_code, 200, other_member.text)
            self.assertNotEqual(first.json()["conversation_id"], other_member.json()["conversation_id"])
        agent_id = first.json()["agent_id"]
        mika = self.db.query(Agent).filter_by(id=agent_id).one()
        self.assertEqual((mika.runtime, mika.model_provider, mika.model_name),
                         ("dsh", "cli", ""))
        self.assertEqual(other_member.json()["agent_id"], agent_id)
        self.assertEqual(self.db.query(Agent).filter_by(workspace_id=workspace_id, system_key="mika").count(), 1)
        self.assertEqual(self.db.query(ChatRun).count(), 0)
        self.assertEqual(alice.delete(f"/api/agents/{agent_id}").status_code, 409)
        transcript = alice.get(f"/api/chat/{first.json()['conversation_id']}/messages")
        self.assertEqual(transcript.status_code, 200, transcript.text)
        self.assertEqual(len(transcript.json()), 1)
        self.assertIn("Mika", transcript.json()[0]["content"])
        self.assertEqual(bob.get(f"/api/chat/{first.json()['conversation_id']}/messages").status_code, 404)
        self.assertEqual(bob.post("/api/chat/conversations", json={"agent_id": agent_id}).status_code, 200)
        foreign = Workspace(name="Foreign", slug="foreign-mika", created_by="alice")
        self.db.add(foreign)
        self.db.flush()
        self.db.add(WorkspaceMember(workspace_id=foreign.id, user_id="alice", role="owner"))
        self.db.commit()
        self.assertEqual(alice.post("/api/chat/conversations", json={"agent_id": agent_id},
                                    headers={"X-Workspace-ID": str(foreign.id)}).status_code, 404)
        self.db.query(WorkspaceMember).filter_by(workspace_id=workspace_id, user_id="bob").delete()
        self.db.commit()
        self.assertEqual(bob.get(f"/api/agents/{agent_id}").status_code, 404)
        self.assertEqual(bob.post("/api/chat/conversations", json={"agent_id": agent_id}).status_code, 404)

    def test_two_members_racing_first_open_share_one_mika(self):
        workspace_id = self.db.query(Workspace).filter_by(slug="default").one().id
        runtime = RuntimeRegistry(machine_id="mika-race", cli="dsh", owner_id="alice",
                                  models_json='["gpt-5"]', capabilities_json='["task_execute_v1"]')
        self.db.add(runtime)
        self.db.commit()
        clients = (self.client("alice"), self.client("bob"))
        # Give both callers a valid runtime selection: either member may win the workspace lock.
        second_runtime = RuntimeRegistry(machine_id="mika-race-bob", cli="dsh", owner_id="bob",
                                         models_json='["gpt-5"]', capabilities_json='["task_execute_v1"]')
        self.db.add(second_runtime)
        self.db.commit()
        runtime_ids = (runtime.id, second_runtime.id)
        def open_with_own_runtime(index):
            return clients[index].post("/api/me/onboarding/mika", json={
                "workspace_id": workspace_id,
                "runtime_id": runtime_ids[index],
                "language": "zh",
            })
        with patch("services.runtime_registry.chat_execution_ready", return_value=True), ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(open_with_own_runtime, (0, 1)))
        self.assertEqual([response.status_code for response in results], [200, 200], [response.text for response in results])
        self.assertEqual(results[0].json()["agent_id"], results[1].json()["agent_id"])
        self.assertNotEqual(results[0].json()["conversation_id"], results[1].json()["conversation_id"])
        self.assertEqual(self.db.query(Agent).filter_by(workspace_id=workspace_id, system_key="mika").count(), 1)

    def test_mika_owner_can_rebind_legacy_runtime_to_dsh_default_model(self):
        workspace_id = self.db.query(Workspace).filter_by(slug="default").one().id
        old_runtime = RuntimeRegistry(machine_id="mika-old", cli="dsh", owner_id="alice")
        target_runtime = RuntimeRegistry(machine_id="mika-dsh", cli="dsh", owner_id="alice")
        bob_runtime = RuntimeRegistry(machine_id="mika-bob", cli="dsh", owner_id="bob")
        self.db.add_all((old_runtime, target_runtime, bob_runtime))
        self.db.flush()
        agent = Agent(owner_id="alice", workspace_id=workspace_id, system_key="mika",
                      name="Mika", description="工作区协作助手", runtime="dsh",
                      runtime_registry_id=old_runtime.id, model_provider="cli",
                      model_name="legacy-model", api_key_encrypted="", visibility="private")
        self.db.add(agent)
        self.db.commit()
        client = self.client("alice")
        with patch("services.runtime_registry.chat_execution_ready", return_value=True):
            status = client.get(f"/api/me/onboarding/mika?workspace_id={workspace_id}")
            self.assertFalse(status.json()["available"])
            self.assertTrue(status.json()["needs_configuration"])
            bob = self.client("bob")
            bob_status = bob.get(f"/api/me/onboarding/mika?workspace_id={workspace_id}")
            self.assertFalse(bob_status.json()["can_configure"])
            denied = bob.post("/api/me/onboarding/mika", json={
                "workspace_id": workspace_id, "runtime_id": bob_runtime.id})
            self.assertEqual(denied.status_code, 403, denied.text)
            opened = client.post("/api/me/onboarding/mika", json={
                "workspace_id": workspace_id, "runtime_id": target_runtime.id})
        self.assertEqual(opened.status_code, 200, opened.text)
        self.db.refresh(agent)
        self.assertEqual((agent.runtime, agent.model_name, agent.runtime_registry_id),
                         ("dsh", "", target_runtime.id))

    def test_member_first_real_turn_uses_dsh_default_model_and_hidden_kickoff(self):
        workspace_id = self.db.query(Workspace).filter_by(slug="default").one().id
        runtime = RuntimeRegistry(machine_id="mika-local", cli="dsh", owner_id="alice",
                                  capabilities_json='["task_execute_v1"]')
        self.db.add(runtime)
        self.db.commit()
        fixture = Path(self.tmp.name) / "mika_cli.py"
        fixture.write_text(
            "import json, sys\nprompt = sys.argv[-1]\n"
            "text = 'MIKA_FIRST_TURN_OK' if 'opening_already_sent' in prompt and '研发任务' in prompt else 'MISSING_KICKOFF'\n"
            "print(text)\n"
        )
        alice = self.client("alice")
        bob = self.client("bob")
        with patch("services.runtime_registry.chat_execution_ready", return_value=True):
            opened = alice.post("/api/me/onboarding/mika", json={
                "workspace_id": workspace_id, "runtime_id": runtime.id})
            self.assertEqual(opened.status_code, 200, opened.text)
            member_opened = bob.post("/api/me/onboarding/mika", json={
                "workspace_id": workspace_id, "runtime_id": 0})
            self.assertEqual(member_opened.status_code, 200, member_opened.text)
        agent_id = opened.json()["agent_id"]
        mika = self.db.query(Agent).filter_by(id=agent_id).one()
        self.assertEqual((mika.runtime, mika.model_name), ("dsh", ""))
        conversation_id = member_opened.json()["conversation_id"]
        with patch("services.runtime_registry.chat_execution_ready", return_value=True), patch.object(config, "RUNTIME_EXEC_ENABLED", True), patch.dict(
            config.RUNTIME_CMD_TEMPLATES, {"dsh": f"{sys.executable} {fixture} {{prompt}}"}
        ):
            sent = bob.post(f"/api/agents/{agent_id}/chat", json={
                "conversation_id": conversation_id, "content": "请帮我梳理研发任务", "async": True})
            self.assertEqual(sent.status_code, 200, sent.text)
            self.assertTrue(consume_one_queued_chat(session_factory=self.Session))
        transcript = bob.get(f"/api/chat/{conversation_id}/messages")
        self.assertEqual(transcript.status_code, 200, transcript.text)
        self.assertEqual([row["role"] for row in transcript.json()], ["agent", "user", "agent"])
        self.assertIn("MIKA_FIRST_TURN_OK", transcript.json()[-1]["content"])
        with patch("services.runtime_registry.chat_execution_ready", return_value=True), patch.object(
            config, "RUNTIME_EXEC_ENABLED", True
        ), patch.dict(config.RUNTIME_CMD_TEMPLATES, {"dsh": f"{sys.executable} {fixture} {{prompt}}"}):
            second = bob.post(f"/api/agents/{agent_id}/chat", json={
                "conversation_id": conversation_id, "content": "撤权后不得执行", "async": True})
            self.assertEqual(second.status_code, 200, second.text)
            with patch("services.runtime_registry.chat_execution_ready", return_value=False):
                self.assertFalse(consume_one_queued_chat(session_factory=self.Session))
            self.assertEqual(self.db.query(ChatRun).order_by(ChatRun.id.desc()).first().status, "queued")
            self.db.query(WorkspaceMember).filter_by(workspace_id=workspace_id, user_id="bob").delete()
            self.db.commit()
            self.assertTrue(consume_one_queued_chat(session_factory=self.Session))
        latest = self.db.query(ChatRun).order_by(ChatRun.id.desc()).first()
        self.assertEqual(latest.status, "failed")

    def test_mika_runtime_binding_rejects_other_machine_even_when_runtime_is_online(self):
        daemon_dir = Path(self.tmp.name) / ".agentflow"
        daemon_dir.mkdir()
        (daemon_dir / "daemon.json").write_text('{"machine_id":"this-host"}')
        remote = RuntimeRegistry(machine_id="other-host", cli="dsh", owner_id="alice")
        local = RuntimeRegistry(machine_id="this-host", cli="dsh", owner_id="alice")
        hermes = RuntimeRegistry(machine_id="this-host", cli="hermes", owner_id="alice")
        self.db.add_all((remote, local, hermes))
        self.db.commit()
        with patch("services.runtime_registry.Path.home", return_value=Path(self.tmp.name)), \
             patch("services.runtime_registry._task_execution_ready", return_value=True), \
             patch("services.runtime_exec.enabled", return_value=True):
            self.assertFalse(runtime_registry.chat_execution_ready(self.db, remote))
            self.assertTrue(runtime_registry.chat_execution_ready(self.db, local))
            client = self.client("alice")
            workspace_id = self.db.query(Workspace).filter_by(slug="default").one().id
            denied = client.post("/api/me/onboarding/mika", json={
                "workspace_id": workspace_id, "runtime_id": remote.id})
            self.assertEqual(denied.status_code, 409, denied.text)
            wrong_cli = client.post("/api/me/onboarding/mika", json={
                "workspace_id": workspace_id, "runtime_id": hermes.id})
            self.assertEqual(wrong_cli.status_code, 409, wrong_cli.text)
            accepted = client.post("/api/me/onboarding/mika", json={
                "workspace_id": workspace_id, "runtime_id": local.id})
            self.assertEqual(accepted.status_code, 200, accepted.text)
            agent = Agent(system_key="mika", runtime="dsh", model_name="",
                          runtime_registry_id=remote.id)
            self.assertTrue(runtime_is_offline(self.db, agent))
            agent.runtime_registry_id = local.id
            self.assertFalse(runtime_is_offline(self.db, agent))


if __name__ == "__main__":
    unittest.main()
