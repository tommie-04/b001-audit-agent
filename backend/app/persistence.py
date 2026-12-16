import json
import os
from functools import lru_cache
from uuid import uuid4

from sqlalchemy import create_engine, text

from app import trace
from app.tools import ocr
from app.contracts import AuditInput, Evidence, Fact
from app.rules.registry import B001Policy

WORKSPACE = "demo"
TERMINAL = frozenset({"completed", "error"})


class ScopeError(ValueError):
    pass


def as_json(value):
    return json.dumps(value, ensure_ascii=False)


@lru_cache
def engine():
    return create_engine(os.environ["AUDIT_DATABASE_URL"], pool_pre_ping=True)


def _event(db, run_id, name, data):
    seq, attempt, stamp, created = db.execute(text("""UPDATE audit_runs SET next_seq=next_seq+1 WHERE id=:id
        RETURNING next_seq,attempt,clock_timestamp(),created_at"""), {"id": run_id}).one()
    elapsed = round((stamp-created).total_seconds()*1000, 3) if created else None
    if name == 'attempt_interrupted':
        attempt -= 1
    data = trace.event(run_id, seq, name, data, attempt, stamp, elapsed)
    db.execute(text("INSERT INTO run_events VALUES (:id,:seq,:event,CAST(:data AS jsonb))"),
               {"id": run_id, "seq": seq, "event": name, "data": as_json(data)})


def case_history(case_id=None, page=1, size=20, merchant=None):
    params = dict(merchant=merchant, workspace=WORKSPACE, id=case_id, limit=size+1, offset=(page-1)*size)
    with engine().connect() as db:
        rows = db.execute(text('''
            SELECT id AS case_id, merchant_id, parent_run_id, created_at, review_date, declaration, source,
                   (SELECT shop_name FROM merchants WHERE id=cases.merchant_id) AS shop_name
            FROM cases WHERE workspace=:workspace AND (CAST(:merchant AS text) IS NULL OR merchant_id=:merchant) AND (CAST(:id AS text) IS NULL OR id=:id)
            ORDER BY created_at DESC NULLS LAST, id DESC LIMIT :limit OFFSET :offset
        '''), params).mappings().all()
        items = {r['case_id']: dict(r, runs=[]) for r in rows[:size]}
        if items:
            runs = db.execute(text('''
                SELECT case_id, a.id AS run_id, version AS rule_version, state, policy_sha256, a.created_at,
                       result->>'label' AS label, result->>'applicability' AS applicability,
                       result->>'reason' AS reason, v.decision, v.origin
                FROM audit_runs a LEFT JOIN manual_reviews v ON v.run_id=a.id WHERE workspace=:workspace AND case_id=ANY(:ids)
                ORDER BY version, a.created_at DESC NULLS LAST, a.id DESC
            '''), dict(workspace=WORKSPACE, ids=list(items))).mappings()
            for run in runs:
                items[run['case_id']]['runs'].append(dict(run))
        if case_id is not None:
            if not items:
                raise LookupError('case_not_found')
            materials = _materials(db, case_id)
            return dict(items[case_id], materials=[{k: m[k] for k in ('material_id', 'role', 'page_index', 'sha256')} for m in materials])
        return dict(items=list(items.values()), page=page, has_more=len(rows)>size)


def case_source(case_id):
    with engine().connect() as db:
        return db.execute(text('SELECT source FROM cases WHERE id=:id AND workspace=:workspace'),
                          dict(id=case_id, workspace=WORKSPACE)).scalar_one_or_none()


def unused_objects(keys):
    with engine().connect() as db:
        used = db.execute(text('SELECT object_key FROM materials WHERE object_key=ANY(:keys)'),
                          dict(keys=list(keys))).scalars()
        return keys.difference(used)


def create_case(case_id, review_date, declaration, materials, source=None, merchant=None, parent=None):
    with engine().begin() as db:
        db.execute(text("INSERT INTO cases (id,workspace,review_date,declaration,source,merchant_id,parent_run_id) VALUES (:id,:workspace,:date,CAST(:declaration AS jsonb),:source,:merchant,:parent)"),
                   {"id": case_id, "merchant":merchant, "parent":parent, "source": source, "workspace": WORKSPACE, "date": review_date, "declaration": as_json(declaration)})
        if materials:
            db.execute(text("INSERT INTO materials VALUES (:case_id,:material_id,:page_index,:position,:role,:sha256,:object_key)"), materials)


def run_summary(run, materials):
    return {
        "run_id": run["id"], "case_id": run["case_id"], "rule_version": run["version"],
        "policy_sha256": run["policy_sha256"], "material_sha256s": [m["sha256"] for m in materials],
    }


def enqueue(db, run_id, version, sha):
    db.execute(text("INSERT INTO outbox (run_id) VALUES (:id)"), {"id": run_id})
    mode = os.getenv('AUDIT_VISION_MODE') or 'scripted'
    _event(db, run_id, "run_created", {
        "rule_version": version, "policy_sha256": sha, "vision_mode": mode,
        "vision_profile_sha256": trace.digest(ocr.PROFILE) if mode == 'ocr' else None,
        "model_mode": os.getenv("AUDIT_MODEL_MODE", "scripted"),
    })
    _event(db, run_id, "queued", {"rule_version": version, "policy_sha256": sha})


def create_run(case_id, idem_key, policy):
    with engine().begin() as db:
        case = db.execute(text("SELECT id FROM cases WHERE id=:id AND workspace=:workspace"),
                          {"id": case_id, "workspace": WORKSPACE}).first()
        if not case:
            raise LookupError("case_not_found")
        db.execute(text("""INSERT INTO policy_artifacts VALUES (:sha,:version,CAST(:body AS jsonb))
                            ON CONFLICT DO NOTHING"""),
                   {"sha": policy.sha256, "version": policy.version, "body": policy.model_dump_json()})
        run = db.execute(text("""INSERT INTO audit_runs (id,case_id,workspace,version,policy_sha256,idem_key)
            VALUES (:id,:case_id,:workspace,:version,:sha,:idem) ON CONFLICT (workspace,idem_key) DO NOTHING
            RETURNING *"""), {"id": uuid4().hex, "case_id": case_id, "workspace": WORKSPACE,
                              "version": policy.version, "sha": policy.sha256, "idem": idem_key}).mappings().one_or_none()
        if run is None:
            run = db.execute(text("SELECT * FROM audit_runs WHERE workspace=:workspace AND idem_key=:idem"),
                             {"workspace": WORKSPACE, "idem": idem_key}).mappings().one()
            if (run["case_id"], run["version"]) != (case_id, policy.version):
                raise ScopeError("idempotency_conflict")
        else:
            enqueue(db, run["id"], policy.version, policy.sha256)
        return run_summary(run, _materials(db, case_id))


def _materials(db, case_id):
    return db.execute(text("SELECT * FROM materials WHERE case_id=:id ORDER BY position"), {"id": case_id}).mappings().all()


def get_run(run_id):
    with engine().connect() as db:
        row = db.execute(text("SELECT * FROM audit_runs WHERE id=:id AND workspace=:workspace"),
                         {"id": run_id, "workspace": WORKSPACE}).mappings().one_or_none()
        if row is None:
            raise LookupError("run_not_found")
        return dict(row)


def load_input(run):
    with engine().connect() as db:
        case = db.execute(text("SELECT * FROM cases WHERE id=:id"), {"id": run["case_id"]}).mappings().one()
        materials = _materials(db, run["case_id"])
        policy = db.execute(text("SELECT body FROM policy_artifacts WHERE sha256=:sha"),
                            {"sha": run["policy_sha256"]}).scalar_one()
    task = AuditInput(
        case_id=run["case_id"], run_id=run["id"], rule_id="B001", rule_version=run["version"],
        policy_sha256=run["policy_sha256"], review_date=case["review_date"], declaration=case["declaration"],
        materials=[{key: m[key] for key in ("material_id", "role", "page_index", "sha256")} for m in materials],
    )
    return task, B001Policy.model_validate(policy)


def material_for(run, material_id, page_index=None):
    with engine().connect() as db:
        rows = _materials(db, run["case_id"])
    matches = [dict(m) for m in rows if m["material_id"] == material_id and (page_index is None or m["page_index"] == page_index)]
    if len(matches) != 1:
        raise ScopeError("scope_forbidden")
    return matches[0]


def read_events(run_id, after):
    with engine().connect() as db:
        return db.execute(text("SELECT seq,event,data FROM run_events WHERE run_id=:id AND seq>:seq ORDER BY seq LIMIT 100"),
                          {"id": run_id, "seq": after}).mappings().all()


def launch_profile(run):
    with engine().connect() as db:
        return db.execute(text("""SELECT data FROM run_events WHERE run_id=:id AND seq=1
                                 AND event='run_created'"""), {"id": run["id"]}).scalar() or {}


def trace_rows(run):
    with engine().connect() as db:
        return db.execute(text("""SELECT seq,event,data FROM run_events WHERE run_id=:id AND seq<=:seq
                                ORDER BY seq"""), {'id':run['id'],'seq':run['next_seq']}).mappings().all()


def claim(run_id):
    with engine().begin() as db:
        run = db.execute(text("""UPDATE audit_runs SET attempt=attempt+1,
            lease_until=now() + interval '140 seconds',
            state=CASE WHEN state='evidence_ready' THEN state ELSE 'collecting' END
            WHERE id=:id AND state NOT IN ('completed','error')
              AND (lease_until IS NULL OR lease_until<now()) RETURNING *"""), {"id": run_id}).mappings().one_or_none()
        if run:
            if run['attempt'] > 1:
                _event(db, run_id, 'attempt_interrupted', {'error_code':'lease_expired'})
            _event(db, run_id, 'attempt_started', {'stage':run['state'], 'rule_version':run['version'],
                'policy_sha256':run['policy_sha256'], 'model_mode':os.getenv('AUDIT_MODEL_MODE','scripted'),
                'vision_mode':os.getenv('AUDIT_VISION_MODE') or 'scripted',
                'embedding_mode':os.getenv('AUDIT_EMBEDDING_MODE') or os.getenv('AUDIT_MODEL_MODE','scripted')})
            if run['state'] == 'evidence_ready':
                source = db.execute(text('SELECT max(attempt) FROM evidence WHERE run_id=:id AND id=ANY(:ids)'),
                                    {'id':run_id,'ids':run['evidence_ids']}).scalar()
                _event(db, run_id, 'checkpoint_restored', {'source':'checkpoint','source_attempt':source,
                                                           'evidence_ids':run['evidence_ids']})
        return dict(run) if run else None


def _owned(db, run):
    current = db.execute(text("SELECT attempt,state,lease_until>now() AS valid FROM audit_runs WHERE id=:id FOR UPDATE"),
                         {"id": run["id"]}).mappings().one()
    if current["attempt"] != run["attempt"] or current["state"] in TERMINAL or not current["valid"]:
        raise ScopeError("stale_attempt")


def append_event(run, name, data):
    with engine().begin() as db:
        _owned(db, run)
        _event(db, run["id"], name, data)


def _inspection(db, run, tool_call_id, material_id, page_index):
    row = db.execute(text("""SELECT body,facts FROM evidence WHERE run_id=:run_id AND attempt=:attempt
                             AND tool_call_id=:tool AND item_no=0"""),
                     {"run_id": run["id"], "attempt": run["attempt"], "tool": tool_call_id}).mappings().one_or_none()
    if row is None:
        return None
    evidence = Evidence.model_validate(row["body"])
    if (evidence.material_id, evidence.page_index) != (material_id, page_index):
        raise ScopeError("tool_call_conflict")
    return evidence, [Fact.model_validate(entry) for entry in row["facts"]]


def previous_inspection(run, tool_call_id, material_id, page_index):
    with engine().begin() as db:
        _owned(db, run)
        return _inspection(db, run, tool_call_id, material_id, page_index)


def save_evidence(run, tool_call_id, item: Evidence, facts):
    with engine().begin() as db:
        _owned(db, run)
        # The run-row lock serializes concurrent completions of the same call.
        previous = _inspection(db, run, tool_call_id, item.material_id, item.page_index)
        if previous is not None:
            return previous
        db.execute(text("""INSERT INTO evidence VALUES (:id,:run_id,:attempt,:tool,0,CAST(:body AS jsonb),CAST(:facts AS jsonb))"""),
                   {"id": item.evidence_id, "run_id": run["id"], "attempt": run["attempt"], "tool": tool_call_id,
                    "body": item.model_dump_json(), "facts": as_json([fact.model_dump(mode="json") for fact in facts])})
        return item, facts


def load_evidence(run, evidence_ids):
    ids = list(dict.fromkeys(evidence_ids))
    with engine().connect() as db:
        records = db.execute(text("SELECT * FROM evidence WHERE run_id=:run AND id=ANY(:ids)"),
                             {"run": run["id"], "ids": ids}).mappings().all()
    by_id = {record["id"]: record for record in records}
    checkpoint_ids = set(run["evidence_ids"] or ()) if run["state"] in TERMINAL | {"evidence_ready"} else set()
    if any(item not in by_id or (item not in checkpoint_ids and by_id[item]["attempt"] != run["attempt"]) for item in ids):
        raise ScopeError("invalid_evidence")
    facts = [Fact.model_validate(fact) for item in ids for fact in by_id[item]["facts"]]
    evidence = [Evidence.model_validate(by_id[item]["body"]) for item in ids]
    return facts, evidence


def checkpoint(run, ids):
    with engine().begin() as db:
        _owned(db, run)
        db.execute(text("UPDATE audit_runs SET state='evidence_ready',evidence_ids=CAST(:ids AS jsonb) WHERE id=:id"),
                   {"id": run["id"], "ids": as_json(ids)})
        _event(db, run["id"], "evidence_ready", {"evidence_ids": ids})


def finish(run, result):
    with engine().begin() as db:
        _owned(db, run)
        db.execute(text("UPDATE audit_runs SET state=:state,result=CAST(:result AS jsonb),lease_until=NULL WHERE id=:id"),
                   {"state": result.execution_status, "result": result.model_dump_json(), "id": run["id"]})
        _event(db, run["id"], result.execution_status, result.model_dump(mode='json'))
        from app.portal import finished
        finished(db,run,result)
