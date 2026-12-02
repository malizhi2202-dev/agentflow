"""Private conversation media lifecycle on actual MySQL and temporary storage."""
import datetime
import os
import tempfile
import unittest
from unittest.mock import patch
from tests._auth_harness import AuthHarness


class GroupAttachmentTests(AuthHarness,unittest.TestCase):
    users=[('alice','member'),('bob','member'),('admin','admin')]

    def setUp(self):
        super().setUp()
        self.files=tempfile.TemporaryDirectory(prefix='af_group_media_')
        self.addCleanup(self.files.cleanup)
        p=patch('config.GROUP_ATTACHMENT_UPLOAD_ROOT',self.files.name,create=True);p.start();self.addCleanup(p.stop)
        self.alice=self.client('alice');self.bob=self.client('bob');self.admin=self.client('admin')
        self.cid=self.alice.post('/api/chat/groups',json={'title':'Media'}).json()['id']
        self.bob_member=self.alice.post(f'/api/chat/groups/{self.cid}/members',json={'member_kind':'user','user_id':'bob'}).json()['id']
        self.base=f'/api/chat/groups/{self.cid}/attachments'

    def upload(self,client=None,name='notes.md',body=b'# Group notes',mime='text/markdown'):
        return (client or self.alice).post(self.base,files={'file':(name,body,mime)})

    def send(self, ids, *, client=None, key='media-message', content='', **extra):
        return (client or self.alice).post(f'/api/chat/groups/{self.cid}/messages',json={
            'content':content,'client_message_id':key,'attachment_ids':ids,**extra})

    def test_bind_media_only_message_replay_and_shared_download(self):
        from models.chat_event import ChatEvent
        first=self.upload().json();second=self.upload(name='other.md',body=b'Other').json()
        ids=[second['id'],first['id']]
        sent=self.send(ids)
        self.assertEqual(sent.status_code,201,sent.text)
        msg=sent.json()['message']
        self.assertEqual(msg['content'],'')
        self.assertEqual([a['id'] for a in msg['attachments']],sorted(ids))
        self.assertTrue(all(a['message_id']==msg['id'] for a in msg['attachments']))
        self.assertEqual(self.bob.get(first['download_url']).content,b'# Group notes')
        replay=self.send(list(reversed(ids)))
        self.assertEqual(replay.status_code,200,replay.text)
        self.assertEqual(replay.json()['message'],msg)
        self.assertEqual(self.send([first['id']]).status_code,409)
        self.assertEqual(self.send(ids,content='changed').status_code,409)
        self.assertEqual(self.send(ids,key='reuse').status_code,409)
        page=self.bob.get(f'/api/chat/groups/{self.cid}/messages').json()
        self.assertEqual(page['messages'][0]['attachments'],msg['attachments'])
        self.assertEqual(self.db.query(ChatEvent).filter_by(conversation_id=self.cid,event_type='message.created').count(),1)

    def test_binding_rejects_foreign_expired_deleted_and_invalid_ids_atomically(self):
        from models.conversation_media import ConversationAttachment
        from models.message import Message
        own=self.upload().json();foreign=self.upload(self.bob).json()
        cid2=self.alice.post('/api/chat/groups',json={'title':'Other'}).json()['id']
        other=self.alice.post(f'/api/chat/groups/{cid2}/attachments',files={'file':('x.md',b'other','text/markdown')}).json()
        expired=self.upload().json();deleted=self.upload().json()
        self.assertEqual(self.alice.delete(deleted['download_url']).status_code,204)
        row=self.db.get(ConversationAttachment,expired['id']);row.expires_at=datetime.datetime(2000,1,1);self.db.commit()
        for rejected in (foreign,other,expired,deleted):
            with self.subTest(attachment=rejected['id']):
                self.assertEqual(self.send([own['id'],rejected['id']]).status_code,404)
        for ids in ('not-list',[42],['not-a-uuid'],[own['id']]*2,[own['id']]*11):
            with self.subTest(ids=ids):self.assertEqual(self.send(ids).status_code,400)
        self.assertEqual(self.send([]).status_code,400)
        self.db.expire_all()
        self.assertIsNone(self.db.get(ConversationAttachment,own['id']).message_id)
        self.assertEqual(self.db.query(Message).filter_by(conversation_id=self.cid).count(),0)

    def test_bound_delete_preserves_snapshot_and_advances_event_watermark(self):
        from models.conversation_media import ConversationAttachment
        from services.conversation_media import process_pending_cleanup
        from services import group_cache
        a=self.upload().json();sent=self.send([a['id']])
        self.assertEqual(sent.status_code,201,sent.text)
        from tests.test_group_redis_cache import GroupRedisCacheTests
        GroupRedisCacheTests.setUpClass()
        try:
            with patch('config.REDIS_URL',GroupRedisCacheTests.redis_url):
                group_cache.reset_statistics()
                before=self.bob.get(f'/api/chat/groups/{self.cid}/messages').json()
                hot=self.bob.get(f'/api/chat/groups/{self.cid}/messages').json()
                self.assertEqual(hot,before)
                self.assertEqual(group_cache.statistics()['hits'],1)
                self.assertEqual(self.alice.delete(a['download_url']).status_code,204)
                with self.Session() as db:process_pending_cleanup(db)
                after=self.bob.get(f'/api/chat/groups/{self.cid}/messages').json()
                self.assertEqual(group_cache.statistics()['hits'],1)
        finally:
            GroupRedisCacheTests.tearDownClass()
        self.assertGreater(after['event_watermark'],before['event_watermark'])
        self.assertEqual(after['messages'][0]['attachments'][0]['status'],'deleted')
        self.assertEqual(self.bob.get(a['download_url']).status_code,404)
        replay=self.send([a['id']]);self.assertEqual(replay.status_code,200,replay.text)
        self.assertEqual(replay.json()['message']['attachments'][0]['status'],'deleted')
        self.db.expire_all();self.assertIsNotNone(self.db.get(ConversationAttachment,a['id']))

    def test_concurrent_binding_same_key_replays_and_distinct_key_cannot_reuse(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from fastapi import HTTPException
        from models.conversation import Conversation
        from models.message import Message
        from services.group_conversations import send_group_message
        wid=self.db.get(Conversation,self.cid).workspace_id
        for same_key in (True,False):
            a=self.upload().json();barrier=Barrier(2)
            def send(index):
                with self.Session() as db:
                    barrier.wait(timeout=5)
                    try:
                        result,created=send_group_message(db,self.cid,{'id':'alice','workspace_id':wid},{
                            'content':'','attachment_ids':[a['id']],
                            'client_message_id':f'parallel-{same_key}-{0 if same_key else index}'})
                        return 201 if created else 200
                    except HTTPException as exc:
                        db.rollback();return exc.status_code
            with ThreadPoolExecutor(max_workers=2) as pool:
                statuses=list(pool.map(send,range(2)))
            self.assertEqual(sorted(statuses),[200,201] if same_key else [201,409])
        self.assertEqual(self.db.query(Message).filter_by(conversation_id=self.cid).count(),2)

    def test_event_failure_rolls_back_message_and_binding(self):
        from models.message import Message
        from models.conversation_media import ConversationAttachment
        from services.group_conversations import send_group_message
        from models.conversation import Conversation
        a=self.upload().json();wid=self.db.get(Conversation,self.cid).workspace_id
        with self.Session() as db,patch('services.chat_events.record_chat_event',side_effect=RuntimeError('event failed')):
            with self.assertRaisesRegex(RuntimeError,'event failed'):
                send_group_message(db,self.cid,{'id':'alice','workspace_id':wid},{
                    'content':'with file','client_message_id':'rollback','attachment_ids':[a['id']]})
            db.rollback()
        self.db.expire_all()
        self.assertIsNone(self.db.get(ConversationAttachment,a['id']).message_id)
        self.assertEqual(self.db.query(Message).filter_by(conversation_id=self.cid).count(),0)

    def test_attachment_source_cannot_silently_admit_text_only_request(self):
        from models.group_request import GroupRequest
        a=self.upload().json();sent=self.send([a['id']],content='Read attached document')
        self.assertEqual(sent.status_code,201,sent.text)
        response=self.alice.post(f'/api/chat/groups/{self.cid}/requests',json={'source_message_id':sent.json()['message']['id']})
        self.assertEqual(response.status_code,409,response.text)
        self.assertIn('附件',response.text)
        self.assertEqual(self.db.query(GroupRequest).count(),0)

    def test_upload_private_draft_download_range_delete_and_durable_cleanup(self):
        result=self.upload(name='../../safe.md')
        self.assertEqual(result.status_code,201,result.text)
        meta=result.json()
        self.assertEqual(meta['filename'],'safe.md')
        self.assertEqual(meta['status'],'uploaded')
        self.assertEqual(meta['size_bytes'],13)
        self.assertNotIn('file_path',meta)
        self.assertEqual(len(meta['sha256']),64)
        url=meta['download_url']
        self.assertEqual(self.bob.get(url).status_code,404)
        self.assertEqual(self.admin.get(url).status_code,404)
        read=self.alice.get(url)
        self.assertEqual(read.content,b'# Group notes')
        self.assertEqual(read.headers['cache-control'],'no-store')
        self.assertEqual(read.headers['x-content-type-options'],'nosniff')
        partial=self.alice.get(url,headers={'Range':'bytes=2-6'})
        self.assertEqual(partial.status_code,206,partial.text)
        self.assertEqual(partial.content,b'Group')
        self.assertEqual(partial.headers['content-range'],'bytes 2-6/13')
        self.assertEqual(self.alice.get(url,headers={'Range':'bytes=999-'}).status_code,416)
        self.assertEqual(self.alice.delete(url).status_code,204)
        self.assertEqual(self.alice.get(url).status_code,404)
        from models.conversation_media import ConversationAttachmentCleanup
        from services.conversation_media import process_pending_cleanup
        self.assertEqual(self.db.query(ConversationAttachmentCleanup).count(),1)
        self.assertEqual(process_pending_cleanup(self.db),1)
        self.assertEqual(self.db.query(ConversationAttachmentCleanup).count(),0)
        self.assertFalse(any(files for _,_,files in os.walk(self.files.name)))

    def test_empty_oversized_and_mime_mismatch_never_leave_readable_file(self):
        self.assertEqual(self.upload(body=b'').status_code,400)
        with patch('config.GROUP_ATTACHMENT_MAX_BYTES',8,create=True):
            self.assertEqual(self.upload(body=b'123456789').status_code,413)
        self.assertEqual(self.upload(name='fake.png',body=b'not a png',mime='image/png').status_code,415)
        from models.conversation_media import ConversationAttachment
        self.assertEqual(self.db.query(ConversationAttachment).filter(ConversationAttachment.status!='deleted').count(),0)

    def test_membership_and_workspace_are_required_even_for_owner_and_old_url(self):
        own=self.upload(self.bob)
        self.assertEqual(own.status_code,201,own.text)
        self.alice.delete(f'/api/chat/groups/{self.cid}/members/{self.bob_member}')
        self.assertEqual(self.bob.get(own.json()['download_url']).status_code,404)
        self.assertEqual(self.upload(self.bob).status_code,404)
        self.assertEqual(self.admin.get(own.json()['download_url']).status_code,404)
        other=self.alice.post('/api/workspaces',json={'name':'Other media workspace'}).json()['workspace']['id']
        self.assertEqual(self.alice.get(own.json()['download_url'],headers={'X-Workspace-ID':str(other)}).status_code,404)

    def test_file_signature_formats_and_unknown_attachment_are_saved_without_analysis(self):
        samples=[('image.png',b'\x89PNG\r\n\x1a\nsynthetic','image/png'),
                 ('paper.pdf',b'%PDF-1.7\nsynthetic','application/pdf'),
                 ('voice.ogg',b'OggSsynthetic','audio/ogg'),
                 ('video.mp4',b'\x00\x00\x00\x18ftypisomsynthetic','video/mp4'),
                 ('archive.bin',b'\x00\xff\x10','application/octet-stream')]
        for name,body,mime in samples:
            with self.subTest(name=name):
                response=self.upload(name=name,body=body,mime=mime)
                self.assertEqual(response.status_code,201,response.text)
                self.assertEqual(response.json()['status'],'uploaded')
                self.assertEqual(self.alice.get(response.json()['download_url']).content,body)

    def test_expired_orphan_cleanup_retries_failed_unlink(self):
        from time_utils import utcnow
        result=self.upload();self.assertEqual(result.status_code,201,result.text)
        from models.conversation_media import ConversationAttachment,ConversationAttachmentCleanup
        from services.conversation_media import process_pending_cleanup
        row=self.db.get(ConversationAttachment,result.json()['id'])
        row.expires_at=utcnow()-datetime.timedelta(seconds=1);self.db.commit()
        with patch('services.conversation_media.os.unlink',side_effect=PermissionError('retry')):
            self.assertEqual(process_pending_cleanup(self.db),0)
        self.assertEqual(self.db.query(ConversationAttachmentCleanup).count(),1)
        self.assertEqual(self.alice.get(result.json()['download_url']).status_code,404)
        self.assertEqual(process_pending_cleanup(self.db),1)

    def test_workspace_delete_queues_media_cleanup_and_preserves_other_group(self):
        from services.conversation_media import process_pending_cleanup
        keep=self.upload();self.assertEqual(keep.status_code,201,keep.text)
        wid=self.alice.post('/api/workspaces',json={'name':'Disposable media workspace'}).json()['workspace']['id']
        headers={'X-Workspace-ID':str(wid)}
        cid=self.alice.post('/api/chat/groups',headers=headers,json={'title':'Delete'}).json()['id']
        response=self.alice.post(f'/api/chat/groups/{cid}/attachments',headers=headers,
            files={'file':('memo.md',b'memo','text/markdown')})
        self.assertEqual(response.status_code,201,response.text)
        self.assertEqual(self.alice.delete(f'/api/workspaces/{wid}').status_code,204)
        self.assertEqual(self.alice.get(response.json()['download_url']).status_code,404)
        self.assertEqual(process_pending_cleanup(self.db),1)
        self.assertEqual(self.alice.get(keep.json()['download_url']).status_code,200)


    def test_revocation_between_stream_write_and_finalize_abandons_upload(self):
        from services import conversation_media as media
        original=media.store_upload_stream
        def write_and_revoke(*args):
            result=original(*args)
            self.assertEqual(self.alice.delete(f'/api/chat/groups/{self.cid}/members/{self.bob_member}').status_code,204)
            return result
        with patch.object(media,'store_upload_stream',side_effect=write_and_revoke):
            result=self.upload(self.bob)
        self.assertEqual(result.status_code,404,result.text)
        from models.conversation_media import ConversationAttachment
        self.assertEqual(self.db.query(ConversationAttachment).filter(ConversationAttachment.status!='deleted').count(),0)
        self.assertEqual(media.process_pending_cleanup(self.db),1)

    def test_download_stops_after_member_revocation_and_closes_file(self):
        from services import conversation_media as media
        from models.conversation import Conversation
        response=self.upload(self.bob,body=b'x'*(1024*1024+20))
        self.assertEqual(response.status_code,201,response.text)
        wid=self.db.get(Conversation,self.cid).workspace_id
        actor={'id':'bob','workspace_id':wid}
        aid=response.json()['id']
        fd,start,end,_,_,snapshot=media.open_download(self.db,self.cid,aid,actor)
        self.db.rollback()
        stream=media.iter_download(self.Session,fd,start,end,self.cid,aid,actor,snapshot)
        self.assertEqual(len(next(stream)),1024*1024)
        self.alice.delete(f'/api/chat/groups/{self.cid}/members/{self.bob_member}')
        with self.assertRaises(StopIteration):next(stream)
        with self.assertRaises(OSError):os.fstat(fd)

    def test_storage_symlink_is_not_followed_and_quota_admission_is_bounded(self):
        from services import conversation_media as media
        from models.conversation import Conversation
        from pathlib import Path
        response=self.upload();self.assertEqual(response.status_code,201,response.text)
        path=media.attachment_path(self.db.get(Conversation,self.cid).workspace_id,self.cid,response.json()['id'])
        outside=Path(self.files.name)/'owner-secret';outside.write_bytes(b'PRIVATE_CANARY')
        os.unlink(path);os.symlink(outside,path)
        result=self.alice.get(response.json()['download_url'])
        self.assertEqual(result.status_code,404,result.text)
        self.assertNotIn(b'PRIVATE_CANARY',result.content)
        self.alice.delete(response.json()['download_url']);media.process_pending_cleanup(self.db)
        self.assertEqual(outside.read_bytes(),b'PRIVATE_CANARY')
        with patch('config.GROUP_ATTACHMENT_QUOTA_BYTES',0):
            self.assertEqual(self.upload().status_code,413)


class GroupAttachmentSchemaTests(unittest.TestCase):
    def setUp(self):
        from tests._mysql_harness import disposable_mysql_database
        from tests.test_migrations import MySQLConnection
        from migrations import MIGRATIONS
        self.scope=disposable_mysql_database();self.engine=self.scope.__enter__()
        self.conn=MySQLConnection(self.engine.raw_connection())
        self.conn.execute('CREATE TABLE conversations (id INT PRIMARY KEY) ENGINE=InnoDB')
        self.conn.execute('CREATE TABLE messages (id INT PRIMARY KEY,conversation_id INT NOT NULL,UNIQUE KEY uq_conv_msg (conversation_id,id)) ENGINE=InnoDB')
        self.conn.execute('INSERT INTO conversations VALUES (1),(2)')
        self.conn.execute('INSERT INTO messages VALUES (1,1),(2,2)');self.conn.commit()
        self.batch=[row for row in MIGRATIONS if row[0]=='202_conversation_attachments']

    def tearDown(self):
        self.conn.close();self.engine.dispose();self.scope.__exit__(None,None,None)

    def up(self):
        from migrations import apply_migrations
        self.assertEqual(len(self.batch),1)
        return apply_migrations(self.conn,'mysql',self.batch)

    def test_repeated_up_models_and_same_conversation_message_fk(self):
        from models.conversation_media import ConversationAttachment,ConversationAttachmentCleanup
        from tests.test_migrations import _columns
        from pymysql.err import IntegrityError,OperationalError
        self.assertEqual(self.up(),['202_conversation_attachments']);self.assertEqual(self.up(),[])
        self.batch[0][2](self.conn,'mysql')
        for model in (ConversationAttachment,ConversationAttachmentCleanup):
            self.assertEqual(_columns(self.conn,model.__tablename__),set(model.__table__.columns.keys()))
        sql="INSERT INTO conversation_attachments (id,conversation_id,message_id,uploader_id,expires_at) VALUES (%s,1,%s,'alice',NOW())"
        self.conn.execute(sql,('00000000-0000-0000-0000-000000000001',1))
        with self.assertRaises((IntegrityError,OperationalError)):
            self.conn.execute(sql,('00000000-0000-0000-0000-000000000002',2))

    def test_empty_down_up_and_populated_metadata_or_cleanup_refuses_all_ddl(self):
        from migrations import DOWN,RollbackNotSupported
        from tests.test_migrations import _columns
        self.up();DOWN['202_conversation_attachments'](self.conn,'mysql')
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM messages').fetchone()[0],2)
        self.batch[0][2](self.conn,'mysql')
        self.conn.execute("INSERT INTO conversation_attachments (id,conversation_id,uploader_id,expires_at) VALUES ('00000000-0000-0000-0000-000000000001',1,'alice',NOW())")
        self.conn.commit()
        with self.assertRaises(RollbackNotSupported):DOWN['202_conversation_attachments'](self.conn,'mysql')
        self.assertTrue(_columns(self.conn,'conversation_attachment_cleanups'))
        self.conn.execute('DELETE FROM conversation_attachments')
        self.conn.execute("INSERT INTO conversation_attachment_cleanups (id,workspace_id,conversation_id) VALUES ('00000000-0000-0000-0000-000000000001',1,1)")
        self.conn.commit()
        with self.assertRaises(RollbackNotSupported):DOWN['202_conversation_attachments'](self.conn,'mysql')
        self.assertTrue(_columns(self.conn,'conversation_attachments'))
