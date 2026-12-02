"""Memory API callers cannot override an Agent's domain boundary."""
import unittest

from models.agent import Agent
from models.agent_memory import AgentMemory
from models.domain import Domain
from tests._auth_harness import AuthHarness


class TestAgentMemoryDomainOverride(AuthHarness, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.agent = Agent(owner_id="alice", name="domain-bound", runtime="custom",
                           model_provider="openai", model_name="gpt-4o", api_key_encrypted="")
        self.active = Domain(name="active-domain", owner_id="alice")
        self.other = Domain(name="other-domain", owner_id="alice")
        self.db.add_all([self.agent, self.active, self.other])
        self.db.flush()
        self.agent.domain_id = self.active.id
        self.db.add(AgentMemory(
            agent_id=self.agent.id, owner_id="alice", domain_id=self.other.id,
            key="other-domain-secret", value="DOMAIN_OVERRIDE_CANARY_2741", memory_type="fact",
        ))
        self.db.add(AgentMemory(
            agent_id=self.agent.id, owner_id="alice", domain_id=self.active.id,
            key="active-domain-memory", value="ACTIVE_DOMAIN_CANARY_2742", memory_type="fact",
        ))
        self.db.commit()

    def test_list_and_search_cannot_select_a_different_domain(self):
        client = self.client("alice")
        listed = client.get(f"/api/agents/{self.agent.id}/memory", params={"domain_id": self.other.id})
        searched = client.post(f"/api/agents/{self.agent.id}/memory/search", json={
            "query": "DOMAIN_OVERRIDE_CANARY_2741", "domain_id": self.other.id,
        })
        self.assertIn(listed.status_code, (400, 422), listed.text)
        self.assertIn(searched.status_code, (400, 422), searched.text)
        self.assertNotIn("DOMAIN_OVERRIDE_CANARY_2741", listed.text + searched.text)
        allowed = client.get(f"/api/agents/{self.agent.id}/memory", params={"domain_id": self.active.id})
        self.assertEqual(allowed.status_code, 200, allowed.text)
        self.assertEqual([row["key"] for row in allowed.json()], ["active-domain-memory"])

    def test_write_cannot_assign_memory_to_a_different_domain(self):
        response = self.client("alice").post(f"/api/agents/{self.agent.id}/memory", json={
            "key": "injected-domain", "value": "must be rejected", "domain_id": self.other.id,
        })
        self.assertIn(response.status_code, (400, 422), response.text)
        self.assertIsNone(self.db.query(AgentMemory).filter_by(key="injected-domain").one_or_none())

        accepted = self.client("alice").post(f"/api/agents/{self.agent.id}/memory", json={
            "key": "active-domain-write", "value": "belongs to agent domain", "domain_id": self.active.id,
        })
        self.assertEqual(accepted.status_code, 200, accepted.text)
        self.assertEqual(accepted.json()["memory"]["domain_id"], self.active.id)


if __name__ == "__main__":
    unittest.main()
