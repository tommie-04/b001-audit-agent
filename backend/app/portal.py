"""Human decisions and customer service. Events commit with the business change."""
import asyncio
import json
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, StringConstraints
from sqlalchemy import text

from app import persistence as db
from app.accounts import Access, check_case, require

router = APIRouter(prefix="/api/portal")
Body = Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=1000)]


class Message(BaseModel):
    body: Body


class Ticket(Message):
    category: Literal["申报与补件","审核结果","技术问题","规则咨询"]
    case_id: str | None = None


class Decision(Message):
    decision: Literal["pass","reject","supplement"]


def rows(c, sql, **params):
    return [dict(r) for r in c.execute(text(sql),params).mappings()]


def operation(c, user, action, target, **detail):
    c.execute(text("""INSERT INTO operation_logs(operator_id,action,target_id,detail)
      VALUES (:u,:action,:target,CAST(:detail AS jsonb))"""),
      dict(u=user["id"],action=action,target=target,detail=db.as_json(detail)))


def notify(c, merchant, kind, target, content):
    # Serialize sequence allocation until commit so Last-Event-ID cannot skip earlier writes.
    c.execute(text("SELECT pg_advisory_xact_lock(912350)"))
    c.execute(text("""INSERT INTO notifications(user_id,kind,target_id,content)
      SELECT u.id,:kind,:target,:content FROM users u LEFT JOIN merchants m ON m.user_id=u.id
      WHERE u.active AND ((CAST(:merchant AS text) IS NULL AND u.role='reviewer') OR m.id=:merchant)"""),
      dict(merchant=merchant,kind=kind,target=target,content=content))


def finished(c, run, result):
    owner = c.execute(text("SELECT merchant_id FROM cases WHERE id=:id"),dict(id=run["case_id"])).scalar()
    if result.label=="ambiguous":
        c.execute(text("""INSERT INTO manual_reviews(id,run_id,origin) VALUES(:r,:r,'ambiguous')
          ON CONFLICT(run_id) DO NOTHING"""), dict(r=run["id"]))
    if owner:
        status = {"pass":"通过","reject":"驳回","ambiguous":"待人工复核"}.get(result.label,"执行异常")
        if result.applicability=="not_applicable":
            status="规则不适用"
        notify(c,owner,"audit",run["case_id"],f"B001 {run['version']} 初审 · {status}")
        if result.label in ("ambiguous",None):
            notify(c,None,"review" if result.label else "error",run["id"],f"{owner} · {status}")


@router.get("/merchants")
def merchants(access: Access):
    require(access,"reviewer")
    with db.engine().connect() as c:
        return rows(c,"""SELECT m.*,u.username,
         (SELECT count(*) FROM cases WHERE merchant_id=m.id AND workspace=:w) AS submissions,
         (SELECT count(*) FROM support_tickets WHERE merchant_id=m.id) AS tickets,
         (SELECT count(*) FROM audit_runs a JOIN cases k ON k.id=a.case_id
          WHERE k.merchant_id=m.id AND a.workspace=:w AND a.result->>'label'='reject') AS rejects
         FROM merchants m JOIN users u ON u.id=m.user_id ORDER BY m.id""",w=db.WORKSPACE)


RUNS = """SELECT a.id run_id,a.case_id,a.version,a.policy_sha256,a.state,a.created_at,a.result,
 k.merchant_id,k.declaration,k.review_date,k.declaration->>'declared_model' model,k.parent_run_id,m.shop_name,
 v.origin,v.appeal,v.reviewer_id,u.name reviewer_name,v.decision,v.reason,v.decided_at
 FROM audit_runs a JOIN cases k ON k.id=a.case_id LEFT JOIN merchants m ON m.id=k.merchant_id
 LEFT JOIN manual_reviews v ON v.run_id=a.id LEFT JOIN users u ON u.id=v.reviewer_id WHERE a.workspace=:w AND k.workspace=:w"""


@router.get("/records")
def records(access: Access, queue: Literal["all","pending","errors"]="all",merchant: str | None=None,
            case_id: str | None=None):
    owner = access["merchant_id"] or merchant
    sql = RUNS
    args = dict(w=db.WORKSPACE)
    if owner:
        sql += " AND k.merchant_id=:owner"
        args["owner"]=owner
    if case_id:
        sql += " AND a.case_id=:case"
        args["case"]=case_id
    if queue=="pending":
        sql += " AND v.id IS NOT NULL AND v.decision IS NULL"
    if queue=="errors":
        sql += " AND a.state='error' AND NOT EXISTS(SELECT 1 FROM audit_runs b WHERE b.case_id=a.case_id AND b.version=a.version AND b.created_at>a.created_at)"
    with db.engine().connect() as c:
        return rows(c,sql+" ORDER BY a.created_at DESC NULLS LAST,a.id",**args)


def locked_run(c, run_id):
    result = rows(c,RUNS+" AND a.id=:r FOR UPDATE OF a",w=db.WORKSPACE,r=run_id)
    if not result:
        raise HTTPException(404,"run_not_found")
    return result[0]


@router.post("/appeals/{run_id}")
def appeal(run_id: str, data: Message, access: Access):
    require(access,"merchant")
    with db.engine().begin() as c:
        run = locked_run(c,run_id)
        if run["merchant_id"]!=access["merchant_id"]:
            raise HTTPException(404,"run_not_found")
        if run["state"]!="completed" or run["result"]["label"]!="reject":
            raise HTTPException(409,"not_appealable")
        if not c.execute(text("""INSERT INTO manual_reviews(id,run_id,origin,appeal)
          VALUES(:r,:r,'appeal',:body) ON CONFLICT(run_id) DO NOTHING RETURNING id"""),
          dict(r=run_id,body=data.body)).scalar():
            raise HTTPException(409,"already_appealed")
        operation(c,access,"appeal",run_id)
        notify(c,None,"review",run_id,run["merchant_id"]+" · 新的审核申诉")
    return {"ok":True}


@router.post("/reviews/{run_id}")
def decide(run_id: str, data: Decision, access: Access):
    require(access,"reviewer")
    with db.engine().begin() as c:
        run = locked_run(c,run_id)
        if not c.execute(text("""UPDATE manual_reviews SET decision=:d,reason=:body,decided_at=now(),reviewer_id=:u
          WHERE run_id=:r AND decision IS NULL RETURNING id"""),
          dict(d=data.decision,body=data.body,u=access["id"],r=run_id)).scalar():
            raise HTTPException(409,"review_not_pending")
        operation(c,access,"review",run_id,decision=data.decision)
        if run["merchant_id"]:
            label = {"pass":"通过","reject":"驳回","supplement":"待补件"}[data.decision]
            notify(c,run["merchant_id"],"decision",run["case_id"],f"人工复核 · {label} · {data.body[:80]}")
    return {"ok":True}


@router.post("/retry/{run_id}")
def retry(run_id: str, access: Access):
    require(access,"reviewer")
    with db.engine().begin() as c:
        run = locked_run(c,run_id)
        if run["state"]!="error":
            raise HTTPException(409,"not_failed")
        key = uuid4().hex
        created = c.execute(text("""INSERT INTO audit_runs(id,case_id,workspace,version,policy_sha256,idem_key)
          SELECT :new,case_id,workspace,version,policy_sha256,'retry:'||id FROM audit_runs WHERE id=:r
          ON CONFLICT(workspace,idem_key) DO NOTHING RETURNING id"""),dict(new=key,r=run_id)).scalar()
        if not created:
            raise HTTPException(409,"already_retried")
        db.enqueue(c,key,run["version"],run["policy_sha256"])
        operation(c,access,"retry",run_id,new_run=key)
    return {"run_id":key}


def thread(c,access,tid):
    data = rows(c,"""SELECT t.*,v.id conversation_id FROM support_tickets t JOIN conversations v
      ON v.ticket_id=t.id WHERE t.id=:t FOR UPDATE OF t""",t=tid)
    if not data or (access["merchant_id"] and access["merchant_id"]!=data[0]["merchant_id"]):
        raise HTTPException(404,"ticket_not_found")
    if data[0]["status"]=="closed":
        raise HTTPException(409,"ticket_closed")
    return data[0]


def message(c, cid, user, body, detail=None):
    c.execute(text("""INSERT INTO messages(conversation_id,user_id,sender,body,detail)
      VALUES(:id,:uid,:role,:body,CAST(:detail AS jsonb))"""),
      dict(id=cid,uid=user["id"] if user else None,role=user["role"] if user else "assistant",
           body=body,detail=db.as_json(detail)))
    c.execute(text("UPDATE conversations SET updated_at=now() WHERE id=:id"),dict(id=cid))


@router.post("/tickets")
def new_ticket(data: Ticket, access: Access):
    require(access,"merchant")
    if data.case_id:
        check_case(access,data.case_id)
    tid,cid = uuid4().hex,uuid4().hex
    with db.engine().begin() as c:
        args = dict(t=tid,id=cid,m=access["merchant_id"],case=data.case_id,cat=data.category,title=data.body[:64])
        c.execute(text("""INSERT INTO support_tickets(id,merchant_id,case_id,category,subject)
         VALUES(:t,:m,:case,:cat,:title)"""),args)
        c.execute(text("""INSERT INTO conversations(id,merchant_id,ticket_id,title,scope)
         VALUES(:id,:m,:t,:title,'human')"""),args)
        message(c,cid,access,data.body)
        operation(c,access,"ticket_open",tid)
        notify(c,None,"ticket",tid,access["merchant_id"]+" · "+data.category)
    return {"id":tid}


@router.post("/tickets/{tid}/reply")
def reply(tid: str, data: Message, access: Access):
    with db.engine().begin() as c:
        t = thread(c,access,tid)
        message(c,t["conversation_id"],access,data.body)
        status = "open" if access["merchant_id"] else "answered"
        c.execute(text("UPDATE support_tickets SET status=:s,updated_at=now() WHERE id=:t"),dict(s=status,t=tid))
        operation(c,access,"message",tid)
        notify(c,None if access["merchant_id"] else t["merchant_id"],"ticket",tid,
               ("商家追问" if access["merchant_id"] else "客服回复")+" · "+t["subject"])
    return {"ok":True}


@router.post("/tickets/{tid}/close")
def close(tid: str, access: Access):
    require(access,"reviewer")
    with db.engine().begin() as c:
        t = thread(c,access,tid)
        c.execute(text("UPDATE support_tickets SET status='closed',updated_at=now() WHERE id=:t"),dict(t=tid))
        operation(c,access,"ticket_close",tid)
        notify(c,t["merchant_id"],"ticket",tid,"已解决 · "+t["subject"])
    return {"ok":True}


@router.get("/threads")
def threads(access: Access):
    sql = """SELECT v.id,v.title,v.scope,v.run_id,v.updated_at created,v.merchant_id,m.shop_name,
      v.ticket_id,coalesce(t.case_id,a.case_id) case_id,t.status,t.category,t.created_at,k.declaration,k.review_date,
      (SELECT coalesce(jsonb_agg(jsonb_build_object('id',l.id,'time',l.created_at,
        'actor',u.name,'action',l.action) ORDER BY l.id),'[]'::jsonb)
        FROM operation_logs l LEFT JOIN users u ON u.id=l.operator_id WHERE l.target_id=t.id) events,
      jsonb_agg(jsonb_build_object('id',b.id,'sender',b.sender,'body',b.body,'detail',b.detail,
        'created',b.created_at) ORDER BY b.id) messages
      FROM conversations v JOIN merchants m ON m.id=v.merchant_id JOIN messages b ON b.conversation_id=v.id
      LEFT JOIN audit_runs a ON a.id=v.run_id LEFT JOIN support_tickets t ON t.id=v.ticket_id
      LEFT JOIN cases k ON k.id=coalesce(t.case_id,a.case_id) AND k.merchant_id=v.merchant_id WHERE """
    sql += "v.ticket_id IS NOT NULL" if access["role"]=="reviewer" else "v.merchant_id=:m"
    with db.engine().connect() as c:
        return rows(c,sql+" GROUP BY v.id,m.shop_name,t.id,a.case_id,k.id ORDER BY v.updated_at DESC",m=access["merchant_id"])


def save_chat(user, draft, result):
    scope = "case" if draft.run_id else draft.version or ("auto" if draft.auto else "public")
    cid = draft.conversation_id or uuid4().hex
    with db.engine().begin() as c:
        args = dict(id=cid,m=user["merchant_id"],r=draft.run_id,s=scope,title=draft.question[:64])
        if draft.conversation_id:
            if not c.execute(text("""SELECT id FROM conversations WHERE id=:id AND merchant_id=:m
                AND ticket_id IS NULL AND scope=:s AND run_id IS NOT DISTINCT FROM CAST(:r AS text) FOR UPDATE"""),args).scalar():
                raise HTTPException(404,"conversation_not_found")
        else:
            c.execute(text("""INSERT INTO conversations(id,merchant_id,scope,run_id,title)
                VALUES(:id,:m,:s,:r,:title)"""),args)
        message(c,cid,user,draft.question)
        message(c,cid,None,result["answer"],result)
    return dict(result,conversation_id=cid)


@router.get("/notifications")
def notifications(access: Access):
    with db.engine().connect() as c:
        return rows(c, """SELECT n.*, m.shop_name, k.declaration, k.review_date, m.id merchant_id
          FROM notifications n
          LEFT JOIN support_tickets t ON n.kind='ticket' AND t.id=n.target_id
          LEFT JOIN audit_runs a ON n.kind IN ('review','error') AND a.id=n.target_id
          LEFT JOIN cases k ON k.id=CASE WHEN n.kind IN ('audit','decision') THEN n.target_id
              ELSE coalesce(t.case_id,a.case_id) END
          LEFT JOIN merchants m ON m.id=coalesce(t.merchant_id,k.merchant_id)
          WHERE n.user_id=:u ORDER BY n.id DESC LIMIT 50""",u=access["id"])


@router.post("/notifications/{nid}/read")
def mark(nid: int,access: Access):
    with db.engine().begin() as c:
        c.execute(text("UPDATE notifications SET read_at=now() WHERE id=:id AND user_id=:u"),dict(id=nid,u=access["id"]))
    return {"ok":True}


def changes(uid,after):
    with db.engine().connect() as c:
        return rows(c,"SELECT id,kind FROM notifications WHERE user_id=:u AND id>:a ORDER BY id LIMIT 100",u=uid,a=after)


@router.get("/stream")
def stream(access: Access,last_event_id: Annotated[int,Header(ge=0)]=0):
    async def events():
        after = last_event_id
        for i in range(120):
            data = await asyncio.to_thread(changes,access["id"],after)
            if data:
                after = data[-1]["id"]
                yield f"id: {after}\nevent: refresh\ndata: {json.dumps(data[-1])}\n\n"
            elif i%15==0:
                yield ": keepalive\n\n"
            await asyncio.sleep(1)
    return StreamingResponse(events(),media_type="text/event-stream",headers={"Cache-Control":"no-store","X-Accel-Buffering":"no"})
