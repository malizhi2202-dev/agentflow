"""Slow identity database I/O must not prevent other request cleanup."""
import asyncio
import threading
import time
import unittest
from unittest.mock import patch
from starlette.requests import Request
from starlette.responses import JSONResponse


class AuthEventLoopTests(unittest.TestCase):
    def test_task_dispatch_database_wait_does_not_block_event_loop(self):
        import main
        release=threading.Event()
        entered=threading.Event()
        entry_times=[]
        def pending(db,capacity):
            entry_times.append(time.monotonic())
            entered.set()
            release.wait(0.5)
            return []
        async def exercise():
            task=asyncio.create_task(main._task_dispatch_loop())
            while not entered.is_set():
                await asyncio.sleep(0.001)
            await asyncio.sleep(0.02)
            elapsed=time.monotonic()-entry_times[0]
            release.set()
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)
            self.assertLess(elapsed,0.2,'dispatch DB wait blocked heartbeat and request cleanup')
        with patch.object(main,'_task_dispatch_pending',side_effect=pending), \
                patch('services.execution_progress_outbox.deliver_pending',return_value=0):
            asyncio.run(exercise())

    def test_cookie_refresh_wait_does_not_block_other_requests(self):
        import datetime
        import httpx
        from fastapi import FastAPI
        from routes import auth_api
        app=FastAPI()
        app.include_router(auth_api.router)
        @app.middleware('http')
        async def identity(request,call_next):
            request.state.auth_source='session'
            return await call_next(request)
        release=threading.Event()
        def refresh(*args,**kwargs):
            release.wait(0.5)
            return {'renewed':False,'expires_at':datetime.datetime(2030,1,1),'check_again_in_seconds':600}
        async def exercise():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test',
                    cookies={'af_session':'synthetic'}) as client:
                started=time.monotonic()
                pending=asyncio.create_task(client.post('/api/auth/refresh'))
                await asyncio.sleep(0.02)
                elapsed=time.monotonic()-started
                release.set()
                response=await pending
                self.assertEqual(response.status_code,200,response.text)
                self.assertLess(elapsed,0.2,'cookie refresh blocked other response cleanup')
        with patch.object(auth_api,'get_current_user',return_value={'id':'alice'}), \
                patch.object(auth_api.session_service,'refresh_session',side_effect=refresh):
            asyncio.run(exercise())

    def test_waiting_metrics_database_does_not_block_event_loop(self):
        import main
        from services.runtime_tracer import tracer
        release=threading.Event()
        def trace(**kwargs):
            release.wait(0.5)
        async def exercise():
            request=Request({'type':'http','path':'/api/chat/test','method':'POST',
                'scheme':'http','headers':[],'query_string':b''})
            request.state.user={'id':'alice'}
            async def next_request(request): return JSONResponse({'ok':True})
            started=time.monotonic()
            task=asyncio.create_task(main.metrics_middleware(request,next_request))
            await asyncio.sleep(0.02)
            elapsed=time.monotonic()-started
            release.set()
            await task
            self.assertLess(elapsed,0.2,'metrics I/O blocked request cleanup/event loop')
        with patch.object(tracer,'trace_http_call',side_effect=trace):
            asyncio.run(exercise())

    def test_waiting_identity_database_does_not_block_event_loop(self):
        import main
        release=threading.Event()
        entered=threading.Event()
        def identity(request):
            entered.set()
            release.wait(0.5)
            return {'id':'alice','active':True}, {}, 'cookie'
        async def next_request(request):
            return JSONResponse({'ok':True})
        async def exercise():
            request=Request({'type':'http','path':'/api/tasks','method':'GET',
                'scheme':'http','headers':[(b'host',b'127.0.0.1:8000')],
                'client':('127.0.0.1',1234),'server':('127.0.0.1',8000),'query_string':b''})
            started=time.monotonic()
            task=asyncio.create_task(main.auth_middleware(request,next_request))
            await asyncio.sleep(0.02)
            elapsed=time.monotonic()-started
            release.set()
            response=await task
            self.assertTrue(entered.is_set())
            self.assertEqual(response.status_code,200)
            self.assertLess(elapsed,0.2,'identity I/O blocked request cleanup/event loop')
        with patch.object(main,'_resolve_identity',side_effect=identity):
            asyncio.run(exercise())
