import re
import unicodedata
from collections import defaultdict
from collections.abc import Sequence
from datetime import date
from functools import partial
from itertools import combinations
from typing import get_args

from app.contracts import Applicability, AuditInput, AuditResult, Evidence, Fact, Label, SupplementalKind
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


def _result(
    audit_input: AuditInput, label: Label | None, applicability: Applicability | None, code: str, reason: str,
    clauses: tuple[str, ...] = (), used: Sequence[Fact] = (),
) -> AuditResult:
    return AuditResult(
        run_id=audit_input.run_id, rule_id=audit_input.rule_id, rule_version=audit_input.rule_version,
        policy_sha256=audit_input.policy_sha256, execution_status="completed" if label else "error",
        label=label, applicability=applicability, reason_code=code, reason=reason,
        clause_ids=clauses, evidence_ids=tuple(dict.fromkeys(eid for fact in used for eid in fact.evidence_ids)),
        trace_id=audit_input.run_id, error_code=None if label else code,
    )


def preflight_b001(audit_input: AuditInput, policy: B001Policy) -> AuditResult | None:
    """Return a conclusive declaration-only outcome before evidence collection."""
    result = partial(_result, audit_input)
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

    return None


def evaluate_b001(
    audit_input: AuditInput, facts: Sequence[Fact], evidence: Sequence[Evidence], policy: B001Policy,
) -> AuditResult:
    early = preflight_b001(audit_input, policy)
    if early is not None:
        return early
    result = partial(_result, audit_input)
    declaration = audit_input.declaration
    pages = {(material.material_id, material.page_index) for material in audit_input.materials}
    observed = {entry.evidence_id: entry for entry in evidence}
    if (
        len(observed) != len(evidence)
        or any(entry.run_id != audit_input.run_id or (entry.material_id, entry.page_index) not in pages for entry in evidence)
        or any(eid not in observed for fact in facts for eid in fact.evidence_ids)
    ):
        return result(None, "applicable", "invalid_evidence", "证据 ID、运行或源页与当前任务不匹配。")

    roles = {(m.material_id,m.page_index):m.role for m in audit_input.materials}
    labels, certs = defaultdict(dict), defaultdict(dict)
    for fact in facts:
        # Descriptive/quality observations cannot create or satisfy a policy subject.
        if fact.kind in get_args(SupplementalKind):
            continue
        is_cert = fact.kind in (*CERTIFICATE_FIELDS, "certificate_void")
        for eid in fact.evidence_ids:
            entry = observed[eid]
            if (roles[entry.material_id,entry.page_index] == "certificate_pages") != is_cert:
                return result(None, "applicable", "invalid_evidence", "事实使用了与业务字段不符的材料角色。")
        group = (certs if is_cert else labels)[fact.subject_id]
        old = group.get(fact.kind)
        if old and (old.state,old.value) != (fact.state,fact.value):
            return result(None, "applicable", "inconsistent_observations", "同一对象、同一字段出现不一致的取证记录。")
        group[fact.kind] = fact if not old else old.model_copy(update={
            "evidence_ids":tuple(dict.fromkeys((*old.evidence_ids,*fact.evidence_ids)))})

    def known(group, kind):
        fact = group.get(kind)
        return fact.value if fact is not None and fact.state == "known" else None

    failures, gaps = [], []
    def issue(bucket, code, reason, clause, *cited):
        bucket.append((code,reason,(clause,),tuple(f for f in cited if f is not None)))

    def active(groups, status):
        valid = []
        for group in groups.values():
            stamp = group.get(status)
            if stamp is not None and stamp.state == "unreadable":
                issue(gaps,"void_status_unreadable","无法确认该对象的作废标记。","B001.5",stamp)
            elif known(group,status) is not True:
                valid.append(group)
        return valid

    active_labels, active_certs = active(labels,"label_void"), active(certs,"certificate_void")
    numbers = [g["label_number"] for g in active_labels if known(g,"label_number") is not None]
    if len({normalized(f.value) for f in numbers}) > 1:
        return result("ambiguous","applicable","active_label_number_conflict",
                      "同一包装的未作废标签显示不同材料编号。",("B001.5",),numbers)
    for left,right in combinations(active_certs,2):
        a,b = known(left,"certificate_number"),known(right,"certificate_number")
        if a is None or b is None or normalized(a)!=normalized(b):
            continue
        for field in ("valid_from","valid_until"):
            a,b = known(left,field),known(right,field)
            if a is not None and b is not None and normalized(a)!=normalized(b):
                return result("ambiguous","applicable","certificate_validity_conflict",
                              "两份未作废的同号证明显示不同有效期。",("B001.5",),
                              (left["certificate_number"],right["certificate_number"],left[field],right[field]))

    for groups,live,status,submitted,clause in (
        (labels,active_labels,"label_void",any(r != "certificate_pages" for r in roles.values()),"B001.1"),
        (certs,active_certs,"certificate_void","certificate_pages" in roles.values(),"B001.3"),
    ):
        if not submitted:
            issue(failures,"required_material_missing","未提交规定的标签照片或关联证明。",clause)
        elif groups and all(known(g,status) is True for g in groups.values()):
            issue(failures,"only_void_material","提交的对应材料均已清楚标注作废。","B001.5",*(g[status] for g in groups.values()))
        elif not live:
            issue(gaps,"required_fact_unknown","提交材料中未确认有效的审核对象。",clause)

    def require(group, kind, clause):
        fact = group.get(kind)
        if known(group,kind) is None:
            if fact and fact.state == "missing":
                issue(failures,"required_field_missing",f"清晰完整的检查范围内缺少字段 {kind}。",clause,fact)
            else:
                issue(gaps,"required_fact_unknown",f"无法确认必要字段 {kind}。",clause,fact)
        return known(group,kind)

    model,size = declaration.declared_model,declaration.package_longest_edge_mm
    if model is None:
        issue(gaps,"declared_model_unknown","缺少申报型号，无法比对。","B001.1")
    for group in active_labels:
        carrier = require(group,"carrier","B001.2")
        if carrier == "outer_package" and known(group, "tag_connected") is True:
            issue(gaps, "carrier_conflict", "同一标签同时被识别为外包装和已连接的附签，请复核型号与编号所在区域。",
                  "B001.2", group["carrier"], group["tag_connected"])
        if carrier=="attached_tag":
            if size is not None and size >= policy.tag_threshold_mm:
                issue(failures,"carrier_not_allowed",f"申报最长边 {size} mm 达到 B001 {policy.version} 的 {policy.tag_threshold_mm} mm 阈值，应使用外包装标签。","B001.2",group["carrier"])
            if size is None:
                issue(gaps,"carrier_evidence_incomplete","缺少申报包装尺寸，无法确认附签是否允许。","B001.2",group["carrier"])
            connection = known(group,"tag_connected")
            if connection is False:
                issue(failures,"tag_not_connected","附签明确未连接到该包装。","B001.2",group["tag_connected"])
            elif connection is None:
                issue(gaps,"carrier_evidence_incomplete","无法确认附签与包装的连接关系。","B001.2",group.get("tag_connected") or group["carrier"])
        seen_model = require(group,"label_model","B001.1")
        if seen_model and model and normalized_model(seen_model)!=normalized_model(model):
            issue(failures,"label_model_mismatch","标签型号与申报型号不一致。","B001.1",group["label_model"])
        number = require(group,"label_number","B001.1")
        if number and not NUMBER_PATTERN.fullmatch(normalized(number)):
            issue(failures,"label_number_invalid","标签材料编号应为 QLAB- 加六位数字。","B001.1",group["label_number"])

    for group in active_certs:
        number = require(group,"certificate_number","B001.3")
        if number and numbers and normalized(numbers[0].value)!=normalized(number):
            issue(failures,"certificate_number_mismatch","证明与标签的材料编号不一致。","B001.3",numbers[0],group["certificate_number"])
        covered = require(group,"covered_models","B001.3")
        if covered and model and normalized_model(model) not in {normalized_model(m) for m in covered}:
            issue(failures,"certificate_model_mismatch","证明未覆盖完整的申报型号。","B001.3",group["covered_models"])
        dates = {}
        for kind in ("valid_from","valid_until"):
            displayed = require(group,kind,"B001.4")
            if displayed:
                try:
                    dates[kind] = _parse_display_date(displayed)
                except ValueError:
                    issue(failures,"certificate_date_invalid","证明显示非法日期。","B001.4",group[kind])
        start,end = dates.get("valid_from"),dates.get("valid_until")
        if start and end and start>end:
            issue(failures,"certificate_validity_reversed","证明有效起始日晚于截止日。","B001.4",group["valid_from"],group["valid_until"])
        elif (start and audit_input.review_date<start) or (end and audit_input.review_date>end):
            issue(failures,"certificate_outside_validity","审核基准日期不在证明有效期内。","B001.4",group.get("valid_from"),group.get("valid_until"))

    if failures or gaps:
        label = "reject" if failures else "ambiguous"
        return result(label,"applicable",*(failures or gaps)[0])
    active_facts = [fact for group in (*active_labels,*active_certs) for fact in group.values()]
    return result("pass","applicable","all_checks_satisfied",
                  f"标签满足 B001 {policy.version} 的 {policy.tag_threshold_mm} mm 载体要求，型号、材料编号和证明有效期均符合。",
                  ("B001.1","B001.2","B001.3","B001.4"),active_facts)
