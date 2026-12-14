import json
import struct
import zlib

import pytest
from fastapi.testclient import TestClient

from app import api
from app.png import valid_png


def png(width=1, scan=b'\0\0'):
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    header = struct.pack('>IIBBBBB', width, 1, 8, 0, 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + chunk(b'IDAT', zlib.compress(scan))
            + chunk(b'IEND', b''))


def test_png_structure_dimensions_and_inflation():
    assert valid_png(png())
    for data in [png()[:-1], png()+b'x', png(0), png(8193), png(scan=b'\5\0'),
                 png(scan=b'\0'*1000000), png()[:40]+b'X'+png()[41:]]:
        assert not valid_png(data)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv('AUDIT_API_TOKEN', 'unit-test')
    return TestClient(api.app, headers={'Authorization':'Bearer unit-test'})


def post(client, ids, data):
    case = {'review_date':'2029-01-01', 'declaration':{}, 'materials':[
        {'material_id':i, 'role':'package_photos', 'page_index':1} for i in ids]}
    return client.post('/api/cases', data={'case':json.dumps(case)},
                       files=[('files', ('file.png', data, 'image/png')) for _ in ids])


def test_upload_rejects_fixture_mode_bad_mapping_and_invalid_bytes(client, monkeypatch):
    monkeypatch.setenv('AUDIT_VISION_MODE', 'scripted')
    assert post(client, ['a'], png()).status_code == 503
    assert post(client, ['a'], png()[:10]).status_code == 422
    assert post(client, ['a'], png()+bytes(api.MAX_IMAGE_BYTES)).status_code == 422
    assert post(client, ['a','a'], png()).status_code == 422
    assert post(client, [], png()).status_code == 422
    assert post(client, list('abcdefghi'), png()).status_code == 422


def test_partial_upload_cleanup(client, monkeypatch):
    attempted, removed = [], []
    def write(case_id, data):
        attempted.append(api.storage.png_key(case_id, data))
        if len(attempted) == 2:
            raise OSError('storage disconnected')
        return 'digest', attempted[-1]
    monkeypatch.setattr(api, 'require_upload_vision', lambda: None)
    monkeypatch.setattr(api.storage, 'ensure_bucket', lambda: None)
    monkeypatch.setattr(api.storage, 'put_png', write)
    monkeypatch.setattr(api.storage, 'remove_png', removed.append)
    assert post(client, ['a','b'], png()).status_code == 503
    assert len(attempted) == 2 and removed == [attempted[0]]


def test_compensate_unreferenced_only(client, monkeypatch):
    removed = []
    monkeypatch.setattr(api, 'require_upload_vision', lambda: None)
    monkeypatch.setattr(api.storage, 'ensure_bucket', lambda: None)
    monkeypatch.setattr(api.storage, 'put_png', lambda case, data: ('digest', api.storage.png_key(case,data)))
    monkeypatch.setattr(api.storage, 'remove_png', removed.append)
    monkeypatch.setattr(api.db, 'create_case', lambda *a: (_ for _ in ()).throw(OSError()))
    for used in (True, False):
        monkeypatch.setattr(api.db, 'unused_objects', lambda keys: set() if used else keys)
        assert post(client, ['a','b'], png()).status_code == 503
        assert len(removed) == int(not used)
