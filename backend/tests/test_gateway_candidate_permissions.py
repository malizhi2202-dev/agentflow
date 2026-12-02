import os
import sys
import unittest

from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models import Base
from models.agent import Agent
from models.domain import Domain
from routes.gateway_api import _callable_agents
from tests._mysql_harness import reset_mysql_test_engine


class GatewayCandidatePermissionTests(unittest.TestCase):
    def setUp(self):
        self.engine = reset_mysql_test_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.private_domain = Domain(name="alice private", owner_id="alice")
        self.public_domain = Domain(name="bob private", owner_id="bob")
        self.db.add_all([self.private_domain, self.public_domain])
        self.db.flush()
        self.db.add_all([
            self._agent("alice", "alice-private", self.private_domain.id, "private", "running"),
            self._agent("bob", "bob-private", self.public_domain.id, "private", "running"),
            self._agent("bob", "bob-public", self.public_domain.id, "public", "running"),
            self._agent("bob", "bob-archived-public", self.public_domain.id, "public", "archived"),
        ])
        self.db.commit()

    def tearDown(self):
        self.db.close()

    @staticmethod
    def _agent(owner, name, domain_id, visibility, status):
        return Agent(owner_id=owner, name=name, description="", runtime="dsh",
                     model_provider="cli", model_name="", model_config_json={
                         "capabilities": ["review"], "current_load": 0, "max_concurrency": 5,
                     }, api_key_encrypted="", domain_id=domain_id, visibility=visibility,
                     status=status)

    def test_gateway_candidates_include_public_callable_but_exclude_private_and_archived(self):
        names = {agent.name for agent in _callable_agents(self.db, {"id": "alice", "role": "member"})}
        self.assertEqual(names, {"alice-private", "bob-public"})

    def test_admin_does_not_bypass_private_agent_invocation_acl(self):
        names = {agent.name for agent in _callable_agents(self.db, {"id": "root", "role": "admin"})}
        self.assertEqual(names, {"bob-public"})


if __name__ == "__main__":
    unittest.main()
