import time
from typing import Annotated, Literal
from uuid import uuid4

import httpx
from mcp.server.fastmcp import Context, FastMCP
from pydantic import Field

from app import persistence as db, storage
from app.contracts import Contract, Evidence
from app.retrieval.search import search_rules as query_rules
from app.scope import verify_token
from app.tools.vision import read_image

mcp = FastMCP("Audit evidence tools", stateless_http=True, json_response=True)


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


@mcp.tool()
def search_rules(query: Annotated[str, Field(min_length=1, max_length=500)], ctx: Context) -> SearchOutput:
    """Search clauses within the run's signed policy version."""
    run, _ = scoped_run(ctx)
    hits = query_rules(run["policy_sha256"], query)
    return SearchOutput(clauses=hits)


@mcp.tool()
def list_materials(ctx: Context) -> MaterialsOutput:
    """List the upload IDs and source pages available to this audit run."""
    run, _ = scoped_run(ctx)
    task, _ = db.load_input(run)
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
    material = db.material_for(run, material_id, page_index)
    if (material["role"] == "certificate_pages") != (focus == "certificate"):
        raise ValueError("focus_role_mismatch")
    previous = db.previous_inspection(run, tool_call_id, material_id, page_index)
    if previous is not None:
        return inspection_output(*previous)
    remaining = deadline - time.time()
    if remaining <= 0:
        raise ValueError("tool_timeout")
    data = storage.read_png(material)
    evidence_id = uuid4().hex
    try:
        reading, facts = read_image(material, data, evidence_id, timeout=min(30, remaining))
    except httpx.TimeoutException as exc:
        raise ValueError("tool_timeout") from exc
    except httpx.HTTPError as exc:
        raise ValueError("vision_provider_failed") from exc
    evidence = Evidence(
        evidence_id=evidence_id, run_id=run["id"], material_id=material_id, page_index=page_index,
        bbox=reading.bbox, observation=reading.observation,
    )
    return inspection_output(*db.save_evidence(run, tool_call_id, evidence, facts))


app = mcp.streamable_http_app()
