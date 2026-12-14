"""Exercise actual Pi, MCP, API and PostgreSQL against two local model protocol fixtures.
Only the test transaction sees the outbox. No dispatcher, public provider or external image host.
"""
import base64
from contextlib import contextmanager
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import subprocess
import threading
import time
from unittest.mock import Mock
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
import uvicorn

from app import api, persistence as db, worker
from app.tools import mcp_server

pytestmark = pytest.mark.skipif('AUDIT_TEST_BUNDLE' not in os.environ, reason='isolated PostgreSQL and policy required')
ROOT = Path(__file__).resolve().parents[3]
PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')


def port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class Loopback(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers['content-length'])))
        if self.path != '/v1/chat/completions' or self.headers['authorization'] != 'Bearer unit-only':
            self.send_error(401)
            return
        if request['stream']:
            count = sum(m['role']=='tool' for m in request['messages'])
            steps = [('search_rules', {'query':'包装最长边'}), ('list_materials', {}), ('inspect_material', {'page':'p1'})]
            delta, end = {'role':'assistant','content':'done'}, 'stop'
            if count < len(steps):
                name, args = steps[count]
                delta = {'role':'assistant','tool_calls':[{'index':0, 'type':'function', 'id':f'call-{count}',
                         'function':{'name':name, 'arguments':json.dumps(args)}}]}
                end = 'tool_calls'
            packet = {'model':'fixture-llm','choices':[{'index':0,'delta':delta,'finish_reason':end}],
                      'usage':{'prompt_tokens':3,'completion_tokens':1,'total_tokens':4}}
            self.send_response(200)
            self.send_header('content-type','text/event-stream')
            self.end_headers()
            self.wfile.write(('data: '+json.dumps(packet)+'\n\ndata: [DONE]\n\n').encode())
            return
        image = request['messages'][1]['content'][1]['image_url']['url']
        self.server.images.append(base64.b64decode(image.split(',')[1]) == PNG)
        if self.server.deny:
            self.send_response(429)
            reply = {'error':{'code':'AllocationQuota.FreeTierOnly','message':'private failure'}}
        else:
            self.send_response(200)
            obj = {'observation':'synthetic private observation','bbox':[0,0,1,1], 'fields':[
                {'subject_id':'s1','kind':kind,'value':val,'state':'known','observed_text':'synthetic '+str(val),
                 'bbox':[0,0,0.9,0.9]} for kind,val in [('carrier','attached_tag'),('label_void',False),('tag_connected',True)]]}
            reply = {'model':'fixture-vlm','choices':[{'finish_reason':'stop','message':{'content':json.dumps(obj)}}],
                     'usage':{'prompt_tokens':30,'completion_tokens':10,'total_tokens':40}}
        self.send_header('content-type','application/json')
        self.end_headers()
        self.wfile.write(json.dumps(reply).encode())


@pytest.fixture
def services(monkeypatch):
    provider = ThreadingHTTPServer(('127.0.0.1',0),Loopback)
    provider.images = []
    url = f'http://127.0.0.1:{provider.server_port}/v1'
    pi_port, mcp_port = port(), port()
    env = dict(AUDIT_API_TOKEN='test-local', AUDIT_RUN_SECRET=uuid4().hex, AUDIT_MODEL_MODE='live',
               AUDIT_VISION_MODE='live', AUDIT_ALLOW_IMAGE_EGRESS='1', AUDIT_EMBEDDING_MODE='local',
               PI_PROVIDER='bailian', VISION_PROVIDER='bailian', PI_BASE_URL=url, VISION_BASE_URL=url,
               PI_MODEL='qwen4-35b-a3b', VISION_MODEL='qwen4-max', PI_API_KEY='', VISION_API_KEY='',
               DASHSCOPE_API_KEY='unit-only', AUDIT_PI_PORT=str(pi_port), AUDIT_PI_URL=f'http://127.0.0.1:{pi_port}',
               AUDIT_MCP_URL=f'http://127.0.0.1:{mcp_port}/mcp', AUDIT_RULE_DIR=os.environ['AUDIT_TEST_BUNDLE']+'/01_规则包')
    for key, value in env.items():
        monkeypatch.setenv(key,value)
    # Eliminate real storage/network retrieval from this protocol test. DB evidence and SHA checks stay enabled.
    monkeypatch.setattr(api.storage,'ensure_bucket',lambda:None)
    monkeypatch.setattr(api.storage,'put_png',lambda case,data:(hashlib.sha256(data).hexdigest(),'synthetic.png'))
    monkeypatch.setattr(api.storage,'read_png',lambda m: PNG if m['sha256']==hashlib.sha256(PNG).hexdigest() else None)
    monkeypatch.setattr(mcp_server,'query_rules',lambda sha,q:[dict(clause_id='B001.2',text='fixture',rule_version='3.1')])
    server = uvicorn.Server(uvicorn.Config(mcp_server.app,host='127.0.0.1',port=mcp_port,log_level='error',ws='none'))
    threads = [threading.Thread(target=fn,daemon=True) for fn in (provider.serve_forever, server.run)]
    for thread in threads:
        thread.start()
    pi = subprocess.Popen(['node','--experimental-strip-types','services/pi-runtime/src/server.ts'],cwd=ROOT,
                          env={'PATH':os.environ['PATH'],**env})
    try:
        for _ in range(100):
            if server.started:
                try:
                    with socket.create_connection(('127.0.0.1',pi_port),timeout=0.05):
                        break
                except OSError:
                    pass
            time.sleep(0.05)
        else:
            pytest.fail('test services did not start')
        yield provider
    finally:
        pi.terminate()
        pi.wait(timeout=5)
        server.should_exit=True
        provider.shutdown()
        provider.server_close()
        for thread in threads:
            thread.join(timeout=5)


def test_upload_pi_mcp_vision_trace_and_quota(services,monkeypatch):
    # Serialize the MCP thread and the worker's event writer on an uncommitted test connection.
    lock = threading.RLock()
    with db.engine().connect() as connection:
        connection.begin()

        @contextmanager
        def transaction():
            with lock, connection.begin_nested():
                yield connection
        monkeypatch.setattr(db,'engine',lambda:Mock(begin=transaction,connect=transaction))
        client = TestClient(api.app,headers={'Authorization':'Bearer test-local'})
        data = dict(review_date='2029-07-12',declaration=dict(market='Q',category='桌面灯',power_mode='可充电',
                    declared_model='A1',package_longest_edge_mm=90),
                    materials=[dict(material_id='synthetic',role='package_photos',page_index=3)])
        upload = client.post('/api/cases',data={'case':json.dumps(data)},files={'files':('synthetic.png',PNG,'image/png')})
        assert upload.status_code==201
        path = '/api/cases/'+upload.json()['case_id']+'/runs'
        for denied in (False,True):
            services.deny=denied
            launch = client.post(path,json={'rule_id':'B001','rule_version':'3.1'},headers={'Idempotency-Key':uuid4().hex})
            assert launch.status_code==202
            rid=launch.json()['run_id']
            worker.process(Mock(),'test',{'run_id':rid})
            report=client.get('/api/runs/'+rid+'/trace').json()
            summary=report['summary']
            assert summary['vlm']['calls']==1, [(e['event_type'],e['error_code']) for e in report['events']]
            assert all(text not in json.dumps(report) for text in ('unit-only','private failure','private observation','base64,'))
            event = next(e for e in report['events'] if e['event_type']=='vlm_finished')
            assert event['page_index']==3 and event['provider']=='bailian'
            if denied:
                assert report['state']=='error' and report['prediction']['error_code']=='provider_quota_exhausted'
                assert event['provider_code']=='AllocationQuota.FreeTierOnly' and summary['total_tokens'] is None
                assert summary['llm']['calls']==3 and not event['evidence_id']
            else:
                assert report['state']=='completed' and report['prediction']['label']=='reject'
                assert summary['llm']['calls']==4 and summary['total_tokens']==56
                assert summary['vlm']['response_model']=='fixture-vlm' and summary['llm']['response_model']=='fixture-llm'
                detail=client.get('/api/runs/'+rid).json()
                assert event['evidence_id']==detail['evidence'][0]['evidence_id']
                assert all(f['subject_id']=='synthetic:3:s1' for f in detail['facts'])
                assert any(e['event_type']=='rule_decided' for e in report['events'])
        assert services.images==[True,True]
