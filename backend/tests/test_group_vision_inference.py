"""Real application authorization and fake HTTP only; no paid vision call."""
import base64
import json
import os
import unittest
from unittest.mock import patch
import httpx
from fastapi import HTTPException
from models.agent import Agent
from tests._auth_harness import AuthHarness
from services.group_vision_inference import GroupVisionConnection, VisionImage, infer_group_images

JPEG=base64.b64decode('/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAACAAIDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDi6KKK+ZP3E//Z')
SOURCE='00000000-0000-0000-0000-000000000001'


def response(text='图中是红色方块。'):
    return {'status':'completed','output':[{'type':'message','role':'assistant',
        'content':[{'type':'output_text','text':text}]}]}


class VisionInferenceTests(AuthHarness,unittest.TestCase):
    users=[('alice','member'),('bob','member')]

    def setUp(self):
        super().setUp()
        p=patch.dict(os.environ,{'ENCRYPTION_KEY':'vision-fixture-master-key-at-least-32-bytes'});p.start();self.addCleanup(p.stop)
        self.alice,self.bob=self.client('alice'),self.client('bob')
        self.db.add(Agent(id=95,owner_id='alice',name='Private Agent Name',runtime='codex',model_provider='cli',
            model_name='gpt-6-luna',api_key_encrypted='PRIVATE-CLI-SECRET',system_prompt='PRIVATE-SYSTEM-PROMPT'))
        self.db.commit()
        group=self.alice.post('/api/chat/groups',json={'title':'Vision adapter'}).json()
        self.gid,self.wid=group['id'],group['workspace_id'];self.base=f'/api/chat/groups/{self.gid}'
        self.member=self.alice.post(self.base+'/members',json={'member_kind':'user','user_id':'bob'}).json()['id']
        self.alice.post(self.base+'/members',json={'member_kind':'agent','agent_id':95})
        self.alice.put(self.base+'/agent-grants/95',json={})
        self.cid=self.alice.post('/api/group-model-connections',json={'provider':'openai','api_key':'VISION-APP-SECRET'}).json()['id']
        with patch('services.group_model_connections.model_available',return_value=True):
            grant=self.alice.put(self.base+'/agent-model-grants/95',json={
                'connection_id':self.cid,'model_slug':'vision-test-model','budget_tokens':500})
            self.assertEqual(grant.status_code,200,grant.text)
        self.connection=GroupVisionConnection(self.Session,'bob',self.wid,self.gid,95)
        self.images=[VisionImage(JPEG,SOURCE,3)]

    def http(self,handler):
        original=httpx.Client
        def client(*args,**kwargs):
            self.assertFalse(kwargs['follow_redirects']);self.assertFalse(kwargs['trust_env'])
            return original(*args,**{**kwargs,'transport':httpx.MockTransport(handler)})
        return patch('services.group_vision_inference.httpx.Client',side_effect=client)

    def test_real_application_grant_builds_bounded_data_images_and_page_labels(self):
        seen=[]
        def handler(request):seen.append(request);return httpx.Response(200,json=response())
        with self.http(handler):result=infer_group_images(self.connection,'描述材料',self.images)
        self.assertEqual(result['answer'],'图中是红色方块。');self.assertEqual(len(seen),1)
        request=seen[0];self.assertEqual(str(request.url),'https://api.openai.com/v1/responses')
        self.assertEqual(request.headers['Authorization'],'Bearer VISION-APP-SECRET')
        body=json.loads(request.content)
        self.assertEqual(body['model'],'vision-test-model');self.assertEqual(body['max_output_tokens'],500)
        self.assertEqual(body['tools'],[]);self.assertEqual(body['tool_choice'],'none');self.assertFalse(body['store'])
        self.assertNotIn('PRIVATE',request.content.decode());self.assertNotIn('VISION-APP-SECRET',request.content.decode())
        parts=body['input'][0]['content']
        self.assertEqual(parts[-1]['image_url'],'data:image/jpeg;base64,'+base64.b64encode(JPEG).decode())
        self.assertEqual(parts[-1]['detail'],'high');self.assertIn('"page": 3',parts[-2]['text'])
        self.assertFalse(result['capability_qualified'])

    def test_no_grant_or_current_membership_means_zero_http(self):
        self.alice.delete(self.base+'/agent-model-grants/95')
        with self.http(lambda request:self.fail('must not call')):
            with self.assertRaises(HTTPException):infer_group_images(self.connection,'描述',self.images)
        self.alice.delete(self.base+f'/members/{self.member}')
        with self.http(lambda request:self.fail('must not call')):
            with self.assertRaises(HTTPException) as caught:infer_group_images(self.connection,'描述',self.images)
        self.assertEqual(caught.exception.status_code,404)

    def test_connection_rotation_during_http_discards_answer(self):
        def handler(request):
            self.alice.put(f'/api/group-model-connections/{self.cid}/credential',json={'api_key':'ROTATED-SECRET'})
            return httpx.Response(200,json=response())
        with self.http(handler),self.assertRaises(HTTPException) as caught:
            infer_group_images(self.connection,'描述',self.images)
        self.assertEqual(caught.exception.status_code,409)

    def test_member_rejoin_during_http_cannot_revive_old_result(self):
        def handler(request):
            self.alice.delete(self.base+f'/members/{self.member}')
            self.alice.post(self.base+'/members',json={'member_kind':'user','user_id':'bob'})
            return httpx.Response(200,json=response())
        with self.http(handler),self.assertRaises(HTTPException) as caught:
            infer_group_images(self.connection,'描述',self.images)
        self.assertEqual(caught.exception.status_code,409)

    def test_other_owner_connection_is_rejected_even_if_grant_points_to_it(self):
        from models.group_model_connection import GroupAgentModelGrant,GroupModelConnection
        foreign=self.bob.post('/api/group-model-connections',json={'provider':'openai','api_key':'BOB-PRIVATE-SECRET'}).json()['id']
        row=self.db.query(GroupModelConnection).filter_by(id=foreign).one();row.status='catalog_verified'
        grant=self.db.query(GroupAgentModelGrant).filter_by(conversation_id=self.gid,agent_id=95).one()
        grant.connection_id=foreign;grant.connection_version=row.version;self.db.commit()
        with self.http(lambda request:self.fail('must not decrypt or call another owner connection')):
            with self.assertRaises(HTTPException) as caught:infer_group_images(self.connection,'描述',self.images)
        self.assertEqual(caught.exception.status_code,409)

    def test_urls_bad_jpeg_page_pixel_and_request_limits_never_reach_http(self):
        big=bytearray(JPEG);at=big.index(b'\xff\xc0');big[at+5:at+7]=(2000).to_bytes(2,'big')
        cases=[[],[VisionImage('https://example.com/secret',SOURCE,1)],
            [VisionImage(b'\x89PNG\r\n\x1a\n',SOURCE,1)],[VisionImage(bytes(big),SOURCE,1)],
            [VisionImage(JPEG,SOURCE,0)],[VisionImage(JPEG,SOURCE,201)],
            [VisionImage(JPEG,SOURCE,number) for number in range(1,10)],
            [VisionImage(JPEG+b'x'*2100000,SOURCE,1)]]
        with self.http(lambda request:self.fail('must not call')):
            for images in cases:
                with self.subTest(images=len(images)),self.assertRaises(HTTPException):
                    infer_group_images(self.connection,'描述',images)
            with self.assertRaises(HTTPException):infer_group_images(self.connection,'x'*33000,self.images)

    def test_redirect_errors_tools_and_large_output_are_safe(self):
        fixtures=[httpx.Response(302,headers={'Location':'http://127.0.0.1/private'}),
            httpx.Response(401,text='VISION-APP-SECRET'),
            httpx.Response(200,json={'status':'completed','output':[{'type':'function_call','name':'shell'}]}),
            httpx.Response(200,json=response('x'*50000)),httpx.Response(200,content=b'x'*1100000)]
        for fixture in fixtures:
            with self.subTest(status=fixture.status_code),self.http(lambda request:fixture):
                with self.assertRaises(HTTPException) as caught:infer_group_images(self.connection,'描述',self.images)
                self.assertNotIn('SECRET',str(caught.exception.detail))

    def test_reasoning_is_ignored_and_publication_rechecks_version(self):
        from services.group_vision_inference import revalidate_vision_authorization
        payload=response();payload['output'].insert(0,{'type':'reasoning','summary':[{'text':'PRIVATE-REASONING'}]})
        with self.http(lambda request:httpx.Response(200,json=payload)):
            result=infer_group_images(self.connection,'描述',self.images)
        self.assertNotIn('PRIVATE',json.dumps(result))
        with self.Session() as db:revalidate_vision_authorization(db,self.connection,result['authorization_fingerprint'])
        self.alice.delete(self.base+'/agent-grants/95')
        with self.Session() as db,self.assertRaises(HTTPException):
            revalidate_vision_authorization(db,self.connection,result['authorization_fingerprint'])

    def test_slow_small_http_chunks_do_not_bypass_total_deadline(self):
        now=[0.0];seen=[]
        class Slow(httpx.SyncByteStream):
            def __iter__(self):
                for index in range(10):
                    now[0]+=2;seen.append(index);yield b' '
        with patch('services.group_vision_inference.time.monotonic',side_effect=lambda:now[0]),self.http(
                lambda request:httpx.Response(200,stream=Slow())):
            with self.assertRaises(HTTPException):infer_group_images(self.connection,'描述',self.images,timeout=3)
        self.assertLessEqual(len(seen),2,'must check each transport chunk, not a buffered 64KiB block')


class VisionInputBoundaryTests(unittest.TestCase):
    def test_aggregate_bytes_and_pixels_fail_before_database_or_http(self):
        connection=GroupVisionConnection(lambda:self.fail('must reject before DB'),'bob',1,1,95)
        large=JPEG[:-2]+b'\0'*(2*1024**2-len(JPEG))+b'\xff\xd9'
        pixels=bytearray(JPEG);at=pixels.index(b'\xff\xc0');pixels[at+5:at+9]=(1536).to_bytes(2,'big')*2
        for images in ([VisionImage(large,SOURCE,page) for page in range(1,6)],
                       [VisionImage(bytes(pixels),SOURCE,page) for page in range(1,7)]):
            with self.assertRaises(HTTPException) as caught:infer_group_images(connection,'描述',images)
            self.assertEqual(caught.exception.status_code,413)


if __name__=='__main__':unittest.main()
