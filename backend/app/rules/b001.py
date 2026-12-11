import re
import unicodedata
from collections.abc import Sequence
from datetime import date
from typing import cast

from app.contracts import Applicability, AuditInput, AuditResult, Evidence, Fact, Label
from app.rules.registry import B001Policy

LABEL_FIELDS = ("carrier", "tag_connected", "label_model", "label_number")
CERTIFICATE_FIELDS = ("certificate_number", "covered_models", "valid_from", "valid_until")
NUMBER_PATTERN = re.compile(r"QLAB-[0-9]{6}")
DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
MODEL_TRANSLATION = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz", " -")


def normalized(text: str) -> str:
    return unicodedata.normalize("NFKC", text).strip()


def normalized_model(text: str) -> str:
    return normalized(text).translate(MODEL_TRANSLATION)


def _parse_display_date(text: str) -> date:
    text = normalized(text)
    if DATE_PATTERN.fullmatch(text) is None:
        raise ValueError("date must be YYYY-MM-DD")
    return date.fromisoformat(text)


def evaluate_b001(
    audit_input: AuditInput, facts: Sequence[Fact], evidence: Sequence[Evidence], policy: B001Policy,
) -> AuditResult:
    def result(
        label: Label | None, applicability: Applicability | None, code: str, reason: str,
        clauses: tuple[str, ...] = (), used: Sequence[Fact] = (),
    ) -> AuditResult:
        return AuditResult(
            run_id=audit_input.run_id, rule_id=audit_input.rule_id, rule_version=audit_input.rule_version,
            policy_sha256=audit_input.policy_sha256, execution_status="completed" if label else "error",
            label=label, applicability=applicability, reason_code=code, reason=reason,
            clause_ids=clauses, evidence_ids=tuple(dict.fromkeys(eid for fact in used for eid in fact.evidence_ids)),
            trace_id=audit_input.run_id, error_code=None if label else code,
        )

    if (audit_input.rule_version, audit_input.policy_sha256) != (policy.version, policy.sha256):
        return result(None, None, "policy_mismatch", "运行绑定的规则版本或产物摘要与所加载策略不一致。")

    declaration = audit_input.declaration
    conditions = {
        "market": (declaration.market, "Q"),
        "category": (declaration.category, "桌面灯"),
        "power_mode": (declaration.power_mode, "可充电"),
    }
    if any(value is not None and normalized(value) != expected for value, expected in conditions.values()):
        return result("pass", "not_applicable", "rule_not_applicable", "申报条件明确不在 B001 适用范围内。", ("B001.scope",))
    missing_conditions = [key for key, (value, _) in conditions.items() if value is None]
    if missing_conditions:
        return result("ambiguous", "unknown", "applicability_unknown", "缺少申报字段 " + ", ".join(missing_conditions), ("B001.scope",))

    pages = {(material.material_id, material.page_index) for material in audit_input.materials}
    observed = {entry.evidence_id: entry for entry in evidence}
    if (
        len(observed) != len(evidence)
        or any(entry.run_id != audit_input.run_id or (entry.material_id, entry.page_index) not in pages for entry in evidence)
        or any(eid not in observed for fact in facts for eid in fact.evidence_ids)
    ):
        return result(None, "applicable", "invalid_evidence", "证据 ID、运行或源页与当前任务不匹配。")

    fact_by_kind = {fact.kind: fact for fact in facts}
    label_subjects = {fact.subject_id for fact in facts if fact.kind in LABEL_FIELDS}
    certificate_subjects = {fact.subject_id for fact in facts if fact.kind in CERTIFICATE_FIELDS}
    roles = [item.role for item in audit_input.materials]
    if (
        len(fact_by_kind) != len(facts)
        or len(label_subjects) != 1 or len(certificate_subjects) != 1
        or sorted(roles) != ["certificate_pages", "package_photos"]
    ):
        return result(None, "applicable", "pilot_scope_unsupported", "当前支持一张包装图、一页证明和单标签、单证明的取证结果。")

    def known(kind: str):
        fact = fact_by_kind.get(kind)
        return fact.value if fact is not None and fact.state == "known" else None

    def used(*kinds: str) -> tuple[Fact, ...]:
        return tuple(fact_by_kind[kind] for kind in kinds if kind in fact_by_kind)

    carrier = known("carrier")
    connected = known("tag_connected")
    size = declaration.package_longest_edge_mm
    if carrier == "attached_tag" and size is not None and size >= policy.tag_threshold_mm:
        return result(
            "reject", "applicable", "carrier_not_allowed",
            f"申报最长边 {size} mm 达到 B001 {policy.version} 的 {policy.tag_threshold_mm} mm 阈值，须使用外包装标签。",
            ("B001.2",), used("carrier"),
        )
    if carrier == "attached_tag" and connected is False:
        return result("reject", "applicable", "tag_not_connected", "材料明确显示附签未固定在该包装上。", ("B001.2",), used("tag_connected"))

    required = ("label_model", "label_number", *CERTIFICATE_FIELDS)
    for kind in required:
        fact = fact_by_kind.get(kind)
        if fact and fact.state == "missing":
            clause = "B001.4" if kind in ("valid_from", "valid_until") else "B001.3" if kind in CERTIFICATE_FIELDS else "B001.1"
            return result("reject", "applicable", "required_field_missing", f"材料在清晰检查范围内缺少字段 {kind}。", (clause,), (fact,))

    label_model = known("label_model")
    declared_model = declaration.declared_model
    if label_model is not None and declared_model and normalized_model(cast(str, label_model)) != normalized_model(declared_model):
        return result("reject", "applicable", "label_model_mismatch", "标签型号与申报型号不一致。", ("B001.1",), used("label_model"))

    label_number = known("label_number")
    certificate_number = known("certificate_number")
    if label_number is not None and NUMBER_PATTERN.fullmatch(normalized(cast(str, label_number))) is None:
        return result("reject", "applicable", "label_number_invalid", "标签材料编号未采用 QLAB- 后接六位数字的格式。", ("B001.1",), used("label_number"))
    if label_number is not None and certificate_number is not None and normalized(cast(str, label_number)) != normalized(cast(str, certificate_number)):
        return result("reject", "applicable", "certificate_number_mismatch", "证明文件与标签的材料编号不一致。", ("B001.3",), used("label_number", "certificate_number"))

    covered = known("covered_models")
    if covered is not None and declared_model and normalized_model(declared_model) not in {normalized_model(model) for model in cast(tuple[str, ...], covered)}:
        return result("reject", "applicable", "certificate_model_mismatch", "证明文件未覆盖完整的申报型号。", ("B001.3",), used("covered_models"))

    dates: dict[str, date] = {}
    for kind in ("valid_from", "valid_until"):
        displayed = known(kind)
        if displayed is None:
            continue
        try:
            dates[kind] = _parse_display_date(cast(str, displayed))
        except ValueError:
            return result("reject", "applicable", "certificate_date_invalid", "证明文件显示了非法的有效期日期。", ("B001.4",), used(kind))
    start, end = dates.get("valid_from"), dates.get("valid_until")
    if (start and audit_input.review_date < start) or (end and audit_input.review_date > end):
        return result("reject", "applicable", "certificate_outside_validity", "审核基准日期不在证明有效期内。", ("B001.4",), used("valid_from", "valid_until"))

    if carrier is None or (carrier == "attached_tag" and (size is None or connected is None)):
        return result("ambiguous", "applicable", "carrier_evidence_incomplete", "标签载体、申报尺寸或可见连接关系不足以完成判断。", ("B001.2",), used("tag_connected") or used("carrier"))
    unknown = tuple(kind for kind in required if known(kind) is None)
    if unknown or declared_model is None:
        unresolved = ", ".join(unknown + (("declared_model",) if declared_model is None else ()))
        return result("ambiguous", "applicable", "required_fact_unknown", f"无法确认必要字段：{unresolved}。", ("B001.1", "B001.3", "B001.4"), used(*unknown))

    return result(
        "pass", "applicable", "all_checks_satisfied",
        f"标签载体符合 B001 {policy.version} 的 {policy.tag_threshold_mm} mm 阈值要求，型号、编号和证明有效期已核验。",
        ("B001.1", "B001.2", "B001.3", "B001.4"), facts,
    )
