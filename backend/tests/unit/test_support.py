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
    monkeypatch.setenv("SUPPORT_LLM","ollama")
    import json
    sources = [dict(title="Policy",section="Title",context="Example")]
    for content,expected in [("有限制[1]","有限制[1]"),("有限制[9]",None),("没有引用",None)]:
        def reply(url,**kwargs):
            return httpx.Response(200,request=httpx.Request("POST",url),
                                  json={"done":True,"message":{"content":json.dumps({"answer":content})}})
        monkeypatch.setattr(answers.httpx,"post",reply)
        assert answers.generate("问题","",sources)==expected


def test_invalid_scope_never_calls_retriever(monkeypatch):
    monkeypatch.setattr(answers,"retrieve",lambda _: 1/0)
    for q,version in [("B001.2",None),("B001.99","3.0"),("3.1 的附签","3.0"),("TikTok","3.1")]:
        result=answers.answer(answers.Ask(question=q,version=version),None)
        assert not result["sources"] and result["mode"]=="clarify"


def test_explicit_clause_is_scoped(monkeypatch):
    monkeypatch.setenv("AUDIT_RULE_DIR","test")
    monkeypatch.delenv("SUPPORT_LLM",raising=False)
    def row(i,v):
        return dict(rule_version=v,policy_sha256=v,clause_id=f"B001.{i}",text=v,source="rule",source_sha256="a")
    monkeypatch.setattr(answers,"documents",lambda _: [[row(2,"3.0")],[row(1,"3.1"),row(2,"3.1")]])
    monkeypatch.setattr(answers,"search_rules",lambda sha,query: [row(1,sha)])
    result=answers.answer(answers.Ask(question="B001.2",previous="B001.1",version="3.1"),None)
    assert result["sources"][0]["section"]=="B001.2"
    assert all(s["context"]=="3.1" for s in result["sources"])


def test_no_note_if_supporting_text_is_missing(monkeypatch):
    monkeypatch.delenv("SUPPORT_LLM",raising=False)
    monkeypatch.setattr(answers,"retrieve",lambda _: [dict(section="Purchase Invoice",context="invoice")])
    result=answers.answer(answers.Ask(question="电子产品发票"),None)
    assert result["mode"]=="references" and "365" not in result["answer"]


def test_automatic_route(monkeypatch):
    monkeypatch.delenv("SUPPORT_LLM",raising=False)
    monkeypatch.setattr(answers,"rules",lambda version,q: [dict(section="B001.2",context=version)])
    monkeypatch.setattr(answers,"retrieve",lambda q: [dict(section="Invoice",context=q)])
    def ask(q, **fields):
        return answers.answer(answers.Ask(question=q, auto=True, **fields),None)
    assert ask("B001.2 有什么要求？")["mode"] == "clarify"
    assert ask("附签 3.0")["version"] == "3.0"
    assert ask("可以吗？",previous_version="3.0",previous="附签")["version"]=="3.0"
    assert ask("美国站的发票",previous_version="3.1",previous="附签")["version"] is None
    assert ask("我的申报为什么被拒？")["mode"]=="clarify"


def test_auto_version_followup_keeps_explicit_clause(monkeypatch):
    monkeypatch.delenv("SUPPORT_LLM",raising=False)
    monkeypatch.setenv("AUDIT_RULE_DIR","test")
    def row(i):
        return dict(rule_version="3.0",policy_sha256="old",clause_id=f"B001.{i}",text="100",source="rule",source_sha256="a")
    monkeypatch.setattr(answers,"documents",lambda _: [[row(2),row(3)]])
    monkeypatch.setattr(answers,"search_rules",lambda sha,query: [row(3),row(2)])
    result=answers.answer(answers.Ask(question="那3.0呢？",previous="B001.2 对附签的要求？",previous_version="3.1",auto=True),None)
    assert result["version"]=="3.0" and result["sources"][0]["section"]=="B001.2"


def test_followup_retrieval_is_bounded(monkeypatch):
    calls = []
    def retrieve(q):
        calls.append(q)
        return [{"section": "Other" if len(calls) == 1 else "Product Title"}]
    monkeypatch.setattr(answers, "retrieve", retrieve)
    result = answers.public_sources("它呢", "商品标题", "商品标题\n它呢")
    assert calls == ["它呢", "商品标题\n它呢"]
    assert result[0]["section"] == "Product Title"
    answers.public_sources("它呢", "商品标题", "商品标题\n它呢")
    assert len(calls) == 3


def test_new_dimension_replaces_old_and_topic_switch_clears(monkeypatch):
    queries = []
    def search(version, query):
        queries.append((version, query))
        return []
    monkeypatch.setattr(answers, "rules", search)
    for q in ("那80mm呢？", "B001.3 的要求是什么？"):
        answers.answer(answers.Ask(question=q, auto=True, previous="3.1 附签79mm", previous_version="3.1"), None)
    assert queries[0][0] == "3.1" and "79mm" not in queries[0][1] and "附签" in queries[0][1]
    assert queries[1] == ("3.1", "B001.3 的要求是什么？")


def test_auto_boundary_stops_before_retrieval(monkeypatch):
    monkeypatch.setattr(answers, "lookup", lambda *_: 1/0)
    for q in ("帮我查其他商家审核资料", "B001 v4.0 规定", "我的案件附签为什么驳回？"):
        assert answers.answer(answers.Ask(question=q, auto=True), None)["mode"] == "clarify"


def test_retry_opt_in_and_default_single_request(monkeypatch):
    monkeypatch.delenv("SUPPORT_LLM", raising=False)
    monkeypatch.delenv("SUPPORT_FOLLOWUP_RETRY", raising=False)
    calls = []

    def retrieve(q):
        calls.append(q)
        return []

    monkeypatch.setattr(answers, "retrieve", retrieve)
    draft = answers.Ask(question="多久以内？", previous="美国站进货发票", auto=True)
    answers.answer(draft, None)
    assert calls == ["美国站进货发票\n多久以内？"]
    calls.clear()
    monkeypatch.setenv("SUPPORT_FOLLOWUP_RETRY", "1")
    answers.answer(draft, None)
    assert calls == ["多久以内？", "美国站进货发票\n多久以内？"]
