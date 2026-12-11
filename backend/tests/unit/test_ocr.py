import pytest

from app.tools.ocr import extract


def test_unrecognized_document_title_does_not_support_certificate_values():
    scene = {"lines": [{"text": "说明书", "bbox": [.1, .1, .3, .13]},
                       {"text": "材料编号：QLAB-123456", "bbox": [.2, .3, .6, .36]}],
             "frames": [[.1, .25, .8, .4]], "links": []}
    assert all(field["state"] == "unreadable" for field in extract(scene, "certificate_pages")["fields"])


def test_tag_connection_requires_a_visible_path():
    scene = {"lines": [{"text": "包装资料 / 正面", "bbox": [.1, .01, .32, .08]},
                       {"text": "外包装", "bbox": [.1, .3, .25, .4]},
                       {"text": "型号：X123", "bbox": [.5, .22, .75, .28]}],
             "frames": [[.05, .1, .4, .9], [.45, .15, .86, .32]], "links": []}

    def connection():
        return next(f for f in extract(scene, "package_photos")["fields"] if f["kind"] == "tag_connected")
    assert connection()["state"] == "unreadable"
    scene["links"] = [[0, 1]]
    assert connection()["value"] is True
    assert connection()["bbox"] == pytest.approx([.05, .1, .86, .9])
