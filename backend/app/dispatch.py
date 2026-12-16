import logging
import os
import time

from redis import Redis
from redis.exceptions import ConnectionError as RedisConnectionError, TimeoutError as RedisTimeoutError
from sqlalchemy.exc import OperationalError
from sqlalchemy import text

from app.persistence import engine, _event

STREAM = os.getenv("AUDIT_STREAM","audit.runs")
GROUP = "audit-workers"


def connect():
    return Redis.from_url(os.environ["AUDIT_REDIS_URL"], decode_responses=True, socket_connect_timeout=5)


def publish_one(redis):
    with engine().begin() as db:
        run_id = db.execute(text("""SELECT run_id FROM outbox WHERE NOT published
                                    AND (NOT :portal OR EXISTS (
                                      SELECT 1 FROM audit_runs a JOIN cases k ON k.id=a.case_id
                                      WHERE a.id=outbox.run_id AND (k.merchant_id IS NOT NULL OR a.idem_key LIKE 'retry:%')
                                    ))
                                    ORDER BY run_id FOR UPDATE SKIP LOCKED LIMIT 1"""),dict(portal=os.getenv("AUDIT_PORTAL_ONLY")=="1")).scalar_one_or_none()
        if run_id is None:
            return False
        attempt = db.execute(text("SELECT attempt FROM audit_runs WHERE id=:id FOR UPDATE"), {"id":run_id}).scalar_one()
        redis.xadd(STREAM, {"run_id": run_id})
        if not attempt:
            _event(db, run_id, "dispatched", {"source":"redis"})
        db.execute(text("UPDATE outbox SET published=true WHERE run_id=:run_id"), {"run_id": run_id})
        return True


def main():
    redis = connect()
    while True:
        try:
            if not publish_one(redis):
                time.sleep(0.2)
        except (RedisConnectionError, RedisTimeoutError, OperationalError) as exc:
            logging.warning("Outbox pending after %s", type(exc).__name__)
            time.sleep(1)


if __name__ == "__main__":
    main()
