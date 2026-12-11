import os
import time

from redis import Redis
from sqlalchemy import text

from app.persistence import engine

STREAM = "audit.runs"
GROUP = "audit-workers"


def connect():
    return Redis.from_url(os.environ["AUDIT_REDIS_URL"], decode_responses=True, socket_connect_timeout=5)


def publish_one(redis):
    with engine().begin() as db:
        run_id = db.execute(text("""SELECT run_id FROM outbox WHERE NOT published
                                    ORDER BY run_id FOR UPDATE SKIP LOCKED LIMIT 1""")).scalar_one_or_none()
        if run_id is None:
            return False
        redis.xadd(STREAM, {"run_id": run_id})
        db.execute(text("UPDATE outbox SET published=true WHERE run_id=:run_id"), {"run_id": run_id})
        return True


def main():
    redis = connect()
    while True:
        if not publish_one(redis):
            time.sleep(0.2)


if __name__ == "__main__":
    main()
