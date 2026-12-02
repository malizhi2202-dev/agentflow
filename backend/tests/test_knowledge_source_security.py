"""资料源配置只写不读，挂载管理必须验证目标Agent归属。"""
import os
import sys
import unittest
import json
import threading
from unittest.mock import patch
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from models.knowledge_source import KnowledgeSource
from models.agent_memory import AgentMemory
from models.agent import Agent
from tests._auth_harness import AuthHarness
from services.agent_execution_context import memory_knowledge_context
from routes.agent_knowledge_api import _process_document_async as process_document_async


class KnowledgeSourceSecurityTests(AuthHarness, unittest.TestCase):
    users = [('root', 'admin'), ('alice', 'member'), ('bob', 'member')]

    def setUp(self):
        super().setUp()
        for patcher in (
            patch('routes.agent_knowledge_api.UPLOAD_BASE_DIR', self.tmp.name),
            patch('routes.agent_knowledge_api._process_document_async'),
        ):
            patcher.start()
            self._patchers.append(patcher)
        self.alice = self.client('alice')
        self.bob = self.client('bob')
        result = self.alice.post('/api/agents', json={'name': '资料助手', 'runtime': 'hermes'})
        self.assertEqual(result.status_code, 200, result.text)
        self.agent_id = result.json()['id']
        self.url = f'/api/agents/{self.agent_id}/knowledge-sources'

    def test_custom_and_nested_credentials_never_returned(self):
        config = {'api_key': 'key-secret', 'workspace': 'workspace-secret',
                  'headers': {'Authorization': 'nested-secret'}, 'chunks': 3}
        created = self.alice.post(self.url, json={'name': '资料', 'url': 'https://example.invalid',
                                                 'config_json': config})
        self.assertEqual(created.status_code, 200, created.text)
        listed = self.alice.get(self.url)
        for result in (created, listed):
            for secret in ('key-secret', 'workspace-secret', 'nested-secret'):
                self.assertNotIn(secret, result.text)
        stored = self.db.query(KnowledgeSource).one()
        self.assertEqual(stored.config_json, config)
        self.assertEqual(stored.to_dict(mask_secrets=False)['config_json'], config)

    def test_only_source_owner_can_set_public_visibility_and_private_is_default(self):
        private = self.alice.post(self.url, json={
            'name': '私人资料', 'url': 'https://example.invalid/private',
        })
        self.assertEqual(private.status_code, 200, private.text)
        self.assertEqual(private.json()['source']['visibility'], 'private')

        public = self.alice.post(self.url, json={
            'name': '公开手册', 'url': 'https://example.invalid/public', 'visibility': 'public',
        })
        self.assertEqual(public.status_code, 200, public.text)
        source_id = public.json()['source']['id']
        self.assertEqual(public.json()['source']['visibility'], 'public')

        changed = self.bob.put(f'{self.url}/{source_id}', json={'visibility': 'private'})
        self.assertEqual(changed.status_code, 404, changed.text)
        self.assertEqual(self.db.get(KnowledgeSource, source_id).visibility, 'public')

        revoked = self.alice.put(f'{self.url}/{source_id}', json={'visibility': 'private'})
        self.assertEqual(revoked.status_code, 200, revoked.text)
        self.assertEqual(revoked.json()['source']['visibility'], 'private')

        invalid = self.alice.put(f'{self.url}/{source_id}', json={'visibility': 'workspace'})
        self.assertEqual(invalid.status_code, 400, invalid.text)

    def test_other_user_cannot_attach_sources_to_private_or_public_agent(self):
        for visibility in ('private', 'public'):
            changed = self.alice.put(f'/api/agents/{self.agent_id}', json={'visibility': visibility})
            self.assertEqual(changed.status_code, 200, changed.text)
            result = self.bob.post(self.url, json={'name': '注入', 'url': 'https://example.invalid'})
            self.assertEqual(result.status_code, 404, result.text)
        self.assertEqual(self.db.query(KnowledgeSource).count(), 0)

    def test_unknown_agent_cannot_receive_sources(self):
        result = self.alice.post('/api/agents/99999/knowledge-sources',
                                 json={'name': '悬空资料', 'url': 'https://example.invalid'})
        self.assertEqual(result.status_code, 404, result.text)
        self.assertEqual(self.db.query(KnowledgeSource).count(), 0)

    def test_other_user_cannot_upload_to_agent(self):
        result = self.bob.post(self.url + '/upload', files={'file': ('probe.md', b'private data')})
        self.assertEqual(result.status_code, 404, result.text)
        self.assertEqual(self.db.query(KnowledgeSource).count(), 0)

    def test_delete_source_removes_only_its_uploaded_file_and_document_chunks(self):
        from models.agent_memory import AgentMemory

        # The API's upload root is patched to this test's temp directory.
        upload_dir = os.path.join(self.tmp.name, str(self.agent_id))
        os.makedirs(upload_dir, exist_ok=True)
        source_path = os.path.join(upload_dir, "source.md")
        other_path = os.path.join(upload_dir, "other.md")
        with open(source_path, "wb") as stream:
            stream.write(b"source content")
        with open(other_path, "wb") as stream:
            stream.write(b"other source content")
        source = KnowledgeSource(
            agent_id=self.agent_id, owner_id="alice", name="待删除资料",
            source_type="local_file", url=f"file://{source_path}",
            config_json={"filename": "source.md"}, enabled=True,
            status="indexed", file_path=source_path,
        )
        other = KnowledgeSource(
            agent_id=self.agent_id, owner_id="alice", name="保留资料",
            source_type="local_file", url=f"file://{other_path}",
            config_json={"filename": "other.md"}, enabled=True,
            status="indexed", file_path=other_path,
        )
        self.db.add_all([source, other])
        self.db.flush()
        source_chunk = AgentMemory(
            agent_id=self.agent_id, owner_id="alice", key="source.md_chunk_0",
            value=json.dumps({"source_id": source.id, "text": "source content"}),
            memory_type="document",
        )
        other_chunk = AgentMemory(
            agent_id=self.agent_id, owner_id="alice", key="other.md_chunk_0",
            value=json.dumps({"source_id": other.id, "text": "other source content"}),
            memory_type="document",
        )
        self.db.add_all([source_chunk, other_chunk])
        self.db.commit()
        source_id, other_source_id = source.id, other.id
        source_chunk_id, other_chunk_id = source_chunk.id, other_chunk.id

        response = self.alice.delete(f"{self.url}/{source_id}")

        self.assertEqual(response.status_code, 200, response.text)
        self.db.expire_all()
        self.assertIsNone(self.db.get(KnowledgeSource, source_id))
        self.assertIsNone(self.db.get(AgentMemory, source_chunk_id))
        self.assertIsNotNone(self.db.get(KnowledgeSource, other_source_id))
        self.assertIsNotNone(self.db.get(AgentMemory, other_chunk_id))
        self.assertFalse(os.path.exists(source_path))
        self.assertTrue(os.path.exists(other_path))

    def test_delete_source_persists_failed_unlink_and_retries_safely(self):
        from models.agent_upload_cleanup import AgentUploadCleanup
        from services.agent_upload_cleanup import process_pending_cleanup

        upload_dir = os.path.join(self.tmp.name, str(self.agent_id))
        os.makedirs(upload_dir, exist_ok=True)
        file_path = os.path.join(upload_dir, "retry.md")
        with open(file_path, "wb") as stream:
            stream.write(b"retry me")
        source = KnowledgeSource(
            agent_id=self.agent_id, owner_id="alice", name="重试资料",
            source_type="local_file", url=f"file://{file_path}",
            config_json={"filename": "retry.md"}, enabled=True,
            status="indexed", file_path=file_path,
        )
        self.db.add(source)
        self.db.flush()
        self.db.add(AgentMemory(
            agent_id=self.agent_id, owner_id="alice", key="retry.md_chunk_0",
            value=json.dumps({"source_id": source.id, "text": "retry me"}),
            memory_type="document",
        ))
        self.db.commit()
        source_id = source.id

        with patch("services.agent_upload_cleanup.os.unlink",
                   side_effect=OSError("temporary disk error")):
            response = self.alice.delete(f"{self.url}/{source_id}")

        self.assertEqual(response.status_code, 200, response.text)
        self.db.expire_all()
        self.assertIsNone(self.db.get(KnowledgeSource, source_id))
        self.assertEqual(self.db.query(AgentMemory).filter(
            AgentMemory.agent_id == self.agent_id,
            AgentMemory.owner_id == "alice",
            AgentMemory.memory_type == "document",
        ).count(), 0)
        cleanup = self.db.query(AgentUploadCleanup).one()
        self.assertEqual(cleanup.agent_id, self.agent_id)
        self.assertEqual(cleanup.status, "pending")
        self.assertEqual(cleanup.attempts, 1)
        self.assertIn("temporary disk error", cleanup.last_error)
        self.assertTrue(os.path.exists(file_path))

        self.assertEqual(process_pending_cleanup(self.db), 1)
        self.assertFalse(os.path.exists(file_path))
        self.db.expire_all()
        self.assertEqual(self.db.query(AgentUploadCleanup).count(), 0)

    def test_agent_upload_cleanup_refuses_paths_from_another_agent(self):
        from models.agent_upload_cleanup import AgentUploadCleanup
        from services.agent_upload_cleanup import process_pending_cleanup

        other_dir = os.path.join(self.tmp.name, str(self.agent_id + 1000))
        os.makedirs(other_dir, exist_ok=True)
        file_path = os.path.join(other_dir, "keep.md")
        with open(file_path, "wb") as stream:
            stream.write(b"do not delete")
        cleanup = AgentUploadCleanup(agent_id=self.agent_id, file_path=file_path)
        self.db.add(cleanup)
        self.db.commit()

        self.assertEqual(process_pending_cleanup(self.db), 0)
        self.db.expire_all()
        queued = self.db.get(AgentUploadCleanup, cleanup.id)
        self.assertEqual(queued.attempts, 1)
        self.assertEqual(queued.status, "blocked")
        self.assertIn("outside its Agent directory", queued.last_error)
        self.assertTrue(os.path.exists(file_path))

    def test_agent_upload_cleanup_refuses_symlink_targets(self):
        from models.agent_upload_cleanup import AgentUploadCleanup
        from services.agent_upload_cleanup import process_pending_cleanup

        upload_dir = os.path.join(self.tmp.name, str(self.agent_id))
        external_file = os.path.join(self.tmp.name, "external.md")
        os.makedirs(upload_dir, exist_ok=True)
        with open(external_file, "wb") as stream:
            stream.write(b"external")
        symlink = os.path.join(upload_dir, "link.md")
        os.symlink(external_file, symlink)
        cleanup = AgentUploadCleanup(agent_id=self.agent_id, file_path=symlink)
        self.db.add(cleanup)
        self.db.commit()

        self.assertEqual(process_pending_cleanup(self.db), 0)
        self.db.expire_all()
        queued = self.db.get(AgentUploadCleanup, cleanup.id)
        self.assertEqual(queued.attempts, 1)
        self.assertEqual(queued.status, "blocked")
        self.assertIn("symlink", queued.last_error)
        self.assertTrue(os.path.islink(symlink))
        self.assertTrue(os.path.exists(external_file))

    def test_startup_recovery_requeues_interrupted_indexes_and_fails_missing_uploads(self):
        from routes.agent_knowledge_api import recover_interrupted_document_indexes

        upload_dir = os.path.join(self.tmp.name, str(self.agent_id))
        os.makedirs(upload_dir, exist_ok=True)
        valid_paths = []
        sources = []
        for name, status in (("处理中", "processing"), ("索引中", "indexing"),
                             ("上传中", "uploading")):
            path = os.path.join(upload_dir, f"{name}.md")
            with open(path, "wb") as stream:
                stream.write(f"内容 {name}".encode())
            valid_paths.append(path)
            sources.append(KnowledgeSource(
                agent_id=self.agent_id, owner_id="alice", name=name,
                source_type="local_file", url=f"file://{path}",
                config_json={"filename": os.path.basename(path)}, enabled=True,
                status=status, file_path=path, index_generation=4,
            ))
        missing = KnowledgeSource(
            agent_id=self.agent_id, owner_id="alice", name="文件缺失",
            source_type="local_file", url=f"file://{upload_dir}/gone.md",
            config_json={"filename": "gone.md"}, enabled=True,
            status="processing", file_path=f"{upload_dir}/gone.md", index_generation=8,
        )
        disabled = KnowledgeSource(
            agent_id=self.agent_id, owner_id="alice", name="已停用",
            source_type="local_file", url=f"file://{valid_paths[0]}",
            config_json={"filename": "处理中.md"}, enabled=False,
            status="processing", file_path=valid_paths[0], index_generation=2,
        )
        self.db.add_all([*sources, missing, disabled])
        self.db.commit()
        source_ids = [row.id for row in sources]
        missing_id = missing.id
        disabled_id = disabled.id

        launched = []

        class CapturedThread:
            def __init__(self, *, target, args, daemon, name=None):
                self.target, self.args, self.daemon = target, args, daemon

            def start(self):
                launched.append((self.target, self.args, self.daemon))

        with patch("routes.agent_knowledge_api.threading.Thread", CapturedThread):
            recovered = recover_interrupted_document_indexes()

        self.assertEqual(recovered, 3)
        self.db.expire_all()
        for source_id in source_ids:
            row = self.db.get(KnowledgeSource, source_id)
            self.assertEqual(row.status, "uploading")
            self.assertEqual(row.index_generation, 5)
        self.assertEqual(self.db.get(KnowledgeSource, missing_id).status, "failed")
        self.assertEqual(self.db.get(KnowledgeSource, disabled_id).status, "processing")
        self.assertEqual(len(launched), 3)
        self.assertEqual({args[0] for _, args, _ in launched}, set(source_ids))
        self.assertTrue(all(daemon for _, _, daemon in launched))

    def test_source_content_configuration_change_invalidates_old_index(self):
        created = self.alice.post(self.url, json={
            'name': '部署手册', 'source_type': 'local_file', 'url': 'file:///old/deploy.md',
        })
        self.assertEqual(created.status_code, 200, created.text)
        source_id = created.json()['source']['id']
        source = self.db.get(KnowledgeSource, source_id)
        source.status = 'indexed'
        self.db.add(AgentMemory(agent_id=self.agent_id, owner_id='alice', key='deploy_chunk_1',
            value=json.dumps({'source_id': source_id, 'text': '旧部署口令 amber-owl-71'}),
            memory_type='document', priority=5))
        self.db.commit()

        before = memory_knowledge_context(self.db, self.db.get(Agent, self.agent_id),
                                          'alice', '部署口令')
        self.assertIn('amber-owl-71', before)

        changed = self.alice.put(f'{self.url}/{source_id}', json={'url': 'file:///new/deploy.md'})

        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(changed.json()['source']['status'], 'stale')
        after = memory_knowledge_context(self.db, self.db.get(Agent, self.agent_id),
                                         'alice', '部署口令')
        self.assertNotIn('amber-owl-71', after)

    def test_source_configuration_change_invalidates_an_in_progress_index(self):
        created = self.alice.post(self.url, json={
            'name': '进行中的资料', 'source_type': 'local_file', 'url': 'file:///old/current.md',
        })
        self.assertEqual(created.status_code, 200, created.text)
        source_id = created.json()['source']['id']
        source = self.db.get(KnowledgeSource, source_id)
        source.status = 'processing'
        self.db.commit()

        changed = self.alice.put(f'{self.url}/{source_id}', json={'url': 'file:///new/current.md'})

        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(changed.json()['source']['status'], 'stale')

    def test_disabling_and_reenabling_source_is_live_for_execution_context(self):
        created = self.alice.post(self.url, json={'name': '报销制度', 'url': 'https://example.invalid'})
        self.assertEqual(created.status_code, 200, created.text)
        source_id = created.json()['source']['id']
        self.db.get(KnowledgeSource, source_id).status = 'indexed'
        self.db.add(AgentMemory(agent_id=self.agent_id, owner_id='alice', key='expense_chunk_1',
            value=json.dumps({'source_id': source_id, 'text': '报销编号 silver-pine-55'}),
            memory_type='document', priority=5))
        self.db.commit()
        agent = self.db.get(Agent, self.agent_id)

        disabled = self.alice.put(f'{self.url}/{source_id}', json={'enabled': False})
        self.assertEqual(disabled.status_code, 200, disabled.text)
        self.assertNotIn('silver-pine-55', memory_knowledge_context(
            self.db, agent, 'alice', '报销编号'))

        enabled = self.alice.put(f'{self.url}/{source_id}', json={'enabled': True})
        self.assertEqual(enabled.status_code, 200, enabled.text)
        self.assertIn('silver-pine-55', memory_knowledge_context(
            self.db, agent, 'alice', '报销编号'))

    def test_reindexing_source_preserves_same_filename_chunks_from_other_sources(self):
        first = KnowledgeSource(agent_id=self.agent_id, owner_id='alice', name='旧指南',
            source_type='local_file', url='file:///first/guide.md',
            config_json={'filename': 'guide.md'}, enabled=True, status='indexed')
        second = KnowledgeSource(agent_id=self.agent_id, owner_id='alice', name='新指南',
            source_type='local_file', url='file:///second/guide.md',
            config_json={'filename': 'guide.md'}, enabled=True, status='uploading',
            file_path='/tmp/second-guide.md')
        self.db.add_all([first, second])
        self.db.flush()
        self.db.add(AgentMemory(agent_id=self.agent_id, owner_id='alice', key='guide.md_chunk_0',
            value=json.dumps({'source_id': first.id, 'text': '首份指南的内容'}),
            memory_type='document', priority=5))
        self.db.commit()
        first_id, second_id = first.id, second.id

        with patch('database.SessionLocal', sessionmaker(bind=self.db.get_bind(),
                                                          autocommit=False, autoflush=False)), \
             patch('routes.agent_knowledge_api._extract_text', return_value='新指南的内容'), \
             patch('routes.agent_knowledge_api._chunk_text',
                   return_value=[('guide.md_chunk_0', '新指南的内容')]):
            process_document_async(second_id, self.agent_id, '/tmp/second-guide.md')

        self.db.expire_all()
        first_chunk = self.db.query(AgentMemory).filter(
            AgentMemory.agent_id == self.agent_id,
            AgentMemory.key == 'guide.md_chunk_0',
        ).filter(AgentMemory.value.like(f'%"source_id": {first_id}%')).one_or_none()
        self.assertIsNotNone(first_chunk)
        second_chunk = self.db.query(AgentMemory).filter(
            AgentMemory.agent_id == self.agent_id,
            AgentMemory.memory_type == 'document',
        ).filter(AgentMemory.value.like(f'%"source_id": {second_id}%')).one_or_none()
        self.assertIsNotNone(second_chunk)

    def test_old_worker_cannot_publish_chunks_after_source_replacement(self):
        upload_dir = os.path.join(self.tmp.name, str(self.agent_id))
        os.makedirs(upload_dir, exist_ok=True)
        old_path = os.path.join(upload_dir, 'old.md')
        with open(old_path, 'w', encoding='utf-8') as source_file:
            source_file.write('old source file')
        source = KnowledgeSource(agent_id=self.agent_id, owner_id='alice', name='替换中的资料',
            source_type='local_file', url=f'file://{old_path}',
            config_json={'filename': 'old.md'}, enabled=True, status='indexed', file_path=old_path)
        self.db.add(source)
        self.db.commit()
        source_id = source.id

        old_generation_ready_to_publish = threading.Event()
        continue_old_worker = threading.Event()
        replacement_generation_ready_to_publish = threading.Event()
        continue_replacement_worker = threading.Event()
        old_worker_finished = threading.Event()
        replacement_worker_started = threading.Event()
        replacement_worker_finished = threading.Event()
        worker_errors = []

        def extract_source(path, _ext):
            if path == old_path:
                return 'old generation secret cobalt-reef-32'
            return 'new generation content jade-lake-84'

        def pause_old_publication(text, filename):
            if 'cobalt-reef-32' in text:
                old_generation_ready_to_publish.set()
                if not continue_old_worker.wait(timeout=10):
                    raise AssertionError('old worker was not released after replacement')
            else:
                replacement_generation_ready_to_publish.set()
                if not continue_replacement_worker.wait(timeout=10):
                    raise AssertionError('replacement worker was not released after old worker')
            return [(f'{filename}_chunk_0', text)]

        def run_scheduled_worker(*args):
            replacement_worker_started.set()
            try:
                process_document_async(*args)
            finally:
                replacement_worker_finished.set()

        def run_old_worker():
            try:
                process_document_async(source_id, self.agent_id, old_path)
            except Exception as exc:  # surfaced on the test thread below
                worker_errors.append(exc)
            finally:
                old_worker_finished.set()

        worker = threading.Thread(target=run_old_worker)
        try:
            with patch('routes.agent_knowledge_api._process_document_async',
                       side_effect=run_scheduled_worker), \
                 patch('routes.agent_knowledge_api._extract_text', side_effect=extract_source), \
                 patch('routes.agent_knowledge_api._chunk_text', side_effect=pause_old_publication):
                worker.start()
                self.assertTrue(old_generation_ready_to_publish.wait(timeout=3),
                                'old index worker did not finish extraction and reach publication')

                changed = self.alice.put(f'{self.url}/{source_id}', json={
                    'config_json': {'filename': 'old.md', 'replacement_revision': 2},
                })
                self.assertEqual(changed.status_code, 200, changed.text)
                self.assertEqual(changed.json()['source']['status'], 'stale')

                replacement = self.alice.post(self.url + '/upload',
                    data={'name': 'replacement.md', 'replace_source_id': str(source_id)},
                    files={'file': ('replacement.md', b'new generation content')})
                self.assertEqual(replacement.status_code, 200, replacement.text)
                self.assertTrue(replacement_generation_ready_to_publish.wait(timeout=5),
                                'replacement worker did not finish extraction and reach publication')

                continue_old_worker.set()
                self.assertTrue(old_worker_finished.wait(timeout=5),
                                'old generation worker did not finish')
                continue_replacement_worker.set()
                self.assertTrue(replacement_worker_finished.wait(timeout=5),
                                'replacement worker did not index its new file')

                worker.join(timeout=5)
        finally:
            continue_old_worker.set()
            continue_replacement_worker.set()
            if worker.is_alive():
                worker.join(timeout=5)
            if replacement_worker_started.is_set():
                replacement_worker_finished.wait(timeout=5)

        self.assertFalse(worker.is_alive(), 'old index worker did not finish')
        self.assertEqual(worker_errors, [])
        self.db.expire_all()
        current_source = self.db.get(KnowledgeSource, source_id)
        self.assertEqual(current_source.status, 'indexed')
        prompt_context = memory_knowledge_context(
            self.db, self.db.get(Agent, self.agent_id), 'alice', 'cobalt-reef-32')
        self.assertNotIn('cobalt-reef-32', prompt_context)
        prompt_context = memory_knowledge_context(
            self.db, self.db.get(Agent, self.agent_id), 'alice', 'jade-lake-84')
        self.assertIn('jade-lake-84', prompt_context)

    def test_stale_source_does_not_restart_index_job(self):
        source = KnowledgeSource(agent_id=self.agent_id, owner_id='alice', name='旧地址',
            source_type='local_file', url='file:///old/source.md', config_json={'filename': 'source.md'},
            enabled=True, status='stale', file_path='/tmp/source.md')
        self.db.add(source)
        self.db.commit()
        source_id = source.id
        session_factory = sessionmaker(bind=self.db.get_bind(), autocommit=False, autoflush=False)

        with patch('database.SessionLocal', session_factory), \
             patch('routes.agent_knowledge_api._extract_text', return_value='旧地址的内容') as extract, \
             patch('routes.agent_knowledge_api._chunk_text',
                   return_value=[('source.md_chunk_0', '旧地址的内容')]):
            process_document_async(source_id, self.agent_id, '/tmp/source.md')

        extract.assert_not_called()
        self.db.expire_all()
        self.assertEqual(self.db.get(KnowledgeSource, source_id).status, 'stale')

    def test_stale_uploaded_source_can_be_refreshed_from_its_retained_file(self):
        upload_dir = os.path.join(self.tmp.name, str(self.agent_id))
        os.makedirs(upload_dir, exist_ok=True)
        file_path = os.path.join(upload_dir, 'retained.md')
        with open(file_path, 'w', encoding='utf-8') as source_file:
            source_file.write('Retained source contents')
        source = KnowledgeSource(agent_id=self.agent_id, owner_id='alice', name='保留的资料',
            source_type='local_file', url=f'file://{file_path}', config_json={'filename': 'retained.md'},
            enabled=True, status='stale', file_path=file_path)
        self.db.add(source)
        self.db.commit()
        source_id = source.id

        with patch('routes.agent_knowledge_api._process_document_async') as process:
            response = self.alice.post(f'{self.url}/{source_id}/refresh')

        self.assertEqual(response.status_code, 200, response.text)
        refreshed = response.json()['source']
        self.assertEqual(refreshed['id'], source_id)
        self.assertEqual(refreshed['status'], 'uploading')
        self.assertTrue(refreshed['refreshable'])
        self.db.expire_all()
        process.assert_called_once_with(
            source_id, self.agent_id, file_path,
            self.db.get(KnowledgeSource, source_id).index_generation)

    def test_unrefreshable_stale_source_can_be_replaced_in_place_by_upload(self):
        source = KnowledgeSource(agent_id=self.agent_id, owner_id='alice', name='已失效的外部源',
            source_type='http_api', url='https://example.invalid', config_json={},
            enabled=True, status='stale', file_path=None)
        self.db.add(source)
        self.db.commit()
        source_id = source.id
        original_generation = source.index_generation
        upload_url = f'/api/agents/{self.agent_id}/knowledge-sources/upload'

        with patch('routes.agent_knowledge_api._process_document_async') as process:
            response = self.alice.post(upload_url,
                data={'name': 'replacement.md', 'replace_source_id': str(source_id)},
                files={'file': ('replacement.md', b'updated knowledge')})

        self.assertEqual(response.status_code, 200, response.text)
        replacement = response.json()['source']
        self.assertEqual(replacement['id'], source_id)
        self.assertEqual(replacement['source_type'], 'local_file')
        self.assertEqual(replacement['status'], 'uploading')
        self.assertTrue(replacement['refreshable'])
        self.db.expire_all()
        current = self.db.get(KnowledgeSource, source_id)
        self.assertEqual(current.index_generation, original_generation + 1)
        process.assert_called_once_with(
            source_id, self.agent_id, replacement['file_path'],
            current.index_generation)

    def test_stale_source_refresh_rejects_unretained_or_modified_url(self):
        outside = os.path.join(self.tmp.name, 'outside.md')
        with open(outside, 'w', encoding='utf-8') as source_file:
            source_file.write('Not under the Agent upload root')
        source = KnowledgeSource(agent_id=self.agent_id, owner_id='alice', name='不可刷新资料',
            source_type='local_file', url=f'file://{outside}', config_json={'filename': 'outside.md'},
            enabled=True, status='stale', file_path=outside)
        self.db.add(source)
        self.db.commit()
        source_id = source.id

        listed = self.alice.get(self.url)
        listed_source = next(row for row in listed.json() if row['id'] == source_id)
        response = self.alice.post(f'{self.url}/{source_id}/refresh')

        self.assertFalse(listed_source['refreshable'])
        self.assertEqual(response.status_code, 409, response.text)
        self.assertIn('上传替换文件', response.json()['detail'])


if __name__ == '__main__':
    unittest.main()
