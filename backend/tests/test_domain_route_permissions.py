import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from models import Base
from models.agent import Agent
from models.domain import Domain
from routes.domain_api import route_in_domain
from tests._mysql_harness import reset_mysql_test_engine


class DomainRoutePermissionTests(unittest.TestCase):
    def setUp(self):
        self.engine = reset_mysql_test_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.domain = Domain(name="private domain", owner_id="alice")
        self.db.add(self.domain)
        self.db.flush()
        self.agent = Agent(owner_id="alice", name="private agent", description="", runtime="dsh",
                           model_provider="cli", model_name="", model_config_json={
                               "capabilities": ["review"], "current_load": 0, "max_concurrency": 5,
                           }, api_key_encrypted="", domain_id=self.domain.id, visibility="private",
                           status="running")
        self.db.add(self.agent)
        self.db.commit()

    def tearDown(self):
        self.db.close()

    @staticmethod
    def _request(user):
        return SimpleNamespace(state=SimpleNamespace(user=user))

    def test_admin_domain_visibility_does_not_grant_private_agent_invocation(self):
        result = route_in_domain(self.domain.id, {"capability": "review"},
                                 self._request({"id": "root", "role": "admin"}), self.db)
        self.assertEqual(result["status"], "queued")
        self.assertEqual(result["detail"], "该域没有 Agent")

    def test_domain_owner_uses_own_decision_model_scope(self):
        with patch("routes.domain_api.route_to_agent", return_value={"status": "queued", "position": 0}) as route:
            route_in_domain(self.domain.id, {"capability": "review"},
                            self._request({"id": "alice", "role": "member"}), self.db)
        self.assertEqual(route.call_args.kwargs["owner_id"], "alice")
        self.assertEqual(route.call_args.kwargs["domain_id"], self.domain.id)


if __name__ == "__main__":
    unittest.main()
