"""Real MySQL pagination must apply live source ACL before totals and slices."""
import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.test_l0_job import TestL0Job
from routes.rsi_api import router
from database import get_db
from models.rsi import Memory

class TestMemoryPagination(unittest.TestCase):
    setUp = TestL0Job.setUp
    tearDown = TestL0Job.tearDown

    def client(self, actor="alice", role="member"):
        app = FastAPI()
        @app.middleware("http")
        async def user(request, call_next):
            request.state.user = {"id": actor, "role": role, "workspace_id": 1}
            return await call_next(request)
        app.include_router(router)
        app.dependency_overrides[get_db] = lambda: self.db
        return TestClient(app)

    def test_live_source_acl_before_total_and_slice_and_legacy_shape(self):
        visible = []
        for i in range(105):
            row = Memory(owner_id="alice", cue=f"visible-{i}", lesson="safe", status="promoted", life_status="active")
            self.db.add(row)
            self.db.flush()
            visible.append(row.id)
        # Newer, public knowledge with revoked/missing provenance must not inflate
        # total or occupy the first page even though owner/visibility match.
        for i in range(4):
            self.db.add(Memory(owner_id="alice", visibility="public", cue="secret", source_ref="conversation:999999", status="promoted", life_status="active"))
        self.db.commit()
        with self.client() as client:
            page = client.get("/api/rsi/memories?limit=2&offset=1").json()
            self.assertEqual(page["total"], 105)
            self.assertEqual([r["id"] for r in page["memories"]], list(reversed(visible))[1:3])
            self.assertEqual((page["limit"], page["offset"]), (2, 1))
            self.assertEqual(client.get("/api/rsi/memories?limit=2&offset=999").json()["memories"], [])
            legacy = client.get("/api/rsi/memories").json()
            self.assertEqual(set(legacy), {"memories"})
            self.assertLessEqual(len(legacy["memories"]), 100)
            for query in ["offset=-1", "limit=0", "limit=101", "offset=bad"]:
                self.assertEqual(client.get("/api/rsi/memories?" + query).status_code, 422)

    def test_admin_does_not_disclose_other_owners_provenance(self):
        self.db.add(Memory(owner_id="bob", visibility="public", cue="shared", lesson="safe", source_ref="https://example.com/source", status="promoted", life_status="active"))
        self.db.commit()
        with self.client(role="admin") as client:
            row = client.get("/api/rsi/memories?limit=10").json()["memories"][0]
            self.assertEqual(row["cue"], "shared")
            for key in ["owner_id", "evidence", "source_ref", "source_run_id", "source_conversation_id", "source_seq", "status"]:
                self.assertNotIn(key, row)

    def test_lineage_direction_and_live_revocation(self):
        from models.memory_pipeline import MemoryLineage
        from models.conversation import Conversation
        conv = self.db.query(Conversation).first()
        parent = Memory(owner_id="alice", layer="L1", cue="parent", source_conversation_id=conv.id)
        child = Memory(owner_id="alice", layer="L2", cue="child")
        hidden = Memory(owner_id="bob", layer="L2", cue="hidden")
        self.db.add_all([parent, child, hidden])
        self.db.flush()
        self.db.add_all([MemoryLineage(parent_id=parent.id, child_id=child.id), MemoryLineage(parent_id=parent.id, child_id=hidden.id)])
        self.db.commit()
        with self.client() as client:
            base = "/api/rsi/memories/"
            out = client.get(base + str(parent.id) + "/lineage").json()
            self.assertEqual(out["upstream"], [])
            self.assertEqual([r["id"] for r in out["downstream"]], [child.id])
            upstream=client.get(base + str(child.id) + "/lineage").json()["upstream"][0]
            self.assertEqual(upstream["layer"], "L1")
            self.assertEqual(upstream['source_conversation_id'],conv.id)
            self.assertIn('source_run_id',upstream)
            conv.owner_id = "bob"
            self.db.commit()
            self.assertEqual(client.get(base + str(parent.id) + "/lineage").status_code, 404)
            self.assertEqual(client.get(base + str(child.id) + "/lineage").json()["upstream"], [])
            self.assertEqual(client.get(base + str(hidden.id) + "/lineage").status_code, 404)

del TestL0Job

