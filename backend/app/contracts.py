from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr, StringConstraints, model_validator

RuleVersion = Literal["3.0", "3.1"]
Label = Literal["pass", "reject", "ambiguous"]
Applicability = Literal["applicable", "not_applicable", "unknown"]
MaterialRole = Literal["package_photos", "tag_photos", "certificate_pages"]
SupplementalKind = Literal["product_name", "category", "brand", "product_model",
                           "occluded", "glare", "blurred", "readable"]
FactKind = Literal[
    SupplementalKind,
    "carrier", "tag_connected", "label_model", "label_number",
    "certificate_number", "covered_models", "valid_from", "valid_until", "label_void", "certificate_void",
]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
PageIndex = Annotated[int, Field(strict=True, gt=0)]
Coordinate = Annotated[float, Field(strict=True, ge=0, le=1)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Material(Contract):
    material_id: NonEmpty
    role: MaterialRole
    page_index: PageIndex
    sha256: Digest


class Declaration(Contract):
    market: NonEmpty | None = None
    category: NonEmpty | None = None
    power_mode: NonEmpty | None = None
    declared_model: NonEmpty | None = None
    package_longest_edge_mm: Annotated[Decimal, Field(gt=0, allow_inf_nan=False)] | None = None


class AuditInput(Contract):
    case_id: NonEmpty
    run_id: NonEmpty
    rule_id: Literal["B001"]
    rule_version: RuleVersion
    policy_sha256: Digest
    review_date: date
    declaration: Declaration
    materials: tuple[Material, ...]

    @model_validator(mode="after")
    def unique_material_pages(self):
        keys = {(material.material_id, material.page_index) for material in self.materials}
        if len(keys) != len(self.materials):
            raise ValueError("duplicate material page")
        return self


class Fact(Contract):
    kind: FactKind
    subject_id: NonEmpty
    value: StrictStr | StrictBool | tuple[StrictStr, ...] | None = None
    state: Literal["known", "missing", "unreadable"]
    evidence_ids: tuple[NonEmpty, ...] = ()

    confidence: Coordinate | None = None
    observed_text: NonEmpty | None = None
    bbox: tuple[Coordinate, Coordinate, Coordinate, Coordinate] | None = None

    @model_validator(mode="after")
    def validate_value(self):
        if self.bbox is not None and not (self.bbox[0] < self.bbox[2] and self.bbox[1] < self.bbox[3]):
            raise ValueError("bbox must be ordered and have positive area")
        if self.state != "known":
            if self.value is not None:
                raise ValueError("missing and unreadable facts cannot carry a value")
        elif self.kind in ("tag_connected", "label_void", "certificate_void", "occluded", "glare", "blurred", "readable"):
            if not isinstance(self.value, bool):
                raise ValueError("status must be a boolean")
        elif self.kind == "carrier":
            if self.value not in ("outer_package", "attached_tag"):
                raise ValueError("carrier must identify the label location")
        elif self.kind == "covered_models":
            if not isinstance(self.value, tuple) or not self.value or any(not item.strip() for item in self.value):
                raise ValueError("covered models must contain one or more nonblank model strings")
        elif not isinstance(self.value, str) or not self.value.strip():
            raise ValueError("known field must contain nonblank text")
        if self.state in ("known", "missing") and not self.evidence_ids:
            raise ValueError("known and missing facts require evidence")
        if len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise ValueError("duplicate evidence ID")
        return self


class Evidence(Contract):
    evidence_id: NonEmpty
    run_id: NonEmpty
    material_id: NonEmpty
    page_index: PageIndex
    bbox: tuple[Coordinate, Coordinate, Coordinate, Coordinate] | None = None
    observation: NonEmpty

    @model_validator(mode="after")
    def ordered_bbox(self):
        if self.bbox is not None:
            x1, y1, x2, y2 = self.bbox
            if not (x1 < x2 and y1 < y2):
                raise ValueError("bbox must be ordered and have positive area")
        return self


class AuditResult(Contract):
    run_id: NonEmpty
    rule_id: Literal["B001"]
    rule_version: RuleVersion
    policy_sha256: Digest
    execution_status: Literal["completed", "error"]
    label: Label | None
    applicability: Applicability | None
    reason_code: NonEmpty
    reason: NonEmpty
    clause_ids: tuple[NonEmpty, ...] = ()
    evidence_ids: tuple[NonEmpty, ...] = ()
    trace_id: NonEmpty
    error_code: str | None = None

    @model_validator(mode="after")
    def consistent_outcome(self):
        if self.execution_status == "error":
            if self.label is not None or not self.error_code:
                raise ValueError("execution error requires a null label and an error code")
        else:
            if self.label is None or self.applicability is None or self.error_code is not None:
                raise ValueError("completed run requires a label and applicability")
            if self.applicability == "not_applicable" and self.label != "pass":
                raise ValueError("not applicable requires pass")
            if self.applicability == "unknown" and self.label != "ambiguous":
                raise ValueError("unknown applicability requires ambiguous")
        return self
