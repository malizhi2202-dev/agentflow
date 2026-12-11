import unittest
from unittest.mock import patch
from tests._auth_harness import AuthHarness
from models.project import Project
from models.metrics import SessionMetric
from services import local_project_runtime


class ProjectInferenceTelemetryTests(AuthHarness,unittest.TestCase):
    users=[('root','admin')]
    def test_project_model_configuration_is_forwarded_and_labelled_requested(self):
        import os
        project=Project(owner_id='root',workspace_id=1,name='configured inference',visibility='private')
        self.db.add(project);self.db.commit()
        local_project_runtime._hosts[project.id]={'token':'project-only','services':{}}
        self.addCleanup(local_project_runtime._hosts.pop,project.id,None)
        output='\n'.join(('{"type":"item.completed","item":{"type":"agent_message","text":"answer"}}',
            '{"type":"turn.completed","usage":{"input_tokens":2,"output_tokens":1}}'))
        with patch.dict(os.environ,{f'AF_PROJECT_INFERENCE_MODEL_{project.id}':'configured-model'}), \
                patch('services.cli_provider.CliProvider._run',return_value=(0,output,'')) as run, \
                patch('services.runtime_budget_adapter.probe',return_value=[]):
            response=self.client('root').post(f'/api/local-project-inference/{project.id}',
                headers={'Authorization':'Bearer project-only'},json={'prompt':'question'})
        self.assertEqual(response.status_code,200,response.text)
        argv=run.call_args.args[0]
        self.assertIn('--model',argv)
        self.assertEqual(argv[argv.index('--model')+1],'configured-model')
        self.assertIn('features.shell_tool=false',argv)
        self.assertIn('web_search="disabled"',argv)
        row=self.db.query(SessionMetric).filter_by(project_id=project.id,event_kind='model').one()
        self.assertEqual((row.model_name,row.model_source,row.total_tokens),('configured-model','requested',3))

    def test_project_capability_records_actual_usage_under_real_project_scope(self):
        project=Project(owner_id='root',workspace_id=1,name='inference',visibility='private')
        self.db.add(project);self.db.commit()
        local_project_runtime._hosts[project.id]={'token':'project-only','services':{}}
        self.addCleanup(local_project_runtime._hosts.pop,project.id,None)
        with patch('services.cli_provider.CliProvider.chat',return_value=('answer',
                {'model':'actual-model','prompt_tokens':2,'completion_tokens':1})):
            response=self.client('root').post(f'/api/local-project-inference/{project.id}',
                headers={'Authorization':'Bearer project-only'},json={'prompt':'question'})
        self.assertEqual(response.status_code,200,response.text)
        row=self.db.query(SessionMetric).filter_by(event_kind='model').one_or_none()
        self.assertIsNotNone(row)
        self.assertEqual((row.project_id,row.workspace_id,row.owner_id,row.total_tokens),
                         (project.id,1,'root',3))
        self.assertEqual(row.model_name,'actual-model')
