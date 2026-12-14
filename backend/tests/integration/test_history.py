import os
from datetime import date
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import api, persistence as db

pytestmark = pytest.mark.skipif('AUDIT_TEST_BUNDLE' not in os.environ, reason='requires migrated test PostgreSQL')


def test_archive_is_scoped_read_only_and_stable(monkeypatch):
    workspace = uuid4().hex
    monkeypatch.setattr(db, 'WORKSPACE', workspace)
    monkeypatch.setenv('AUDIT_API_TOKEN', 'history-test')
    ids = [uuid4().hex for _ in range(3)]
    for case_id in ids:
        db.create_case(case_id, date.today(), {'market':'Q'}, [{
            'case_id':case_id, 'position':0, 'page_index':1, 'material_id':'page',
            'role':'package_photos', 'sha256':'f'*64, 'object_key':'internal-only',
        }])
    with db.engine().begin() as conn:
        conn.execute(text('UPDATE cases SET created_at=NULL WHERE id=ANY(:ids)'), {'ids':ids[1:]})
    client = TestClient(api.app)
    path = '/api/cases/' + ids[0]
    assert client.get(path).status_code == client.get('/api/cases').status_code == 401
    client.headers['Authorization'] = 'Bearer history-test'
    first = client.get('/api/cases?size=1').json()
    assert first['has_more'] and first['items'][0]['case_id'] == ids[0]
    for page, case_id in enumerate(sorted(ids[1:], reverse=True), 2):
        item = client.get(f'/api/cases?size=1&page={page}').json()['items'][0]
        assert item['case_id'] == case_id and item['created_at'] is None
    for _ in range(2):
        detail = client.get(path)
        assert detail.json()['runs'] == [] and 'object_key' not in detail.text
        assert detail.json()['materials'][0]['sha256'] == 'f'*64
    monkeypatch.setattr(db, 'WORKSPACE', uuid4().hex)
    assert client.get(path).status_code == 404
    assert client.get('/api/cases').json()['items'] == []
