from datetime import datetime, timezone

import base64
import hashlib
import hmac
import json
import os
import time

from app.persistence import ScopeError, get_run


def issue_token(run, expires_at):
    claims = {"run_id": run["id"], "attempt": run["attempt"], "exp": expires_at}
    encoded = base64.urlsafe_b64encode(json.dumps(claims, separators=(",", ":")).encode()).decode()
    signature = hmac.new(os.environ["AUDIT_RUN_SECRET"].encode(), encoded.encode(), hashlib.sha256).hexdigest()
    return f"{encoded}.{signature}"


def verify_token(token):
    try:
        encoded, signature = token.split(".", 1)
        correct = hmac.new(os.environ["AUDIT_RUN_SECRET"].encode(), encoded.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(correct, signature):
            raise ValueError("wrong signature")
        claims = json.loads(base64.urlsafe_b64decode(encoded))
        if claims["exp"] <= time.time():
            raise ValueError("expired")
        run = get_run(claims["run_id"])
        if run["attempt"] != claims["attempt"] or run["state"] != "collecting":
            raise ValueError("wrong attempt")
        lease = run["lease_until"]
        if lease is None or lease <= datetime.now(timezone.utc):
            raise ValueError("expired lease")
        return run, claims["exp"]
    except (KeyError, TypeError, ValueError, LookupError) as exc:
        raise ScopeError("scope_forbidden") from exc
