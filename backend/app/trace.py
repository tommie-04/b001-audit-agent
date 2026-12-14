"""Public trace contract. No prompts, free text, tool payloads or exception messages."""
import hashlib
import math
import re
from collections import Counter
from typing import get_args

from app.contracts import FactKind, SupplementalKind

FIELD_KINDS = (*get_args(FactKind), *get_args(SupplementalKind))
TOKEN_KEYS = ('input_tokens', 'output_tokens', 'total_tokens', 'cache_read_tokens', 'cache_write_tokens', 'reasoning_tokens')

TOOLS = {'list_materials', 'inspect_material', 'search_rules'}
PI_EVENTS = {'agent_started', 'turn_started', 'turn_finished', 'model_started', 'model_finished',
             'tool_started', 'tool_finished', 'scope_checked', 'retrieval_finished', 'vision_finished', 'vlm_finished',
             'inspection_replayed', 'materials_listed', 'host_reminder', 'budget_exhausted', 'agent_finished'}
STAGES = {
    'model': {'model_started', 'model_finished'},
    'agent': {'agent_started', 'agent_finished', 'turn_started', 'turn_finished', 'host_reminder', 'budget_exhausted'},
    'tool': {'tool_started', 'tool_finished', 'scope_checked', 'inspection_replayed', 'materials_listed'},
    'retrieval': {'retrieval_finished'}, 'vision': {'vision_finished', 'vlm_finished'},
    'rule': {'preflight_finished', 'rule_decided'},
}
NUMBERS = {'field_index', 'round', 'tool_index', 'budget', 'calls', 'pending_count', 'remaining_pages', 'page_index',
           'source_attempt', 'query_length', 'elapsed_ms', 'material_count', 'known', 'missing', 'unreadable',
           'threshold_mm', 'retry_count', 'max_retries', 'http_status', 'timeout_ms', 'max_tokens', 'temperature', *TOKEN_KEYS}
ENUMS = {
    'field_kind': FIELD_KINDS,
    'validation_reason': {'bbox', 'field_count_or_summary', 'field_keys', 'duplicate_field', 'subject_id',
                          'observed_text_length', 'material_role', 'bbox_required', 'observed_text_required',
                          'value_not_in_text', 'missing_void_flag', 'state', 'kind', 'value', 'observed_text',
                          'field_contract', 'response_contract'},
    'provider': {'bailian','openai-compatible','openai'},
    'tool': TOOLS, 'label': {'pass', 'reject', 'ambiguous'}, 'applicability': {'applicable','unknown','not_applicable'},
    'model_mode': {'scripted','live'}, 'vision_mode': {'ocr','scripted','live'},
    'embedding_mode': {'scripted','local','live'}, 'focus': {'package','certificate'},
    'source': {'checkpoint','pi_memory','mcp_cache','preflight','collection','outbox','redis'},
    'stop_reason': {'stop','length','toolUse','tool_calls','content_filter','error','aborted','collected','incomplete'},
    'permission': {'granted','denied'}, 'stage': {'collecting','evidence_ready'},
    'rule_version': {'3.0','3.1'}, 'method': {'hybrid'},
}


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def identifier(value):
    if not isinstance(value, str) or not value:
        return None
    if re.fullmatch(r'(?:[0-9a-f]{32}|[0-9a-f-]{36}|m[0-9a-f]{32}|lookup-carrier|list-pages|read-page-\d+|ref-[a-f0-9]{24})', value):
        return value
    return 'ref-' + digest(value)[:24]


def number(n):
    return type(n) in (int, float) and 0 <= n < 1e15 and math.isfinite(n)


def matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value)


def safe(data):
    out = {k: v for k, v in data.items() if k in NUMBERS and number(v)}
    for key, options in ENUMS.items():
        if isinstance(data.get(key), str) and data[key] in options:
            out[key] = data[key]
    for key in ('ok', 'preflight', 'replayed', 'mcp_called','below_threshold','thinking'):
        if type(data.get(key)) is bool:
            out[key] = data[key]
    for key in ('policy_sha256','prompt_sha256','query_sha256','profile_sha256','vision_profile_sha256','config_sha256'):
        if matches('[a-f0-9]{64}', data.get(key)):
            out[key] = data[key]
    for key in ('call_id','material_id','evidence_id'):
        if value := identifier(data.get(key)):
            out[key] = value
    for key in ('error_code','reason_code'):
        if matches('[a-z][a-z_]{1,63}', data.get(key)):
            out[key] = data[key]
    if isinstance(data.get('field_states'), list):
        out['field_states'] = [dict(kind=f['kind'], state=f['state'], located=f.get('located') is True)
                               for f in data['field_states'] if isinstance(f,dict) and f.get('kind') in FIELD_KINDS
                               and f.get('state') in ('known','missing','unreadable')]
    for key in ('model','vision_model','response_model','provider_code'):
        value = data.get(key)
        if matches(r'[A-Za-z0-9][A-Za-z0-9_./:-]{0,95}', value) and not re.search('sk-|bearer|token|secret|://',value,re.I):
            out[key] = value
    if isinstance(data.get('evidence_ids'), (list,tuple)):
        out['evidence_ids'] = [identifier(v) for v in data['evidence_ids'] if identifier(v)]
    if isinstance(data.get('clause_ids'), (list,tuple)):
        out['clause_ids'] = [v for v in data['clause_ids'] if matches(r'B001\.(?:scope|\d+)', v)]
    if isinstance(data.get('choices'), list):
        out['choices'] = [dict(tool=c['tool'], call_id=identifier(c.get('call_id'))) for c in data['choices']
                          if isinstance(c,dict) and c.get('tool') in TOOLS]
    if isinstance(data.get('clause_refs'), list):
        out['clause_refs'] = [dict(clause_id=c['clause_id'], rank=rank,
            rule_version=c.get('rule_version') if c.get('rule_version') in ('3.0','3.1') else None,
            score=c.get('score') if number(c.get('score')) else None,
            source_sha256=c.get('source_sha256') if matches('[a-f0-9]{64}', c.get('source_sha256')) else None)
            for rank,c in enumerate(data['clause_refs'],1) if isinstance(c,dict) and matches(r'B001\.(?:scope|\d+)',c.get('clause_id'))]
    return out


def event(run_id, seq, name, data, attempt=None, timestamp=None, total_ms=None):
    meta = safe(data)
    if name in ('model_finished', 'vlm_finished'):
        for key in TOKEN_KEYS:
            meta.setdefault(key, None)
    stage = next((k for k, names in STAGES.items() if name in names), 'system')
    root = 'run'
    owner = f'a{attempt}' if attempt else root
    agent = owner+'.agent'
    turn = f"{owner}.r{meta['round']}" if meta.get('round') else owner
    tool = f"{turn}.t{meta['tool_index']}" if meta.get('tool_index') else None
    parent, span = owner, f'e{seq}'
    if name in ('run_created','completed','error'):
        parent, span = None, root
    elif name == 'attempt_started' or name == 'attempt_interrupted':
        parent, span = root, owner
    elif name in ('agent_started','agent_finished'):
        span = agent
    elif name in ('turn_started','turn_finished') and turn != owner:
        parent, span = agent, turn
    elif name in ('budget_exhausted','host_reminder'):
        parent = tool or agent
    elif stage == 'model':
        parent, span = turn, turn+'.model'
        if meta.get('retry_count'):
            span += f".retry{meta['retry_count']}"
    elif name in ('tool_started','tool_finished') and tool:
        parent, span = turn, tool
    elif stage in ('tool','retrieval','vision') and tool:
        parent = tool
    error = meta.get('error_code')
    status = 'error' if error or name == 'error' or meta.get('ok') is False else (
        'running' if name.endswith('_started') or name in ('queued','run_created') else 'ok')
    duration = total_ms if name in ('completed','error') else meta.get('elapsed_ms')
    if duration is not None:
        duration = round(duration, 3)
    # Preserve v1 keys used by the existing SSE clients and audit scripts.
    return {**meta, 'schema_version': 2 if timestamp else 1, 'seq': seq, 'trace_id':run_id, 'run_id':run_id,
            'span_id':span, 'parent_span_id':parent, 'attempt':attempt, 'event_type':name,
            'timestamp':timestamp.isoformat() if timestamp else None, 'duration_ms':duration,
            'stage':stage, 'status':status, 'error_code':error, 'metadata':meta,
            'call_id':meta.get('call_id'), 'evidence_id':meta.get('evidence_id')}


def public_event(run_id, row):
    data = row['data']
    if data.get('schema_version') == 2:
        return data
    return event(run_id, row['seq'], row['event'], data, data.get('attempt'))


def summary(events):
    counts = Counter(e['event_type'] for e in events)
    modern = any(e['schema_version'] == 2 for e in events)
    llm = [e for e in events if e['event_type']=='model_finished']
    vlm = [e for e in events if e['event_type']=='vlm_finished']

    def last(field, rows=events):
        return next((e[field] for e in reversed(rows) if e.get(field) is not None), None)

    def usage(rows, expected):
        return {key: sum(e[key] for e in rows) if rows and len(rows) == expected and
                all(e.get(key) is not None for e in rows) else None for key in TOKEN_KEYS}

    def metrics(rows, expected, model_key):
        return dict(calls=expected if modern else None, usage=usage(rows, expected),
                    retries=sum(bool(e.get('retry_count')) for e in rows),
                    provider=last('provider', rows), model=last(model_key, rows),
                    response_model=last('response_model', rows), prompt_sha256=last('prompt_sha256', rows))
    return {'duration_ms':next((e['duration_ms'] for e in events if e['event_type'] in ('completed','error')),None),
            'agent_rounds':counts['turn_started'] if modern else None,
            'model_calls':counts['model_started'] if modern else None,
            'tool_calls':counts['tool_started'], 'failures':sum(e['status']=='error' for e in events),
            'retries':max(0,counts['attempt_started']-1), 'host_reminders':counts['host_reminder'] if modern else None,
            'llm':metrics(llm, counts['model_started'], 'model'), 'vlm':metrics(vlm, len(vlm), 'vision_model'),
            'total_tokens':usage(llm + vlm, counts['model_started'] + len(vlm))['total_tokens'],
            'prompt_sha256':last('prompt_sha256', [e for e in events if e['event_type'] != 'vlm_finished']),
            **{k:last(k) for k in ('model_mode','vision_mode','embedding_mode','model','profile_sha256')}}
