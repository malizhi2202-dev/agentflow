import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

import httpx
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ENCRYPTION_KEY", "test-key-for-ci-32bytes!!")

from models import Base
from models.decision import DecisionModel
from services.encryption_service import encrypt
from services import decision_inference as inference
from tests._mysql_harness import reset_mysql_test_engine


class SimpleTaskDecisionTests(unittest.TestCase):
    def setUp(self):
        self.engine = reset_mysql_test_engine()
        self.db = sessionmaker(bind=self.engine)()
        self.tmp = tempfile.TemporaryDirectory()
        self.specs_patch = patch("services.decision_inference.config.get_specs_dir",
                                 return_value=self.tmp.name)
        self.specs_patch.start()
        self.model = DecisionModel(owner_id="alice", domain_id=3, name="tiny-q4",
                                   track="local", base_url="http://model.test/v1",
                                   api_key_encrypted=encrypt("model-secret"),
                                   health="healthy", bindings=["simple_task"], enabled=True)
        self.db.add(self.model)
        self.db.commit()
        self.db.refresh(self.model)

    def tearDown(self):
        self.specs_patch.stop()
        self.db.close()
        self.tmp.cleanup()

    def _client_factory(self, handler):
        return lambda **kwargs: httpx.Client(transport=httpx.MockTransport(handler), **kwargs)

    def _response(self, content):
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(content)}}]})

    def test_only_explicit_whitelisted_single_sentence_requests_are_eligible(self):
        request = inference.parse_simple_task("润色：这是一句需要修改的话。")
        self.assertEqual(request.task_type, "polish")
        self.assertEqual(request.text, "这是一句需要修改的话。")
        self.assertIsNone(inference.parse_simple_task("请帮我创建一个项目并安排任务"))
        self.assertIsNone(inference.parse_simple_task("润色：第一句。第二句。"))
        self.assertIsNone(inference.parse_simple_task("润色：" + "字" * 501))

    def test_file_creation_requires_a_plain_filename_and_bounded_brief(self):
        request = inference.parse_simple_task("建文件：说明.md\n需求：写一份项目说明")
        self.assertEqual(request.task_type, "create_file")
        self.assertEqual(request.filename, "说明.md")
        self.assertEqual(request.text, "写一份项目说明")
        self.assertIsNone(inference.parse_simple_task("建文件：../secret.txt\n需求：读取密钥"))
        self.assertIsNone(inference.parse_simple_task("建文件：/tmp/x.txt\n需求：任意路径"))

    def test_project_file_creation_requires_explicit_project_id_and_safe_relative_path(self):
        request = inference.parse_simple_task("创建文件到项目 42：docs/说明.md\n需求：写一份说明")
        self.assertEqual(request.project_id, 42)
        self.assertEqual(request.filename, "docs/说明.md")
        self.assertIsNone(inference.parse_simple_task(
            "创建文件到项目 42：../secret.md\n需求：写说明"))

    def test_small_model_returns_a_downloadable_file_artifact(self):
        request = inference.parse_simple_task("建文件：说明.md\n需求：写一份项目说明")
        result = inference.execute_simple_task(
            self.db, owner_id="alice", domain_id=3, request=request,
            client_factory=self._client_factory(lambda _request: self._response({
                "content": "# 项目说明\n\n这是内容。",
            })),
        )
        self.assertEqual(result.filename, "说明.md")
        self.assertEqual(result.artifact_content, "# 项目说明\n\n这是内容。")
        self.assertEqual(result.text, "文件已生成：说明.md")

    def test_file_output_schema_rejects_extra_fields_and_binary_content(self):
        request = inference.parse_simple_task("建文件：说明.md\n需求：写一份项目说明")
        result = inference.execute_simple_task(
            self.db, owner_id="alice", domain_id=3, request=request,
            client_factory=self._client_factory(lambda _request: self._response({
                "content": "\x00bad", "path": "/tmp/x",
            })),
        )
        self.assertTrue(result.fallback_required)
        self.assertIsNone(result.artifact_content)

    def test_file_output_rejects_invalid_utf8_surrogates(self):
        request = inference.parse_simple_task("建文件：说明.md\n需求：写一份项目说明")
        result = inference.execute_simple_task(
            self.db, owner_id="alice", domain_id=3, request=request,
            client_factory=self._client_factory(lambda _request: self._response({
                "content": "bad\ud800",
            })),
        )
        self.assertTrue(result.fallback_required)
        self.assertIsNone(result.artifact_content)

    def test_unbound_simple_task_model_makes_zero_calls(self):
        self.model.bindings = ["route"]
        self.db.commit()
        request = inference.parse_simple_task("改写：请尽快回复我。")
        with patch.object(inference.httpx, "Client") as client:
            result = inference.execute_simple_task(
                self.db, owner_id="alice", domain_id=3, request=request)
        self.assertIsNone(result)
        client.assert_not_called()

    def test_execution_rechecks_sentence_boundary_on_server(self):
        request = inference.SimpleTaskRequest(task_type="polish", text="第一句。\n第二句。")
        with patch.object(inference.httpx, "Client") as client:
            result = inference.execute_simple_task(
                self.db, owner_id="alice", domain_id=3, request=request)
        self.assertIsNone(result)
        client.assert_not_called()

    def test_valid_simple_task_response_is_schema_checked_and_audited(self):
        request = inference.parse_simple_task("润色：请尽快回复我。")
        captured = {}

        def handler(http_request):
            captured["payload"] = json.loads(http_request.content)
            self.assertEqual(http_request.headers["authorization"], "Bearer model-secret")
            return self._response({"text": "烦请尽快回复我。"})

        result = inference.execute_simple_task(
            self.db, owner_id="alice", domain_id=3, request=request,
            client_factory=self._client_factory(handler))
        self.assertEqual(result.text, "烦请尽快回复我。")
        self.assertEqual(result.task_type, "polish")
        self.assertEqual(captured["payload"]["temperature"], 0)
        with open(os.path.join(self.tmp.name, ".decision-models", "runtime.jsonl"),
                  encoding="utf-8") as stream:
            event = json.loads(stream.readline())
        self.assertEqual(event["binding"], "simple_task")
        self.assertEqual(event["outcome"], "selected")
        self.assertNotIn("请尽快回复我", json.dumps(event))
        self.assertNotIn("model-secret", json.dumps(event))

    def test_invalid_output_requests_big_runtime_fallback(self):
        request = inference.parse_simple_task("润色：请尽快回复我。")
        result = inference.execute_simple_task(
            self.db, owner_id="alice", domain_id=3, request=request,
            client_factory=self._client_factory(lambda _request: self._response({"text": " ", "tool": "x"})),
        )
        self.assertIsNone(result.text)
        self.assertTrue(result.fallback_required)
        self.assertEqual(self.model.fallback, 1)


if __name__ == "__main__":
    unittest.main()
