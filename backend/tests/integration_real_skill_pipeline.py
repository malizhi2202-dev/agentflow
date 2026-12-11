"""Opt-in real Codex integration; run only through isolated MySQL runner."""
import json
import sys
import unittest
from unittest.mock import patch
from sqlalchemy.orm import sessionmaker
from models import Base
from models.user import AppUser
from models.workspace import Workspace, WorkspaceMember
from models.project import Project
from models.agent import Agent
from models.agent_tool import AgentTool
from models.memory_space import MemorySpace, MemorySpaceDocument, MemorySpaceDocumentChunk
from models.skill_draft import SkillDraft
from models.metrics import SessionMetric
from services.public_skill_pipeline import run_once, confirm, publish, FIELDS
from services.agent_execution_context import skill_context
from tests._mysql_harness import disposable_mysql_database
import config

DOCUMENT = '''Web 服务请求失败的通用排障流程。适用于开发或测试环境中的 HTTP 接口超时、连接失败以及异常响应。输入应包括失败请求的时间、请求路径、预期结果、实际状态码和经过脱敏的错误信息。输出是可复现的问题描述、证据链、根因假设和修复后的验证结果。
首先记录最小复现步骤，区分客户端输入错误与服务端异常。确认使用的环境、接口地址、请求方法与必要参数。不要把密钥、令牌、用户隐私或完整生产请求记录到排障文档中。
其次检查服务是否启动，并查看健康检查接口。连接被拒绝时，核对监听端口和进程状态；超时时，检查网络连通性与代理配置。健康检查通过并不证明业务请求一定正确，应继续执行原始最小请求。
随后根据请求时间或请求标识关联服务日志。优先查找最早出现的异常及其调用位置，避免把后续级联错误当成根因。对于数据库错误，应检查连接配置与迁移状态；对于参数校验错误，应对照接口定义检查字段类型和必填条件。每次只改变一个相关因素，并保留修改前后的结果。
完成修复后重复原始失败请求，再执行相邻正常场景，确认既解决故障又没有破坏原行为。记录实际观察结果，无法确认的猜测应明确标注。若缺少服务访问权、必要日志或安全测试环境，应停止操作并请求具备权限的人员协助。本流程不授权修改生产系统，也不保证单凭状态码就能定位根因。'''

class RealSkillPipeline(unittest.TestCase):
    def test_real_codex_public_document(self):
        with disposable_mysql_database() as engine:
            Base.metadata.create_all(engine)
            factory=sessionmaker(bind=engine)
            with factory() as db:
                db.add(Workspace(id=1,name='isolated integration',slug='isolated-real-skill',created_by='fixture-owner'))
                db.add(AppUser(id='fixture-owner',active=True))
                db.flush()
                db.add(WorkspaceMember(workspace_id=1,user_id='fixture-owner'))
                project=Project(owner_id='fixture-owner',workspace_id=1,name='Public troubleshooting fixture')
                db.add(project);db.flush()
                space=MemorySpace(project_id=project.id,owner_id='fixture-owner',name='Public fixture',visibility='public')
                db.add(space);db.flush()
                doc=MemorySpaceDocument(memory_space_id=space.id,owner_id='fixture-owner',name='HTTP troubleshooting',filename='guide.txt',extension='txt',file_path='uploads/test-fixture.txt',size_bytes=len(DOCUMENT.encode()),status='indexed')
                db.add(doc);db.flush()
                db.add(MemorySpaceDocumentChunk(document_id=doc.id,memory_space_id=space.id,chunk_index=0,content=DOCUMENT))
                agent=Agent(owner_id='fixture-owner',name='Fixture consumer',runtime='custom',description='',system_prompt='Use mounted skills.',role_def='Answer',sop='Verify',model_provider='openai',model_name='fixture',api_key_encrypted='fixture-not-secret')
                db.add(agent);db.commit()
                with patch.multiple(config,RSI_EXTRACTOR_PROVIDER='cli',RSI_EXTRACTOR_RUNTIME='codex',RSI_EXTRACTOR_MODEL='',RSI_EXTRACTOR_TIMEOUT_SECONDS=90,RSI_EXTRACTOR_MAX_CALLS_PER_DAY=40), patch('database.SessionLocal',factory):
                    def diagnostic(frame,event,arg):
                        if event == 'exception' and frame.f_code.co_filename.endswith('public_skill_pipeline.py'):
                            print('PIPELINE_EXCEPTION_TYPE',arg[0].__name__)
                        return diagnostic
                    sys.settrace(diagnostic)
                    try: counts=run_once(db,max_sources=1,generator=None)
                    finally: sys.settrace(None)
                db.commit()
                metrics=db.query(SessionMetric).all()
                print('MODEL_RECEIPTS',json.dumps([{k:getattr(m,k) for k in ('status','total_tokens','prompt_tokens','completion_tokens','duration_ms','usage_source')} for m in metrics]))
                self.assertEqual(counts['generated'],1,counts)
                self.assertEqual(len(metrics),1,'Exactly one real model call')
                row=db.query(SkillDraft).one()
                self.assertTrue(all(row.content.get(k,'').strip() for k in FIELDS))
                print('MODEL_SCHEMA',json.dumps({k:len(row.content[k]) for k in FIELDS}))
                confirm(db,row,{'id':'fixture-owner'},row.content)
                tool=publish(db,row.id,{'id':'fixture-admin','role':'admin'})
                db.add(AgentTool(agent_id=agent.id,tool_id=tool.id,enabled=True));db.commit()
                manifest=[]
                context=skill_context(db,agent.id,'fixture-owner',source_manifest=manifest)
                self.assertIn(tool.name,context)
                catalog=json.loads(context[context.index('['):])
                self.assertEqual(catalog[0]['instructions'],tool.content_md)
                self.assertEqual(manifest[0]['source_id'],tool.id)
                print('CONSUMPTION',json.dumps({'tool_id':tool.id,'agent_id':agent.id,'instructions_chars':len(catalog[0]['instructions']),'manifest':manifest},ensure_ascii=False))

if __name__ == '__main__': unittest.main()




