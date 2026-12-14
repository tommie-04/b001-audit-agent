import base64
import os
import pytest
from fastapi.testclient import TestClient
from app import api, intake
from app.tools import vlm

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv('AUDIT_API_TOKEN', 'intake-test')
    return TestClient(api.app, headers={'Authorization': 'Bearer intake-test'})


def test_intake_boundary(client, monkeypatch):
    monkeypatch.setenv('AUDIT_ALLOW_IMAGE_EGRESS', '0')
    for name in ['suggest', 'pdf']:
        url = '/api/intake/' + name
        assert client.post(url, files={'file': PNG}, headers={'Authorization': ''}).status_code == 401
        assert client.post(url, files={'file': b'bad'}).status_code == 422
    assert client.post('/api/intake/suggest', files={'file': PNG}).status_code == 503


def test_draft_does_not_accept_decisions(client, monkeypatch):
    draft = dict.fromkeys(intake.FIELDS)
    draft['category'] = '衣服'
    monkeypatch.setattr(vlm, 'request_json', lambda a,b,c,validate,**kw: validate(draft))
    response = client.post('/api/intake/suggest', files={'file': PNG})
    assert response.json() == {'category': '衣服'}
    assert response.headers['cache-control'] == 'no-store'
    draft['label'] = 'pass'
    assert client.post('/api/intake/suggest', files={'file': PNG}).status_code == 503


@pytest.mark.skipif(not os.getenv('AUDIT_PDF_BIN'), reason='Requires native renderer')
def test_pdf(client):
    def pdf(count):
        objects = ['<< /Type /Catalog /Pages 2 0 R >>',
                   f'<< /Type /Pages /Count {count} /Kids [{"3 0 R " * count}] >>',
                   '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 100] >>']
        data = '%PDF-1.4\n'
        offsets = []
        for index, obj in enumerate(objects, 1):
            offsets.append(len(data))
            data += f'{index} 0 obj\n{obj}\nendobj\n'
        offset = len(data)
        data += 'xref\n0 4\n0000000000 65535 f \n'
        data += ''.join(f'{n:010d} 00000 n \n' for n in offsets)
        return (data + f'trailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n{offset}\n%%EOF\n').encode()
    def post(data):
        return client.post('/api/intake/pdf', files={'file': data})
    assert post(b'%PDF-invalid').status_code == 422
    assert post(pdf(9)).status_code == 422
    pages = post(pdf(2)).json()['pages']
    assert len(pages) == 2 and all(intake.valid_png(base64.b64decode(p)) for p in pages)
