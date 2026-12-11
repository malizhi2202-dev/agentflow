import unittest
from services.public_skill_pipeline import validate_content
class ValidationTests(unittest.TestCase):
    def test_incomplete(self):
        with self.assertRaises(ValueError): validate_content({'name':'bad'})
    def test_complete(self):
        value = {k:'supported' for k in ('name','trigger','inputs','outputs','steps','limitations')}
        self.assertEqual(validate_content(value), value)

class SourcePolicyTests(unittest.TestCase):
    def test_private_and_derived_source_rejected(self):
        from types import SimpleNamespace as N
        from unittest.mock import Mock
        from models.memory_space import MemorySpaceDocument, MemorySpace
        from models.user import AppUser
        from services.public_skill_pipeline import source
        for visibility, path in [('private','upload/a.txt'),('public','project-source://1/file')]:
            db = Mock()
            doc = N(id=1,memory_space_id=2,owner_id='owner',status='indexed',file_path=path)
            space = N(owner_id='owner',visibility=visibility)
            db.get.side_effect = lambda model, key: {MemorySpaceDocument:doc,MemorySpace:space,AppUser:N(active=True)}[model]
            with self.assertRaises(ValueError): source(db,1,'owner')

    def test_generation_is_bounded_and_unconfigured_does_not_process(self):
        from unittest.mock import Mock, patch
        from services.public_skill_pipeline import run_once
        db = Mock()
        with patch('services.public_skill_pipeline.build_generator',return_value=None):
            self.assertEqual(run_once(db)['unconfigured'],1)
        db.add.assert_not_called()

    def test_publish_requires_admin(self):
        from unittest.mock import Mock
        from services.public_skill_pipeline import publish
        db = Mock()
        with self.assertRaises(ValueError): publish(db,1,{'id':'owner','role':'member'})
        db.add.assert_not_called()

class PersistenceTests(unittest.TestCase):
    def test_public_upload_lifecycle(self):
        from sqlalchemy.orm import Session
        from models import Base
        from models.user import AppUser
        from models.workspace import Workspace, WorkspaceMember
        from models.project import Project
        from models.memory_space import MemorySpace, MemorySpaceDocument, MemorySpaceDocumentChunk
        from models.skill_draft import SkillDraft
        from models.tool import Tool
        from tests._mysql_harness import disposable_mysql_database
        from services.public_skill_pipeline import run_once, confirm, publish
        with disposable_mysql_database() as engine:
            Base.metadata.create_all(engine)
            with Session(engine) as db:
                db.add(Workspace(id=1,name='test',slug='skill-test',created_by='owner'))
                db.add(AppUser(id='owner',active=True))
                db.flush()
                member=WorkspaceMember(workspace_id=1,user_id='owner')
                db.add(member); db.flush()
                project=Project(owner_id='owner',workspace_id=1,name='test')
                db.add(project); db.flush()
                space=MemorySpace(project_id=project.id,owner_id='owner',name='public',visibility='public')
                db.add(space); db.flush()
                doc=MemorySpaceDocument(memory_space_id=space.id,owner_id='owner',name='guide',filename='guide.txt',extension='txt',file_path='uploads/guide.txt',size_bytes=10,status='indexed')
                db.add(doc); db.flush()
                db.add(MemorySpaceDocumentChunk(document_id=doc.id,memory_space_id=space.id,chunk_index=0,content='Use the documented steps.'))
                db.commit()
                from services.public_skill_pipeline import source
                import datetime
                doc.updated_at=datetime.datetime(2026,12,9,1,2,3,123456)
                db.flush()
                before=source(db,doc.id,'owner')[2]
                db.expire(doc)
                self.assertEqual(before,source(db,doc.id,'owner')[2], 'MySQL timestamp precision must not alter content version')
                content={k:'supported' for k in ('name','trigger','inputs','outputs','steps','limitations')}
                self.assertEqual(run_once(db,generator=lambda text:content)['generated'],1)
                row=db.query(SkillDraft).one()
                self.assertEqual(row.attempts,1)
                confirm(db,row,{'id':'owner'},content)
                tool=publish(db,row.id,{'id':'admin','role':'admin'})
                self.assertEqual(tool.type,'skill')
                self.assertEqual(publish(db,row.id,{'id':'admin','role':'admin'}).id,tool.id)
                self.assertEqual(run_once(db,generator=lambda text:content)['generated'],0)
                self.assertEqual(db.query(Tool).count(),1)
                db.delete(member); db.flush()
                from services.public_skill_pipeline import source
                with self.assertRaises(ValueError): source(db,doc.id,'owner')
                db.add(WorkspaceMember(workspace_id=1,user_id='owner')); db.flush()
                space.visibility='private'; db.flush()
                with self.assertRaises(ValueError): publish(db,row.id,{'id':'admin','role':'admin'})
                space.visibility='public'
                doc.name='changed'; db.flush()
                self.assertEqual(run_once(db,generator=lambda text: (_ for _ in ()).throw(RuntimeError('fail')))['failed'],1)
                failed=db.query(SkillDraft).filter_by(status='failed').one()
                self.assertIsNotNone(failed.next_attempt_at)
                chunk=db.query(MemorySpaceDocumentChunk).filter_by(document_id=doc.id).one()
                chunk.content='a' * 9000; doc.name='long'; db.flush()
                self.assertEqual(run_once(db,max_sources=1,generator=lambda text:content)['generated'],0)
                longrow=db.query(SkillDraft).filter_by(status='pending').one()
                self.assertEqual(longrow.next_offset,6000)
                with self.assertRaises(ValueError): confirm(db,longrow,{'id':'owner'},content)
                self.assertEqual(run_once(db,max_sources=1,generator=lambda text:content)['generated'],1)
                self.assertEqual(longrow.next_offset,9000)
                self.assertEqual(run_once(db,generator=lambda text:content)['generated'],0)
                doc.name='quota'; chunk.content='budget source'; db.flush()
                from services.l0_llm_extractor import BudgetExhausted, next_budget_window
                def quota(_): raise BudgetExhausted()
                deferred=run_once(db,generator=quota)
                self.assertEqual(deferred['failed'],0)
                self.assertEqual(deferred['deferred'],1)
                budget_row=db.query(SkillDraft).filter_by(status='pending').one()
                self.assertEqual(budget_row.next_offset,0)
                self.assertEqual(budget_row.next_attempt_at,next_budget_window())






