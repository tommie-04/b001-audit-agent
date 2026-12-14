import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from live_report import score, signature


def test_matches_require_role_page_content_and_version():
    material = {'role': 'package_photos', 'page_index': 1, 'sha256': 'a'}
    def key(version='3.1', **change):
        return signature(version, '2029-01-01', {}, [dict(material, **change)])
    assert key() != key('3.0')
    assert key() != key(page_index=2)
    assert key() != key(role='tag_photos')
    assert key() != key(sha256='b')


def test_errors_and_incorrect_scope_stay_in_denominator():
    ref = dict(label='pass', applicability='applicable', case_name='x', evidence=[dict(
        material_id='a', page_index=1, visible_facts=[dict(readable=True, text='A', bbox=[0,0,1,1])])])
    a = dict(unit='1', version='3.0', state='completed', tools=[True, False],
             prediction=dict(label='pass', applicability='unknown'),
             stats=dict(duration_ms=10, total_tokens=20, llm={}, vlm={}),
             facts=[('a',1,'Ａ',[0,0,.1,.1]),('b',1,'A',[0,0,1,1])])
    b = dict(a, unit='2', state='error', prediction=None, tools=[], facts=[],
             stats=dict(duration_ms=20, llm={}, vlm={}))
    summary = score([a,b], {'1':ref,'2':ref})
    assert summary['correct'] == 0 and summary['errors'] == 1 and summary['units'] == 2
    assert summary['matched'] == 1 and summary['localized'] == 0 and summary['readable'] == 2
    assert summary['tools_ok'] == 1 and summary['tools'] == 2
    assert summary['p95_ms'] == 20 and summary['tokens'] is None
    with pytest.raises(ValueError):
        score([a,a], {'1':ref})


def test_preflight_keeps_public_denominator_and_known_zero_cost():
    ref = dict(label='pass', applicability='not_applicable', case_name='scope', evidence=[dict(
        material_id='a', page_index=1, visible_facts=[dict(readable=True, text='A', bbox=[0,0,1,1])])])
    run = dict(unit='u', version='3.0', state='completed', tools=[], facts=[],
               prediction=dict(label='pass', applicability='not_applicable'),
               stats=dict(duration_ms=1, total_tokens=None, llm=dict(calls=0), vlm=dict(calls=0)))
    result = score([run], {'u': ref})
    assert result['tokens'] == 0 and result['correct'] == 1
    assert result['readable'] == 1 and result['inspected_readable'] == 0
