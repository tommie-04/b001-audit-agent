import json
from datetime import datetime, timezone

import pytest

from app import trace


def observed(seq, name, **fields):
    return trace.event('a'*32, seq, name, fields, 2, datetime.now(timezone.utc))


def test_trace_is_allowlisted_and_legacy_does_not_infer_measurements():
    secret = 'Bearer sk-do-not-store'
    raw = dict(query=secret, args={'token':secret}, observation=secret, call_id=secret,
               memory={'fields':[secret]}, material_id=secret, content='data:image/png;base64,raw',
               choices=[{'tool':'search_rules','arguments':secret}], model=secret,
               clause_refs=[dict(clause_id='B001.2',rule_version='3.1',text=secret,score=0.3)])
    legacy = trace.public_event('a'*32, {'seq':1,'event':'tool_finished','data':raw})
    for row in (legacy, observed(1,'retrieval_finished',**raw)):
        assert secret not in json.dumps(row) and 'base64' not in json.dumps(row)
        assert row['clause_refs'][0]['rank'] == 1 and row['clause_refs'][0]['score'] == 0.3
    assert legacy['timestamp'] is legacy['attempt'] is legacy['duration_ms'] is None
    assert trace.summary([legacy])['model_calls'] is None


@pytest.mark.parametrize('error', ['scope_forbidden','tool_timeout','tool_budget'])
def test_tool_failure_correlates_without_exception_payload(error):
    tool = dict(round=1,tool_index=2,call_id='lookup-carrier',tool='search_rules')
    start = observed(1,'tool_started',**tool)
    child = observed(2,'scope_checked',permission='denied',**tool)
    end = observed(3,'tool_finished',error_code=error,ok=False,**tool)
    assert start['span_id']==end['span_id']==child['parent_span_id']
    assert end['status']=='error' and end['error_code']==error
    assert trace.summary([start, end])['failures']==1


def test_incomplete_token_usage_is_unknown():
    events = [observed(1,'model_started',round=1),observed(2,'model_finished',round=1,total_tokens=16)]
    assert trace.summary(events)['total_tokens']==16
    events.append(observed(3,'model_started',round=2))
    assert trace.summary(events)['total_tokens'] is None
    events.append(observed(4,'model_finished',round=2,stop_reason='error'))
    assert trace.summary(events)['total_tokens'] is None


def test_trace_independent_model_totals_and_no_payload():
    from datetime import datetime, timezone
    import json
    from app import trace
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
