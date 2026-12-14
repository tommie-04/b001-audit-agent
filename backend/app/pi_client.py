import json
import os
import time

import httpx

from app import persistence as db, trace
from app.scope import issue_token


class CollectionError(ValueError):
    pass


def collect(run, task):
    profile = db.launch_profile(run)
    if os.getenv('AUDIT_MODEL_MODE') == 'live' and profile.get('model_mode') != 'live':
        raise CollectionError('model_profile_changed')
    expires_at = int(time.time()) + 120
    message = {
        "run_id": task.run_id, "rule_version": task.rule_version,
        "model_mode": profile.get("model_mode", "scripted"),
        "materials": [{key: getattr(m, key) for key in ("material_id", "page_index", "role")} for m in task.materials],
    }
    url = os.environ["AUDIT_PI_URL"].rstrip("/") + f"/internal/runs/{task.run_id}/collect"
    ids = None
    try:
        with httpx.stream("POST", url, json=message, headers={"Authorization": f"Bearer {issue_token(run, expires_at)}"},
                          timeout=httpx.Timeout(125, connect=4)) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line:
                    continue
                item = json.loads(line)
                name = item.get("type")
                if name in trace.PI_EVENTS:
                    db.append_event(run, name, item)
                elif name == "collected":
                    ids = item.get("evidence_ids")
                elif name == "run_error":
                    raise CollectionError(item["code"])
    except httpx.TimeoutException as exc:
        raise CollectionError("pi_timeout") from exc
    except httpx.HTTPError as exc:
        raise CollectionError("pi_runtime_unavailable") from exc
    except (json.JSONDecodeError, TypeError, KeyError, AttributeError) as exc:
        raise CollectionError("pi_protocol_error") from exc
    if not isinstance(ids, list) or not ids or any(not isinstance(item, str) for item in ids):
        raise CollectionError("collection_incomplete")
    return ids
