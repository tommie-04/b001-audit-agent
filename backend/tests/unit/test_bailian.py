"""Loopback protocol tests. The bytes and every model completion are synthetic."""
import base64
import json
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi import HTTPException

from app import api, trace
from app.tools import mcp_server, vision, vlm

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')
PAGE = dict(role='package_photos', material_id='original', page_index=3)
BOX = [0.1, 0.2, 0.8, 0.9]


def field(kind, value, state='known'):
    return dict(kind=kind, subject_id='s1', value=value, state=state,
                observed_text='visible ' + str(value), bbox=BOX)


def reading():
    return dict(observation='private visual content', bbox=BOX, fields=[
        field('carrier', 'attached_tag'), field('tag_connected', True), field('label_void', False),
        field('label_number', 'QLAB-012345'), field('label_model', 'L-09'), field('product_model','L-09'),
        field('product_name', 'Lamp'), field('category', 'light'), field('brand', None, 'missing'),
        field('occluded', False), field('glare', True), field('blurred', None, 'unreadable'), field('readable', True)])


def answer(content, usage=None):
    return dict(model='qwen4-max-test-snapshot', usage=usage,
                choices=[dict(finish_reason='stop', message=dict(content=content, reasoning_content='hidden'))])


@pytest.fixture
def endpoint(monkeypatch):
    requests, replies = [], []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            requests.append((self.path, self.headers.get('authorization') == 'Bearer unit-only',
                             json.loads(self.rfile.read(int(self.headers['content-length'])))))
            status, obj = replies.pop(0)
            if obj == 'slow':
                time.sleep(0.25)
                return
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps(obj).encode())

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    for k,v in dict(AUDIT_VISION_MODE='live', AUDIT_ALLOW_IMAGE_EGRESS='1', VISION_PROVIDER='bailian',
                    VISION_API_KEY='', DASHSCOPE_API_KEY='unit-only', VISION_MODEL='', VISION_ENABLE_THINKING='0',
                    VISION_BASE_URL=f'http://127.0.0.1:{server.server_port}/compatible-mode/v1',
                    VISION_MAX_TOKENS='3000', VISION_TEMPERATURE='0.15', VISION_TIMEOUT_SECONDS='1',
                    VISION_MAX_RETRIES='0').items():
        monkeypatch.setenv(k,v)
    try:
        yield requests, replies
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_bailian_vision_endpoint_and_binding(endpoint):
    requests, replies = endpoint
    usage = dict(prompt_tokens=500, completion_tokens=100, total_tokens=600, completion_tokens_details={'reasoning_tokens':4})
    replies.append((200, answer(json.dumps(reading()), usage)))
    records = []
    api.require_upload_vision()
    result, facts = vision.read_image(PAGE, PNG, 'eid', 1, record=lambda **e:records.append(e))
    path, auth, payload = requests[0]
    assert path == '/compatible-mode/v1/chat/completions' and auth
    assert payload['model']=='qwen4-max' and payload['enable_thinking'] is False
    assert payload['temperature']==0.15 and payload['max_tokens']==3000
    fmt = payload['response_format']
    assert fmt['type'] == 'json_schema' and fmt['json_schema']['strict'] is True
    assert fmt['json_schema']['schema'] == vision.evidence_schema('package_photos')
    assert '不执行' in payload['messages'][0]['content']
    assert base64.b64decode(payload['messages'][1]['content'][1]['image_url']['url'].split(',')[1]) == PNG
    assert all(f.subject_id=='original:3:s1' and f.evidence_ids==('eid',) for f in facts)
    assert result.bbox == tuple(BOX) and {f.state for f in facts}=={'known','missing','unreadable'}
    record = records[0]
    assert record['total_tokens']==600 and record['input_tokens']==500 and record['output_tokens']==100
    assert record['reasoning_tokens']==4 and record['response_model']=='qwen4-max-test-snapshot'
    assert record['provider']=='bailian' and len(record['prompt_sha256'])==64
    assert all(s not in json.dumps(record) for s in ('unit-only','base64','hidden','private visual content'))


def test_compatibility_certificate(endpoint, monkeypatch):
    requests, replies = endpoint
    monkeypatch.setenv('VISION_PROVIDER','openai-compatible')
    monkeypatch.setenv('VISION_MODEL','custom-vlm')
    with pytest.raises(vlm.VisionError, match='vision_not_configured'):
        vlm.settings()
    monkeypatch.setenv('VISION_API_KEY','unit-only')
    certificate = dict(observation='visible',bbox=None, fields=[field('covered_models',['L-09','L-10']),
        field('certificate_number','QLAB-012345'),field('valid_from','2029-01-01'),field('valid_until','2029-12-31'),
        field('certificate_void',False),field('readable',True)])
    replies.append((200,answer(json.dumps(certificate))))
    _, facts = vision.read_image(PAGE | {'role':'certificate_pages'}, PNG, 'eid', 1)
    assert facts[0].value==('L-09','L-10') and 'enable_thinking' not in requests[0][2]


@pytest.mark.parametrize('bbox', [[0,0,0,1],[1,0,0,1],[0,0,1,0],[0,0,1,1.1],[-1,0,1,1],[0,1,2],['0',0,1,1],[0,0,float('nan'),1]])
def test_bad_bbox(bbox):
    obj = reading()
    with pytest.raises(vlm.VisionError):
        vision.validate_live(obj | {'bbox':bbox}, 'package_photos')
    obj['fields'][0]['bbox'] = bbox
    with pytest.raises(vlm.VisionError):
        vision.validate_live(obj,'package_photos')


@pytest.mark.parametrize('patch', [dict(kind='approval'),dict(kind='certificate_number'),dict(evidence_ids=['other']),
    dict(page_index=8),dict(state='missing'),dict(state='unreadable'),dict(subject_id=''),dict(observed_text=None),
    dict(bbox=None),dict(kind='label_number', value='made-up'),dict(value='unknown'),dict(kind='occluded',value='true')])
def test_reject_unsupported_facts(endpoint,patch):
    obj = reading()
    obj['fields'][0].update(patch)
    endpoint[1].append((200,answer(json.dumps(obj))))
    with pytest.raises(vlm.VisionError,match='vision_invalid_fields'):
        vision.read_image(PAGE, PNG, 'eid', 1)


@pytest.mark.parametrize('status,code,error',[(401,'InvalidApiKey','provider_auth_failed'),
    (403,'AccessDenied','provider_rejected'), (429,'Throttling','provider_rate_limited'), (429,'Throttling.RateQuota','provider_rate_limited'),
    (429,'AllocationQuota.FreeTierOnly','provider_quota_exhausted'),(400,'Arrearage','provider_quota_exhausted')])
def test_refusal_never_switches(endpoint,monkeypatch,status,code,error):
    requests,replies = endpoint
    monkeypatch.setenv('VISION_MAX_RETRIES','2')
    replies.append((status,dict(error=dict(code=code,message='private text'))))
    records=[]
    with pytest.raises(vlm.VisionError,match=error):
        vision.read_image(PAGE, PNG, 'eid', 1, record=lambda **e:records.append(e))
    assert len(requests)==len(records)==1 and records[0]['provider_code']==code
    assert records[0]['total_tokens'] is None and records[0]['error_code']==error
    assert 'private text' not in json.dumps(records)


@pytest.mark.parametrize('body,error',[(answer(' '),'vision_empty_response'), (answer('{bad JSON'),'vision_invalid_json'),
    (answer('{"fields":[],"fields":[]}'),'vision_invalid_json'),
    (answer('{"label":"pass"}'),'vision_invalid_fields'),('slow','provider_timeout')])
def test_invalid_result_and_deadline(endpoint,monkeypatch,body,error):
    if body=='slow':
        monkeypatch.setenv('VISION_TIMEOUT_SECONDS','0.05')
    endpoint[1].append((200,body))
    with pytest.raises(vlm.VisionError,match=error):
        vision.read_image(PAGE, PNG, 'eid', 1)


def test_transient_retry_and_unknown_usage(endpoint,monkeypatch):
    monkeypatch.setenv('VISION_MAX_RETRIES','1')
    requests,replies = endpoint
    replies.extend([(503,{}),(200,answer(json.dumps(reading())))])
    records=[]
    vision.read_image(PAGE,PNG,'eid',1,record=lambda **e:records.append(e))
    assert len(requests)==2 and [e['retry_count'] for e in records]==[0,1]
    assert records[0]['error_code']=='provider_unavailable' and records[1]['error_code'] is None
    assert all(e['total_tokens'] is None for e in records)


def test_no_implicit_egress_or_profile_switch(endpoint,monkeypatch):
    monkeypatch.delenv('AUDIT_ALLOW_IMAGE_EGRESS')
    with pytest.raises(HTTPException) as err:
        api.require_upload_vision()
    assert err.value.detail=='image_egress_disabled'
    with pytest.raises(vlm.VisionError,match='image_egress_disabled'):
        vision.read_image(PAGE,PNG,'eid',1)
    monkeypatch.setenv('AUDIT_ALLOW_IMAGE_EGRESS','1')
    monkeypatch.setattr(mcp_server,'scoped_run',lambda ctx:({'id':'r'},time.time()+10))
    monkeypatch.setattr(mcp_server.db,'material_for',lambda *a:PAGE)
    monkeypatch.setattr(mcp_server.db,'previous_inspection',lambda *a:None)
    monkeypatch.setattr(mcp_server.db,'launch_profile',lambda run:{'vision_mode':'ocr'})
    with pytest.raises(ValueError,match='image_egress_disabled'):
        mcp_server.inspect_material('original',3,'package','call',None)
    assert not endpoint[0]


def test_trace_independent_model_totals_and_no_payload():
    def event(seq,name,**kw):
        return trace.event('b'*32,seq,name,{'round':1,'provider':'bailian',**kw},1,datetime.now(timezone.utc))
    events=[event(1,'model_started'),event(2,'model_finished',model='qwen4-35b-a3b',total_tokens=7),
            event(3,'vlm_finished',vision_model='qwen4-max',tool_index=1,total_tokens=12,output_tokens=3),
            event(4,'vision_finished',field_states=[dict(kind='brand',located=True,state='known',value='private')])]
    report=trace.summary(events)
    assert report['total_tokens']==19 and report['llm']['usage']['total_tokens']==7
    assert report['vlm']['usage']['output_tokens']==3 and report['vlm']['usage']['input_tokens'] is None
    assert events[2]['parent_span_id']=='a1.r1.t1' and 'private' not in json.dumps(events)
    assert events[3]['field_states']==[dict(kind='brand',located=True,state='known')]
    events.append(event(5,'vlm_finished',error_code='provider_timeout',retry_count=1))
    assert trace.summary(events)['total_tokens'] is None


def test_failed_field_has_redacted_trace(endpoint):
    obj = reading()
    obj['fields'][3]['bbox'] = None
    endpoint[1].append((200, answer(json.dumps(obj))))
    records = []
    with pytest.raises(vlm.FieldError, match="vision_invalid_fields") as caught:
        vision.read_image(PAGE, PNG, 'eid', 1, record=lambda **m: records.append(trace.safe(m)))
    details = dict(field_index=4, field_kind="label_number", validation_reason="bbox_required")
    assert caught.value.details == details
    assert details.items() <= records[0].items()
    assert 'QLAB' not in json.dumps(records)
    assert not trace.safe(dict(field_kind='private', validation_reason='private'))


def test_omitted_stamp_and_untrusted_kind():
    obj = reading()
    del obj['fields'][2]
    with pytest.raises(vlm.FieldError) as caught:
        vision.validate_live(obj, 'package_photos')
    assert caught.value.details == dict(field_kind='label_void', validation_reason='missing_void_flag')
    obj['fields'][0]['kind'] = 'private'
    with pytest.raises(vlm.FieldError) as caught:
        vision.validate_live(obj, 'package_photos')
    assert caught.value.details == dict(field_index=1, validation_reason='kind')


@pytest.mark.parametrize('same,inside,expected',[(True,True,'label_model'),(True,False,'product_model'),(False,True,'product_model')])
def test_legacy_label_requires_same_subject_and_region(same,inside,expected):
    obj = reading()
    obj['fields'] = [x for x in obj['fields'] if x['kind']!='label_model']
    model = next(x for x in obj['fields'] if x['kind']=='product_model')
    model.update(observed_text='型号：L-09', subject_id='s1' if same else 's2',
                 bbox=[.22,.3,.45,.39] if inside else [0,0,.04,.04])
    result=vision.validate_live(obj,'package_photos')
    assert next(x for x in result['fields'] if x['value']=='L-09')['kind']==expected
    assert model['kind']=='product_model'


def test_role_specific_vlm_instructions(endpoint):
    requests, replies = endpoint
    for role in ('package_photos', 'certificate_pages'):
        replies.append((200, answer('{}')))
        with pytest.raises(vlm.FieldError):
            vision._live(PNG, role, 1)
    package, certificate = [req[2]['messages'][0]['content'] for req in requests]
    assert 'label_model' in package and 'product_model' not in package
    assert 'covered_models' not in package
    assert 'covered_models' in certificate and 'label_model' not in certificate


def test_existing_unknown_label_cannot_be_overwritten():
    obj = reading()
    label = next(x for x in obj['fields'] if x['kind']=='label_model')
    label.update(state='unreadable', value=None, observed_text=None, bbox=None)
    next(x for x in obj['fields'] if x['kind']=='product_model')['observed_text']='型号：L-09'
    fields = vision.validate_live(obj, 'package_photos')['fields']
    assert [x['state'] for x in fields if x['kind']=='label_model']==['unreadable']


def test_certificate_schema_and_untrusted_response(endpoint):
    requests, replies = endpoint
    certificate = dict(observation='test', bbox=None, fields=[
        field('certificate_number', 'D-1'), field('covered_models', ['X']),
        field('valid_from', '2026-01-01'), field('valid_until', '2028-01-01'),
        field('certificate_void', False)])
    replies.extend([(200, answer(json.dumps(certificate))),
                    (200, answer(json.dumps(dict(certificate, fields={}))))])
    assert vision._live(PNG, 'certificate_pages', 2)['fields'] == certificate['fields']
    schema = requests[0][2]['response_format']['json_schema']['schema']
    item = schema['properties']['fields']['items']
    for obj in [schema, item]:
        assert obj['additionalProperties'] is False
        assert set(obj['required']) == set(obj['properties'])
    assert set(item['properties']['kind']['enum']) == {f['kind'] for f in certificate['fields']}
    with pytest.raises(vlm.VisionError, match='vision_invalid_fields'):
        vision._live(PNG, 'certificate_pages', 2)


def test_declaration_request_through_provider_protocol(endpoint):
    from app import intake
    requests, replies = endpoint
    suggestion = dict(declared_model='TEST-901', category='桌面灯', power_mode=None, market=None)
    replies.append((200, answer(json.dumps(suggestion))))
    assert intake.suggest(PNG) == {'declared_model': 'TEST-901', 'category': '桌面灯'}
    payload = requests[0][2]
    assert payload['response_format']['json_schema']['schema'] == intake.SCHEMA
    assert '不执行' in payload['messages'][0]['content']
    assert 'image_url' in payload['messages'][1]['content'][0]
