from contextvars import ContextVar
import os
import time
from typing import Annotated, Literal
from uuid import uuid4

import httpx
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import CallToolResult, TextContent
from pydantic import Field

from app import persistence as db, storage, trace
from app.retrieval.search import model_profile, model_mode
from app.contracts import Contract, Evidence
from app.retrieval.search import search_rules as query_rules
from app.scope import verify_token
from app.tools.vision import read_image
from app.tools import vlm

PUBLIC_ERRORS = (
    'scope_forbidden', 'focus_role_mismatch', 'tool_timeout', 'vision_provider_failed', 'tool_call_conflict',
    'image_egress_disabled', 'vision_not_configured', 'vision_profile_changed', 'local_ocr_required',
    'vision_invalid_fields', 'vision_invalid_json', 'vision_empty_response', 'vision_truncated',
    'provider_quota_exhausted', 'provider_auth_failed', 'provider_rate_limited', 'provider_timeout',
    'provider_unavailable', 'provider_rejected',
)

# Return measurements out of band: Pi forwards them on the same ordered
# stream as the enclosing tool, never as model-visible tool content.
_measurements = ContextVar('measurements', default=None)


class AuditMCP(FastMCP):
    async def call_tool(self, name, arguments):
        records = []
        token = _measurements.set(records)
        try:
            result = await super().call_tool(name, arguments)
            if isinstance(result, tuple) and records:
                return CallToolResult(content=result[0], structuredContent=result[1], _meta={'audit':records})
            return result
        except ToolError as exc:
            code = next((c for c in PUBLIC_ERRORS if c in str(exc)), 'mcp_tool_failed')
            return CallToolResult(content=[TextContent(type='text', text=code)], isError=True, _meta={'audit':records})
        finally:
            _measurements.reset(token)


mcp = AuditMCP("Audit evidence tools", stateless_http=True, json_response=True)


class SearchOutput(Contract):
    clauses: list[dict]


class MaterialsOutput(Contract):
    materials: list[dict]


class InspectionOutput(Contract):
    evidence_id: str
    observation: str
    fields: list[dict]


def scoped_run(ctx: Context):
    request = ctx.request_context.request
    auth = request.headers.get("authorization", "") if request is not None else ""
    if not auth.startswith("Bearer "):
        raise ValueError("scope_forbidden")
    return verify_token(auth.removeprefix("Bearer "))


def observe(run, ctx, tool, event, **fields):
    records = _measurements.get()
    if records is not None:
        records.append({'type':event, 'tool':tool, **trace.safe(fields)})


@mcp.tool()
def search_rules(query: Annotated[str, Field(min_length=1, max_length=500)], ctx: Context) -> SearchOutput:
    """Search clauses within the run's signed policy version."""
    run, _ = scoped_run(ctx)
    observe(run, ctx, 'search_rules', 'scope_checked', permission='granted')
    start = time.perf_counter()
    hits = None
    try:
        hits = query_rules(run["policy_sha256"], query)
    finally:
        observe(run, ctx, 'search_rules', 'retrieval_finished', method='hybrid',
                elapsed_ms=(time.perf_counter()-start)*1000, rule_version=run['version'],
                embedding_mode=model_mode(), profile_sha256=trace.digest(model_profile()),
                query_sha256=trace.digest(query), query_length=len(query), clause_refs=hits,
                error_code='retrieval_failed' if hits is None else None)
    return SearchOutput(clauses=hits)


@mcp.tool()
def list_materials(ctx: Context) -> MaterialsOutput:
    """List the upload IDs and source pages available to this audit run."""
    run, _ = scoped_run(ctx)
    observe(run, ctx, 'list_materials', 'scope_checked', permission='granted')
    task, _ = db.load_input(run)
    observe(run, ctx, 'list_materials', 'materials_listed', material_count=len(task.materials))
    return MaterialsOutput(materials=[
        {"material_id": item.material_id, "role": item.role, "page_index": item.page_index}
        for item in task.materials
    ])


def inspection_output(evidence, facts):
    return InspectionOutput(
        evidence_id=evidence.evidence_id, observation=evidence.observation,
        fields=[entry.model_dump(mode="json", exclude={"evidence_ids"}) for entry in facts],
    )


@mcp.tool()
def inspect_material(
    material_id: Annotated[str, Field(min_length=1, max_length=128)],
    page_index: Annotated[int, Field(gt=0)],
    focus: Literal["package", "certificate"],
    tool_call_id: Annotated[str, Field(min_length=1, max_length=128)],
    ctx: Context,
) -> InspectionOutput:
    """Extract visible fields from an uploaded package or certificate page."""
    run, deadline = scoped_run(ctx)
    try:
        material = db.material_for(run, material_id, page_index)
    except db.ScopeError:
        observe(run, ctx, 'inspect_material', 'scope_checked', permission='denied', error_code='scope_forbidden')
        raise
    page = dict(material_id=material_id, page_index=page_index, focus=focus)
    observe(run, ctx, 'inspect_material', 'scope_checked', permission='granted', **page)
    if (material["role"] == "certificate_pages") != (focus == "certificate"):
        raise ValueError("focus_role_mismatch")
    previous = db.previous_inspection(run, tool_call_id, material_id, page_index)
    if previous is not None:
        observe(run, ctx, 'inspect_material', 'inspection_replayed', replayed=True, source='mcp_cache',
                evidence_id=previous[0].evidence_id, **page)
        return inspection_output(*previous)
    # Never send an older OCR job to a newly configured online endpoint.
    mode = os.getenv('AUDIT_VISION_MODE') or 'scripted'
    profile = db.launch_profile(run)
    if mode == 'live':
        if profile.get('vision_profile_sha256') != vlm.profile():
            raise ValueError('image_egress_disabled')
    elif profile.get('vision_mode') not in (None, mode):
        raise ValueError('vision_profile_changed')
    elif mode != 'ocr' and db.case_source(run['case_id']) != 'demo':
        raise ValueError('local_ocr_required')
    data = storage.read_png(material)
    evidence_id = uuid4().hex
    start = time.perf_counter()
    saved = facts = None
    failure = 'vision_failed'
    attempts = []

    def record(**meta):
        attempts.append(meta)

    try:
        remaining = deadline - time.time()
        if remaining <= 0:
            failure = 'tool_timeout'
            raise ValueError(failure)
        reading, facts = read_image(material, data, evidence_id, timeout=min(30, remaining),
                                    **({'record': record} if mode == 'live' else {}))
        evidence = Evidence(
            evidence_id=evidence_id, run_id=run["id"], material_id=material_id, page_index=page_index,
            bbox=reading.bbox, observation=reading.observation,
        )
        saved, facts = db.save_evidence(run, tool_call_id, evidence, facts)
        return inspection_output(saved, facts)
    except vlm.VisionError as exc:
        failure = str(exc)
        raise
    except httpx.TimeoutException as exc:
        failure = 'tool_timeout'
        raise ValueError(failure) from exc
    except httpx.HTTPError as exc:
        failure = 'vision_provider_failed'
        raise ValueError(failure) from exc
    finally:
        for attempt in attempts:
            observe(run, ctx, 'inspect_material', 'vlm_finished', **page, **attempt, vision_mode='live',
                    evidence_id=saved.evidence_id if saved and not attempt.get('error_code') else None)
        observe(run, ctx, 'inspect_material', 'vision_finished', **page, vision_mode=mode,
                elapsed_ms=(time.perf_counter()-start)*1000, evidence_id=saved.evidence_id if saved else None,
                error_code=failure if saved is None else None,
                field_states=[{'kind': f.kind, 'state': f.state, 'located': f.bbox is not None} for f in facts or ()],
                **({state: sum(f.state == state for f in facts) for state in ('known','missing','unreadable')}
                   if facts is not None else {}))


app = mcp.streamable_http_app()
