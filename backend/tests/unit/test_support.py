from fastapi.testclient import TestClient
from app import api
from app.support import answers
from app.support.index import chunks


def test_parent_and_page():
    doc = dict(id="a",title="policy",url="source",retrieved="today",
               blocks=[("page","1"),("heading","Terms"),("text","A"*660+" except red"),
                       ("page","2"),("text","Other")])
    a,b,c = chunks(doc)
    assert a["parent"] == b["parent"] != c["parent"]
    assert "except red" in a["context"] and "Other" not in a["context"]
    assert c["page"] == 2


def test_support_access_and_scope(monkeypatch):
    monkeypatch.setenv("AUDIT_API_TOKEN","test")
    monkeypatch.delenv("SUPPORT_LLM",raising=False)
    monkeypatch.setattr(answers,"retrieve",lambda q:[dict(context=q)])
    client = TestClient(api.app)
    path = "/api/support/ask"
    data = {"question":"invoice","previous":"reseller"}
    assert client.post(path,json=data).status_code == 401
    client.headers["Authorization"]="Bearer test"
    out = client.post(path,json=data).json()
    assert out["mode"]=="references" and "reseller" in out["sources"][0]["context"]
    monkeypatch.setattr(api.db,"get_run",lambda _:dict(state="running"))
    assert client.post(path,json={**data,"run_id":"r"}).status_code == 409
    assert client.post(path,json={"question":"  "}).status_code == 422


def test_case_bound_to_policy(monkeypatch):
    monkeypatch.setenv("AUDIT_RULE_DIR","test")
    monkeypatch.delenv("SUPPORT_LLM",raising=False)
    def row(sha,version):
        return dict(policy_sha256=sha,rule_version=version,source="file",text=version,
                    clause_id="B001.2",source_sha256="digest")
    monkeypatch.setattr(answers,"documents",lambda _: [[row("old","3.0")],[row("new","3.1")]])
    monkeypatch.setattr(answers,"search_rules",lambda sha,q:[])
    run = dict(policy_sha256="old",version="3.0",result=dict(label="reject",reason="test",clause_ids=["B001.2"]))
    result = answers.answer(answers.Ask(question="为什么"),run)
    assert result["sources"][0]["context"]=="3.0" and result["sources"][0]["matched"]


def test_generation_rejects_unknown_citations(monkeypatch):
    import httpx
    monkeypatch.setenv("SUPPORT_LLM","bailian")
    monkeypatch.setenv("DASHSCOPE_API_KEY","fixture")
    sources = [dict(title="Policy",section="Title",context="Example")]
    for content,expected in [("有限制[1]","有限制[1]"),("有限制[9]",None),("没有引用",None)]:
        def reply(url,**kwargs):
            return httpx.Response(200,request=httpx.Request("POST",url),
                                  json={"choices":[{"message":{"content":content}}]})
        monkeypatch.setattr(answers.httpx,"post",reply)
        assert answers.generate("问题","",sources)==expected
