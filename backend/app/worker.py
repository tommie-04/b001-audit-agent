import logging
import time
from uuid import uuid4

from redis.exceptions import ConnectionError as RedisConnectionError, TimeoutError as RedisTimeoutError, RedisError, ResponseError
from sqlalchemy.exc import SQLAlchemyError

from app import persistence as db
from app.contracts import AuditResult
from app.dispatch import GROUP, STREAM, connect
from app.pi_client import CollectionError, collect
from app.rules.b001 import evaluate_b001, preflight_b001

LOGGER = logging.getLogger(__name__)


def process(redis, message_id, fields):
    run_id = fields["run_id"]
    run = db.claim(run_id)
    if run is None:
        if db.get_run(run_id)["state"] in db.TERMINAL:
            redis.xack(STREAM, GROUP, message_id)
        return
    try:
        task, policy = db.load_input(run)
        start = time.perf_counter()
        result = preflight_b001(task, policy)
        decision_ms = (time.perf_counter()-start)*1000
        preflight = result is not None
        db.append_event(run, 'preflight_finished', {'preflight':preflight, 'elapsed_ms':decision_ms,
            'rule_version':task.rule_version, 'applicability':result.applicability if result else 'applicable'})
        if result is None:
            resuming = run["state"] == "evidence_ready"
            if resuming:
                ids = run["evidence_ids"]
            else:
                ids = collect(run, task) if task.materials else []
            facts, evidence = db.load_evidence(run, ids)
            expected_pages = {(item.material_id, item.page_index) for item in task.materials}
            observed_pages = {(item.material_id, item.page_index) for item in evidence}
            if expected_pages != observed_pages:
                raise CollectionError("collection_incomplete")
            if not resuming:
                db.checkpoint(run, ids)
            start = time.perf_counter()
            result = evaluate_b001(task, facts, evidence, policy)
            decision_ms = (time.perf_counter()-start)*1000
        size = task.declaration.package_longest_edge_mm
        db.append_event(run, 'rule_decided', result.model_dump(mode='json') | {
            'elapsed_ms':decision_ms, 'preflight':preflight, 'threshold_mm':float(policy.tag_threshold_mm),
            'below_threshold':size < policy.tag_threshold_mm if size is not None and 'B001.2' in result.clause_ids else None})
    except db.ScopeError as exc:
        if str(exc) == "stale_attempt":
            return
        result = failed(run, "invalid_evidence")
    except CollectionError as exc:
        result = failed(run, str(exc))
    except (TypeError, ValueError, LookupError):
        result = failed(run, "audit_execution_error")
    try:
        db.finish(run, result)
    except db.ScopeError:
        return
    redis.xack(STREAM, GROUP, message_id)


def failed(run, code):
    return AuditResult(
        run_id=run["id"], rule_id="B001", rule_version=run["version"], policy_sha256=run["policy_sha256"],
        execution_status="error", label=None, applicability=None, reason_code=code,
        reason="审核运行发生执行错误。", trace_id=run["id"], error_code=code,
    )


def ensure_group(redis):
    try:
        redis.xgroup_create(STREAM, GROUP, id="0", mkstream=True)
    except ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise


def main():
    redis = connect()
    consumer = uuid4().hex[:12]
    ready = False
    cursor = "0-0"
    while True:
        try:
            if not ready:
                ensure_group(redis)
                ready = True
            cursor, recovered, _ = redis.xautoclaim(STREAM, GROUP, consumer, min_idle_time=145_000, start_id=cursor, count=1)
            if not recovered:
                batches = redis.xreadgroup(GROUP, consumer, {STREAM: ">"}, count=1, block=1000)
                recovered = [message for _, messages in batches for message in messages]
        except (RedisConnectionError, RedisTimeoutError) as exc:
            LOGGER.warning("Redis consumer reconnecting after %s", type(exc).__name__)
            time.sleep(1)
            continue
        except ResponseError as exc:
            if "NOGROUP" not in str(exc):
                raise
            ready, cursor = False, "0-0"
            continue
        for message_id, fields in recovered:
            try:
                process(redis, message_id, fields)
            except (RedisError, SQLAlchemyError) as exc:
                LOGGER.warning("message %s pending after %s", message_id, type(exc).__name__)


if __name__ == "__main__":
    main()
