"""Real one-worker Uvicorn must stay responsive while group SSE waits on MySQL."""
import socket
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
import httpx
import uvicorn
from sqlalchemy import event,text
from tests._auth_harness import AuthHarness


class GroupSseConcurrencyTests(AuthHarness,unittest.TestCase):
    users=[('alice','member')]

    def test_sse_mysql_lock_wait_does_not_block_an_unrelated_http_request(self):
        self._assert_lock_wait_is_offloaded('sse')

    def test_upload_admission_mysql_lock_wait_does_not_block_an_unrelated_http_request(self):
        import tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory(prefix='af_upload_concurrency_') as directory:
            with patch('config.GROUP_ATTACHMENT_UPLOAD_ROOT',directory):
                self._assert_lock_wait_is_offloaded('upload')

    def _assert_lock_wait_is_offloaded(self,kind):
        alice=self.client('alice')
        cid=alice.post('/api/chat/groups',json={'title':'SSE concurrency'}).json()['id']
        from models.conversation import Conversation
        wid=self.db.get(Conversation,cid).workspace_id
        self.db.rollback()
        async def ping():return {'ok':True}
        path='/api/group-test-event-loop-ping'
        self._app.add_api_route(path,ping,methods=['GET'])
        route=self._app.routes[-1]
        listener=socket.socket();listener.bind(('127.0.0.1',0));listener.listen(16)
        url=f'http://127.0.0.1:{listener.getsockname()[1]}'
        server=uvicorn.Server(uvicorn.Config(self._app,log_level='critical',access_log=False,lifespan='off'))
        worker=threading.Thread(target=lambda:server.run(sockets=[listener]),daemon=True);worker.start()
        deadline=time.monotonic()+5
        while not server.started and time.monotonic()<deadline:time.sleep(.01)
        self.assertTrue(server.started)
        cookies={key:value for key,value in alice.cookies.items()}
        acquired=threading.Event();release=threading.Event();attempted=threading.Event()
        def hold_workspace():
            with self.Session() as db:
                db.execute(text('SELECT id FROM workspaces WHERE id=:id FOR UPDATE'),{'id':wid})
                acquired.set();release.wait(5);db.rollback()
        def observing_sql(_conn,_cursor,statement,_params,_context,_many):
            sql=statement.upper()
            if 'WORKSPACES' in sql and 'FOR UPDATE' in sql:attempted.set()
        def sse():
            with httpx.Client(base_url=url,cookies=cookies,timeout=8) as client:
                if kind=='upload':
                    return client.post(f'/api/chat/groups/{cid}/attachments',files={'file':('notes.md',b'note','text/markdown')}).status_code
                return client.get(f'/api/chat/groups/{cid}/events?since_id=0&max_polls=0').status_code
        try:
            with httpx.Client(base_url=url,cookies=cookies,timeout=1) as client:
                self.assertEqual(client.get(path).status_code,200)
            with ThreadPoolExecutor(max_workers=2) as pool:
                lock=pool.submit(hold_workspace);self.assertTrue(acquired.wait(3))
                event.listen(self.engine,'before_cursor_execute',observing_sql)
                stream=pool.submit(sse)
                try:
                    self.assertTrue(attempted.wait(3),'SSE never reached workspace lock')
                    with httpx.Client(base_url=url,cookies=cookies,timeout=.75) as client:
                        try:response=client.get(path)
                        except httpx.TimeoutException:self.fail('SSE MySQL wait blocked the ASGI event loop')
                        self.assertEqual(response.status_code,200)
                finally:
                    release.set()
                    event.remove(self.engine,'before_cursor_execute',observing_sql)
                self.assertEqual(stream.result(timeout=8),201 if kind=='upload' else 200)
                lock.result(timeout=3)
        finally:
            release.set();server.should_exit=True;worker.join(timeout=5);listener.close()
            self._app.routes.remove(route)


class BackgroundCleanupThreadTests(unittest.IsolatedAsyncioTestCase):
    async def test_private_cleanup_round_runs_outside_the_asgi_loop(self):
        import asyncio
        from contextlib import suppress
        from unittest.mock import patch
        import main
        loop_thread=threading.get_ident();started=threading.Event();release=threading.Event();threads=[]
        original_sleep=asyncio.sleep
        async def tick(_delay):await original_sleep(0)
        def cleanup():
            threads.append(threading.get_ident());started.set();release.wait(1)
        with patch.object(main,'_run_workspace_file_cleanup',side_effect=cleanup),patch('main.asyncio.sleep',new=tick):
            task=asyncio.create_task(main._workspace_file_cleanup_loop())
            try:
                self.assertTrue(await asyncio.to_thread(started.wait,2))
                self.assertNotEqual(threads[0],loop_thread)
            finally:
                release.set();task.cancel()
                with suppress(asyncio.CancelledError):await task
