import asyncio
import os
import time
from datetime import date
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import text

from app import persistence as db
from app.rules.registry import import_b001_policy
from app.scope import issue_token

pytestmark = pytest.mark.skipif("AUDIT_TEST_BUNDLE" not in os.environ, reason="requires running MCP and PostgreSQL")


def test_scoped_mcp_returns_structured_lists_and_denies_cross_case_material():
    source = Path(os.environ["AUDIT_TEST_BUNDLE"]) / "01_规则包" / "基础规则B001_3.1.json"
    policy = import_b001_policy(source)
    run_id, own, other = uuid4().hex, uuid4().hex, uuid4().hex
    for case_id, material_id in [(own, "local-page"), (other, "other-page")]:
        db.create_case(case_id, date(2029, 7, 12), {}, [{
            "case_id": case_id, "material_id": material_id, "page_index": 1,
            "position": 0, "role": "package_photos", "sha256": "a" * 64, "object_key": "never-read.png",
        }])
    with db.engine().begin() as conn:
        conn.execute(text("INSERT INTO policy_artifacts VALUES (:sha,'3.1',CAST(:body AS jsonb)) ON CONFLICT DO NOTHING"),
                     {"sha": policy.sha256, "body": policy.model_dump_json()})
        conn.execute(text("""INSERT INTO audit_runs
            (id,case_id,workspace,version,policy_sha256,idem_key,state,attempt,lease_until)
            VALUES (:run,:case,'demo','3.1',:sha,:run,'collecting',1,now()+interval '120 seconds')"""),
                     {"run": run_id, "case": own, "sha": policy.sha256})

    async def call_tools():
        token = issue_token({"id": run_id, "attempt": 1}, int(time.time()) + 60)
        async with httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=10) as client:
            async with streamable_http_client(os.environ["AUDIT_MCP_URL"], http_client=client) as (reader, writer, _):
                async with ClientSession(reader, writer) as session:
                    await session.initialize()
                    listed = await session.call_tool("list_materials", {})
                    assert listed.structuredContent["materials"] == [
                        {"material_id": "local-page", "role": "package_photos", "page_index": 1},
                    ]
                    denied = await session.call_tool("inspect_material", {
                        "material_id": "other-page", "page_index": 1, "focus": "package", "tool_call_id": "forbidden",
                    })
                    assert denied.isError
                    assert any("scope_forbidden" in getattr(item, "text", "") for item in denied.content)
        with db.engine().connect() as conn:
            count = conn.execute(text("SELECT count(*) FROM evidence WHERE run_id=:run"), {"run": run_id}).scalar_one()
            assert count == 0

    asyncio.run(call_tools())
