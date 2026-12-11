import importlib.util
import io
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch


class RuntimeReportedModelTests(unittest.TestCase):
    def test_app_server_retains_only_explicit_reported_model_metadata(self):
        path=Path(__file__).resolve().parents[2]/'scripts'/'runtime_executor.py'
        spec=importlib.util.spec_from_file_location('reported_model_executor',path)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        process=SimpleNamespace(stdin=io.BytesIO())
        with patch.object(module,'_spawn_runtime_process',return_value=process), \
             patch.object(module.CodexAppServer,'request',side_effect=[{},
                 {'thread':{'id':'thread'},'model':'actual-model','modelProvider':'reported-provider'}]):
            server=module.CodexAppServer('fixture','.',{},model_name='requested-model')
        self.assertEqual(server.reported_model,'actual-model')
        self.assertEqual(server.reported_provider,'reported-provider')
