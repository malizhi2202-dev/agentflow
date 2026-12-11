"""Cross-platform subprocess catalog regression tests."""
import sys
import subprocess
import unittest
from unittest.mock import patch
from test_runtime_daemon import daemon

class PipeDiscoveryTests(unittest.TestCase):
    def test_codex_uses_pipe_without_socket_select(self):
        script = """import sys,json
for line in sys.stdin:
 r=json.loads(line)
 if 'id' in r:
  data={'data':[{'id':'fixture-model'}]} if r['method']=='model/list' else {}
  print(json.dumps({'id':r['id'],'result':data}),flush=True)
"""
        popen = subprocess.Popen
        children=[]
        def spawn(*args, **kwargs):
            child=popen([sys.executable,'-u','-c',script], **kwargs)
            children.append(child)
            return child
        with patch.object(daemon.subprocess,'Popen',side_effect=spawn):
            result=daemon._codex_app_server_models(['fixture'])
        self.assertEqual(result['status'],'completed',result)
        self.assertEqual(result['models'][0]['id'],'fixture-model')
        self.assertIsNotNone(children[0].poll())

    def test_failed_version_does_not_register_or_destroy_cache(self):
        state={'models_cache':{'copilot':{'models':['old-model']}}}
        with patch.object(daemon,'resolve',return_value=(['copilot'],'test')), \
             patch.object(daemon,'_run',return_value=('', 'CLI was not found')), \
             patch.object(daemon,'_save_state'), \
             patch.object(daemon,'_heartbeat_models',return_value=([],'')) as catalog:
            self.assertIsNone(daemon.probe_one('copilot',state,False))
        catalog.assert_not_called()
        self.assertEqual(state['models_cache']['copilot']['models'],['old-model'])


    def test_hermes_uses_same_cross_platform_reader(self):
        script = """import sys,json
for line in sys.stdin:
 r=json.loads(line)
 data={'models':{'availableModels':[{'modelId':'fixture-hermes'}]}} if r['method']=='session/new' else {}
 print(json.dumps({'id':r['id'],'result':data}),flush=True)
"""
        popen=subprocess.Popen
        children=[]
        def spawn(*args, **kwargs):
            child=popen([sys.executable,'-u','-c',script], **kwargs)
            children.append(child)
            return child
        with patch.object(daemon.subprocess,'Popen',side_effect=spawn):
            result=daemon._hermes_acp_models(['fixture'])
        self.assertEqual(result['status'],'completed',result)
        self.assertEqual(result['models'][0]['id'],'fixture-hermes')
        self.assertIsNotNone(children[0].poll())

    def test_pipe_reader_timeout_eof_and_cleanup(self):
        child=subprocess.Popen([sys.executable,'-u','-c',
                                'import time; time.sleep(30)'],stdout=subprocess.PIPE)
        reader=daemon._PipeReader(child.stdout)
        try:
            self.assertIsNone(reader.read(0.02))
            child.terminate()
            child.wait(timeout=3)
            self.assertEqual(reader.read(3),b'')
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=3)
            reader.close()
            child.stdout.close()
        self.assertFalse(reader.thread.is_alive())
