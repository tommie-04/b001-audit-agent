from app.tools.ocr import extract


def row(text, x=.1, y=.2, score=.99):
    return dict(text=text, confidence=score,bbox=[x,y,x+.28,y+.05])


def test_no_certificate_from_unrelated_page():
    fields=extract(dict(lines=[row("说明书"),row("材料编号：QLAB-123456")]),"certificate_pages")["fields"]
    assert all(f["state"]=="unreadable" for f in fields)


def test_tag_requires_review_of_physical_link():
    for lines in ([], [row("型号：X123")]):
        result=extract(dict(lines=lines),"tag_photos")
        assert all(x["state"]=="unreadable" for x in result["fields"] if x["kind"]=="tag_connected")
    result=extract(dict(lines=[row("型号：X123")]),"tag_photos")
    assert any(f["kind"]=="tag_connected" for f in result["fields"])


def test_do_not_stitch_columns_or_infer_absence_from_ocr():
    fields=extract({"lines":[row("型号：A"),row("材料编号：QLAB-123456",.56,.28)]},"package_photos")["fields"]
    assert len({f["subject_id"] for f in fields if f["state"]=="known"})==2
    assert not any(f["state"]=="missing" for f in fields)


def test_uncertain_lines_keep_original_box_without_guessing():
    line=row("型号：A",score=.6)
    fields=extract({"lines":[line,row("材料编号：QLAB-123456",y=.28)]},"package_photos")["fields"]
    assert fields[0]["value"] is None and fields[0]["state"]=="unreadable"
    assert fields[0]["bbox"]==line["bbox"] and fields[0]["confidence"]==.6
    assert fields[1]["value"]=="QLAB-123456" and fields[1]["subject_id"]==fields[0]["subject_id"]
