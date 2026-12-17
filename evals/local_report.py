"""Score closed runs only. Never use this module during evidence collection."""
import argparse
import json
import os
from collections import Counter
from pathlib import Path

import unicodedata

def overlap(a, b):
    if not a or not b:
        return 0
    def area(x):
        return max(0, x[2]-x[0]) * max(0, x[3]-x[1])
    inter = area([max(a[0],b[0]), max(a[1],b[1]), min(a[2],b[2]), min(a[3],b[3])])
    return inter / (area(a) + area(b) - inter) if inter else 0


def normalized(text):
    return unicodedata.normalize('NFKC', text).strip()


def tool_steps(events):
    # A retry has its own attempt or tool index. Replayed events are not new calls.
    calls = {}
    for e in events:
        if e["event_type"] not in ("tool_started", "tool_finished"):
            continue
        key = (e["attempt"], e["tool_index"], e["call_id"])
        if e["event_type"] == "tool_started":
            calls.setdefault(key, dict(round=e.get("round"), tool=e.get("tool"), ok=False,
                                       error="collection_incomplete", elapsed_ms=None))
        elif key in calls:
            calls[key].update(ok=bool(e.get("ok") and not e.get("error_code")),
                              error=e.get("error_code"), elapsed_ms=e.get("elapsed_ms"))
    return list(calls.values())


def evaluate(row, gold):
    events = row["events"]
    actual = row["result"]
    correct = actual["execution_status"]=="completed" and all(
        actual[key]==gold[key] for key in ("label","applicability"))
    steps = tool_steps(events)
    success, total = sum(s["ok"] for s in steps), len(steps)
    pages = {page["evidence_id"]:page for page in row["evidence"]}
    evidence, states = [], Counter()
    for fact in row["facts"]:
        page = pages[fact["evidence_ids"][0]]
        evidence.append(dict(page=page["page_index"], material=page["material_id"],
            field=fact["kind"],state=fact["state"], text=fact["observed_text"], box=fact["bbox"],
            confidence=fact["confidence"]))
        states[fact["state"]]+=1
    matched = located = readable = 0
    if pages:
        for page in gold["evidence"]:
            for fact in page.get("visible_facts",[]):
                if not fact["readable"]:
                    continue
                readable+=1
                hits=[e for e in evidence if e["page"]==page["page_index"] and e["material"]==page["material_id"]
                      and e["state"]=="known" and normalized(e["text"] or "")==normalized(fact["text"])]
                matched+=bool(hits)
                located+=any(overlap(e["box"],fact["bbox"])>=.5 for e in hits)
    for item in evidence:
        del item["material"]
    return dict(sample=gold["case_name"],version=row["version"],expected=gold["label"],
        expected_scope=gold["applicability"],actual=actual["label"],actual_scope=actual["applicability"],
        correct=correct,reason=actual["reason_code"],detail=actual["reason"],tools_ok=success,tools=total,
        steps=steps,readable=readable,matched=matched,localized=located,states=states,evidence=evidence,
        phase="执行失败" if actual["execution_status"]!="completed" else
              "预检" if not total else "取证与判定" if not correct else "已完成")


def report(batch, pack):
    profile=json.loads((batch/"profile.json").read_text())
    raw={mode:[json.loads(line) for line in (batch/(mode+".jsonl")).read_text().splitlines()]
         for mode in ("live","scripted")}
    refs={r["audit_unit_id"]:r for r in map(json.loads,
          (pack/"03_公开开发集/references/audit_gold.jsonl").read_text().splitlines()) if r["rule_id"]=="B001"}
    if len(refs)!=20 or any(len(rows)!=20 or {r["unit"] for r in rows}!=set(refs) for rows in raw.values()):
        raise ValueError("incomplete batch")
    for a,b in zip(*raw.values(),strict=True):
        if any(a[k]!=b[k] for k in ("unit","policy","version","pages","declaration","date")) or a["run"]==b["run"]:
            raise ValueError("unpaired inputs")
    groups={}
    for mode, rows in raw.items():
        results=[]
        for row in rows:
            events=row["events"]
            if row["result"]["run_id"] != row["run"] or any(e["run_id"] != row["run"] for e in events):
                raise ValueError("cross-run trace")
            if row["result"]["policy_sha256"] != row["policy"] or row["result"]["rule_version"] != row["version"]:
                raise ValueError("wrong policy")
            if events[0]["model_mode"]!=mode or events[0]["vision_mode"]!="ocr":
                raise ValueError("wrong strategy")
            if mode=="live" and any(e["event_type"]=="tool_started" for e in events) and not any(
                    e["event_type"]=="model_finished" and e.get("model")==profile["model"] for e in events):
                raise ValueError("missing scheduler evidence")
            results.append(evaluate(row,refs[row["unit"]]))
        groups[mode]=dict(results=results,units=len(results),**{
            k:sum(r[k] for r in results) for k in ("correct","tools_ok","tools","matched","localized","readable")})
    return dict(created=profile["created"],dataset=profile["dataset"],model=profile["model"],ocr=profile["ocr"],
                snapshot=profile["snapshot"],policies={r["version"]:r["policy"] for r in raw["live"]},groups=groups)


def rag(pack):
    import retrieval
    from support import CASES
    from support_benchmark import score, TEST
    from support_answers import CHECKS, check
    from app.support.index import ALIAS
    os.environ["AUDIT_RULE_DIR"]=str(pack/"01_规则包")
    scopes=retrieval.snapshot_scopes(pack/"01_规则包")
    questions=retrieval.read_questions(retrieval.QUESTIONS,scopes)
    ranking,agg=retrieval.quality(questions,scopes)
    result=[dict(name="审核规则 · Top 4 覆盖全部目标条款", question=q["query"],expected="、".join(r["gold"]),
                 actual="、".join(r["methods"]["hybrid"]["ranked"]),ok=r["methods"]["hybrid"]["recall_at_4"]==1)
            for q,r in zip(questions,ranking,strict=True)]
    for title,cases in (("客服章节 · 开发集",CASES),("客服章节 · 留出集",TEST)):
        for row in score(cases,ALIAS,"hybrid")["traces"]:
            result.append(dict(name=title,question=row["question"],expected=row["gold"][1],
                actual=" / ".join(h[1] for h in row["top"]),ok=bool(row["rank"])))
    os.environ["SUPPORT_LLM"]="off"
    for row in CHECKS:
        result.append(dict(name="引用与范围 · 离线回归",question=row[0],expected=row[3] or "澄清范围",
                           actual="核对关键词与来源",ok=check(row)))
    return dict(results=result,metrics=agg)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--pack",type=Path,required=True)
    parser.add_argument("--batch",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    result=report(args.batch,args.pack)
    for name,group in result["groups"].items():
        print(name,{k:v for k,v in group.items() if k!="results"},flush=True)
        print([(r["sample"],r["version"],r["expected"],r["actual"],r["reason"]) for r in group["results"] if not r["correct"]],flush=True)
    result["rag"]=rag(args.pack)
    args.output.parent.mkdir(exist_ok=True,parents=True)
    temp=args.output.with_suffix(".tmp")
    temp.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    temp.replace(args.output)
