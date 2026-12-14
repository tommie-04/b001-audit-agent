"""Read-only B001 evaluation of existing public runs. Never launches a model."""
import argparse
import hashlib
import json
import math
import os
import re
import sys
import unicodedata
from decimal import Decimal
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.demo_case import DECLARATION_FIELDS, material_path


def signature(version, date, declaration, pages):
    values = [declaration.get(k) for k in DECLARATION_FIELDS]
    if values[-1] is not None:
        values[-1] = Decimal(str(values[-1]))
    return version, date, tuple(values), tuple((m['role'], m['page_index'], m['sha256']) for m in pages)


def catalog(root):
    index = {}
    base = root / 'inputs'
    for row in map(json.loads, (base / 'audit_inputs.jsonl').read_text().splitlines()):
        if row['rule_id'] != 'B001':
            continue
        pages = [dict(m, sha256=hashlib.sha256(material_path(base, m['relative_path']).read_bytes()).hexdigest())
                 for m in row['materials']]
        key = signature(row['rule_version'], row['review_date'], row['metadata'], pages)
        if key in index:
            raise ValueError('ambiguous_public_input')
        index[key] = row
    return index


def collect(client, index, run_id):
    if not re.fullmatch('[a-f0-9]{32}', run_id):
        raise ValueError('invalid_run_id')
    path = '/api/runs/' + run_id
    trace = client.get(path + '/trace').raise_for_status().json()
    stats = trace['summary']
    if (trace['state'] not in ('completed', 'error') or stats['vision_mode'] != 'live'
            or stats['model_mode'] != 'live' or trace['rule_id'] != 'B001'):
        raise ValueError('expected_terminal_live_run')
    case = client.get('/api/cases/' + trace['case_id']).raise_for_status().json()
    pages = trace['input']['materials']
    key = signature(trace['rule_version'], trace['input']['review_date'], case['declaration'], pages)
    if key not in index:
        raise ValueError('not_a_public_input')
    row = index[key]
    ids = {(m['material_id'], m['page_index']): a['material_id']
           for m, a in zip(pages, row['materials'], strict=True)}
    run = client.get(path).raise_for_status().json()
    evidence = {e['evidence_id']: e for e in run['evidence']}
    facts = []
    for fact in run['facts']:
        for eid in fact['evidence_ids']:
            page = evidence[eid]
            n = page['page_index']
            facts.append((ids[page['material_id'], n], n, fact.get('observed_text') or '', fact.get('bbox')))
    tools = [e['ok'] for e in trace['events'] if e['event_type'] == 'tool_finished']
    return dict(unit=row['audit_unit_id'], version=trace['rule_version'], state=trace['state'],
                prediction=trace['prediction'], facts=facts, tools=tools, stats=stats)


def overlap(a, b):
    if not a or not b:
        return 0
    def area(x):
        return max(0, x[2]-x[0]) * max(0, x[3]-x[1])
    inter = area([max(a[0],b[0]), max(a[1],b[1]), min(a[2],b[2]), min(a[3],b[3])])
    return inter / (area(a) + area(b) - inter) if inter else 0


def normalized(text):
    return unicodedata.normalize('NFKC', text).strip()


def score(runs, refs):
    if not runs or len({r['unit'] for r in runs}) != len(runs):
        raise ValueError('empty_or_duplicate_audit_unit')
    durations, tools, tokens, results = [], [], [], []
    readable = matched = located = 0
    inspected_readable = inspected_located = 0
    for run in runs:
        gold = refs[run['unit']]
        pred = run['prediction'] or {}
        ok = run['state'] == 'completed' and all(pred.get(k) == gold[k] for k in ('label','applicability'))
        stats = run['stats']
        durations.append(stats['duration_ms'])
        no_calls = stats['llm'].get('calls') == 0 and stats['vlm'].get('calls') == 0
        used = 0 if no_calls else stats.get('total_tokens')
        tokens.append(used)
        tools.extend(run['tools'])
        before = readable, matched, located
        results.append(dict(duration_ms=stats['duration_ms'], tokens=used,
                            tools_ok=sum(run['tools']), tools=len(run['tools']),
                            llm_calls=stats['llm'].get('calls'), vlm_calls=stats['vlm'].get('calls'),
                            version=run['version'], expected=gold['label'], actual=pred.get('label'),
                            expected_scope=gold['applicability'], actual_scope=pred.get('applicability'),
                            correct=ok, reason=pred.get('reason_code'), state=run['state'],
                            llm=stats['llm'].get('model'), vlm=stats['vlm'].get('model'),
                            sample=gold['case_name'], policy=pred.get('policy_sha256')))
        for page in gold['evidence']:
            for fact in page.get('visible_facts', []):
                if not fact['readable']:
                    continue
                readable += 1
                boxes = [b for mid,n,text,b in run['facts'] if (mid,n)==(page['material_id'],page['page_index'])
                         and normalized(text)==normalized(fact['text'])]
                matched += bool(boxes)
                located += any(overlap(b, fact['bbox']) >= .5 for b in boxes)
        if stats['vlm'].get('calls'):
            inspected_readable += readable-before[0]
            inspected_located += located-before[2]
        results[-1].update(readable=readable-before[0], matched=matched-before[1], localized=located-before[2])
    durations = sorted(t for t in durations if t is not None)
    def percentile(p):
        return durations[math.ceil(len(durations)*p)-1] if durations else None
    return dict(units=len(runs), public_units=len(refs), correct=sum(r['correct'] for r in results),
                errors=sum(r['state']=='error' for r in results), readable=readable, matched=matched,
                inspected_readable=inspected_readable, inspected_localized=inspected_located,
                localized=located, tools=len(tools), tools_ok=sum(tools),
                p50_ms=percentile(.50), p95_ms=percentile(.95), timed=len(durations),
                tokens=sum(tokens) if None not in tokens else None,
                results=sorted(results, key=lambda r: (r['sample'], r['version'])))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('runs', nargs='+')
    args = parser.parse_args()
    root = args.bundle / '03_公开开发集'
    index = catalog(root)
    with httpx.Client(base_url='http://127.0.0.1:8000', trust_env=False,
                      headers={'Authorization': 'Bearer ' + os.environ['AUDIT_API_TOKEN']}) as client:
        runs = [collect(client, index, rid) for rid in args.runs]
    references = {r['audit_unit_id']: r for r in map(json.loads, (root / 'references/audit_gold.jsonl')
                  .read_text().splitlines()) if r['rule_id'] == 'B001'}
    print(json.dumps(score(runs, references), ensure_ascii=False, indent=2))
