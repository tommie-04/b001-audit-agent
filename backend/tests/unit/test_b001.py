from datetime import date

import pytest
from pydantic import ValidationError

from app.contracts import AuditInput, Evidence, Fact
from app.rules.b001 import evaluate_b001
from app.rules.registry import B001Policy


@pytest.fixture
def audit_fixture():
    def build(size_mm, version):
        threshold = {"3.0": 100, "3.1": 80}[version]
        policy = B001Policy(version=version, tag_threshold_mm=threshold, source_sha256="a" * 64)
        task = AuditInput(
            case_id="case-1", run_id="run-1", rule_id="B001",
            rule_version=version, policy_sha256=policy.sha256, review_date=date(2029, 7, 12),
            declaration={
                "market": "Q", "category": "桌面灯", "power_mode": "可充电",
                "declared_model": "EDU-753", "package_longest_edge_mm": size_mm,
            },
            materials=[
                {"material_id": "pack", "role": "package_photos", "page_index": 1, "sha256": "b" * 64},
                {"material_id": "cert", "role": "certificate_pages", "page_index": 1, "sha256": "c" * 64},
            ],
        )
        evidence = [
            Evidence(evidence_id="e-pack", run_id="run-1", material_id="pack", page_index=1, observation="标签与连接"),
            Evidence(evidence_id="e-cert", run_id="run-1", material_id="cert", page_index=1, observation="编号、型号与日期"),
        ]
        fields = [
            ("carrier", "tag-1", "attached_tag", "e-pack"),
            ("tag_connected", "tag-1", True, "e-pack"),
            ("label_model", "tag-1", "edu 753", "e-pack"),
            ("label_number", "tag-1", "QLAB-753826", "e-pack"),
            ("certificate_number", "cert-1", "QLAB-753826", "e-cert"),
            ("covered_models", "cert-1", ["EDU-753"], "e-cert"),
            ("valid_from", "cert-1", "2029-01-01", "e-cert"),
            ("valid_until", "cert-1", "2029-07-12", "e-cert"),
        ]
        facts = [
            Fact(kind=kind, subject_id=subject, value=value, state="known", evidence_ids=(eid,))
            for kind, subject, value, eid in fields
        ]
        return task, facts, evidence, policy
    return build


@pytest.mark.parametrize(
    ("size_mm", "version", "label"),
    [(80, "3.0", "pass"), (80, "3.1", "reject"),
     (90, "3.0", "pass"), (90, "3.1", "reject"),
     (100, "3.0", "reject"), (100, "3.1", "reject")],
)
def test_attached_tag_threshold(size_mm, version, label, audit_fixture):
    task, facts, evidence, policy = audit_fixture(size_mm, version)
    result = evaluate_b001(task, facts, evidence, policy)
    assert (result.label, result.applicability, result.execution_status) == (label, "applicable", "completed")
    assert "B001.2" in result.clause_ids
    assert "e-pack" in result.evidence_ids
    if label == "reject":
        assert result.reason_code == "carrier_not_allowed"
        assert result.evidence_ids == ("e-pack",)
    else:
        assert "e-cert" in result.evidence_ids


def test_frozen_policy_must_match_requested_version(audit_fixture):
    task, facts, evidence, _ = audit_fixture(90, "3.0")
    _, _, _, wrong_policy = audit_fixture(90, "3.1")
    result = evaluate_b001(task, facts, evidence, wrong_policy)
    assert (result.execution_status, result.label, result.error_code) == ("error", None, "policy_mismatch")


def test_cross_run_evidence_cannot_support_a_fact(audit_fixture):
    task, facts, evidence, policy = audit_fixture(90, "3.0")
    evidence[0] = evidence[0].model_copy(update={"run_id": "different-run"})
    result = evaluate_b001(task, facts, evidence, policy)
    assert (result.execution_status, result.label, result.error_code) == ("error", None, "invalid_evidence")


def test_evidence_rejects_reversed_bbox():
    with pytest.raises(ValidationError, match="ordered"):
        Evidence(evidence_id="e", run_id="r", material_id="p", page_index=1, bbox=(0.8, 0.1, 0.2, 0.9), observation="区域")


def test_date_after_expiry_is_rejected(audit_fixture):
    task, facts, evidence, policy = audit_fixture(90, "3.0")
    result = evaluate_b001(task.model_copy(update={"review_date": date(2029, 7, 13)}), facts, evidence, policy)
    assert (result.label, result.reason_code) == ("reject", "certificate_outside_validity")


def test_unreadable_connection_is_not_assumed(audit_fixture):
    task, facts, evidence, policy = audit_fixture(90, "3.0")
    facts[1] = Fact(kind="tag_connected", subject_id="tag-1", state="unreadable", evidence_ids=("e-pack",))
    result = evaluate_b001(task, facts, evidence, policy)
    assert (result.label, result.applicability) == ("ambiguous", "applicable")
    assert result.evidence_ids == ("e-pack",)


def test_split_labels_do_not_count_as_one(audit_fixture):
    task, facts, evidence, policy = audit_fixture(90, "3.0")
    facts[2] = facts[2].model_copy(update={"subject_id": "a-second-label"})
    result = evaluate_b001(task, facts, evidence, policy)
    assert (result.execution_status, result.label) == ("completed", "ambiguous")


def test_active_label_conflict_beats_mismatch_and_unknown(audit_fixture):
    task, facts, evidence, policy = audit_fixture(150, "3.1")
    other = Fact(kind="label_number",subject_id="label-2",value="QLAB-111111",state="known",evidence_ids=("e-pack",))
    result = evaluate_b001(task,[*facts,other],evidence,policy)
    assert (result.label,result.reason_code)==("ambiguous","active_label_number_conflict")


def test_void_status_is_per_subject(audit_fixture):
    task, facts, evidence, policy = audit_fixture(79,"3.1")
    old = Fact(kind="label_number",subject_id="old",value="QLAB-111111",state="known",evidence_ids=("e-pack",))
    stamp = Fact(kind="label_void",subject_id="old",value=True,state="known",evidence_ids=("e-pack",))
    assert evaluate_b001(task,[*facts,old,stamp],evidence,policy).label=="pass"
    stamp = stamp.model_copy(update={"subject_id":"tag-1"})
    assert evaluate_b001(task,[*facts,stamp],evidence,policy).reason_code=="only_void_material"


def test_same_number_certificates_with_different_dates(audit_fixture):
    task,facts,evidence,policy=audit_fixture(150,"3.1")
    extra=[f.model_copy(update={"subject_id":"old-cert"}) for f in facts[4:]]
    extra[-1]=extra[-1].model_copy(update={"value":"2028-07-12"})
    assert evaluate_b001(task,facts+extra,evidence,policy).reason_code=="certificate_validity_conflict"
    stamp=Fact(kind="certificate_void",subject_id="old-cert",value=True,state="known",evidence_ids=("e-cert",))
    assert evaluate_b001(task,[*facts,*extra,stamp],evidence,policy).reason_code=="carrier_not_allowed"


def test_definite_failure_wins_over_unreadable(audit_fixture):
    task,facts,evidence,policy=audit_fixture(79,"3.1")
    facts[2]=Fact(kind="label_model",subject_id="tag-1",state="unreadable",evidence_ids=("e-pack",))
    facts[4]=facts[4].model_copy(update={"value":"QLAB-999999"})
    assert evaluate_b001(task,facts,evidence,policy).reason_code=="certificate_number_mismatch"


def test_missing_material_and_supplemental_roles(audit_fixture):
    task,facts,evidence,policy=audit_fixture(79,"3.1")
    task=task.model_copy(update={"materials":task.materials[:1]})
    assert evaluate_b001(task,facts[:4],evidence[:1],policy).reason_code=="required_material_missing"


def test_lone_tag_cannot_establish_connection(audit_fixture):
    task,facts,evidence,policy=audit_fixture(79,"3.1")
    tag = task.materials[0].model_copy(update={"role":"tag_photos"})
    task=task.model_copy(update={"materials":(tag,task.materials[1])})
    facts[1]=Fact(kind="tag_connected",subject_id="tag-1",state="unreadable",evidence_ids=("e-pack",))
    assert evaluate_b001(task,facts,evidence,policy).label=="ambiguous"


def test_scope_and_unknown_processing(audit_fixture):
    task,facts,evidence,policy=audit_fixture(79,"3.0")
    decl=task.declaration.model_copy(update={"power_mode":None})
    assert evaluate_b001(task.model_copy(update={"declaration":decl}),facts,evidence,policy).applicability=="unknown"
    decl=decl.model_copy(update={"category":"其他"})
    assert evaluate_b001(task.model_copy(update={"declaration":decl}),facts,evidence,policy).applicability=="not_applicable"


@pytest.mark.parametrize("version", ["3.0", "3.1"])
def test_outer_package_with_connected_tag_requires_review(audit_fixture, version):
    task, facts, evidence, policy = audit_fixture(90, version)
    facts[0] = facts[0].model_copy(update={"value": "outer_package"})
    result = evaluate_b001(task, facts, evidence, policy)
    assert (result.label, result.reason_code) == ("ambiguous", "carrier_conflict")
    assert result.clause_ids == ("B001.2",)
    assert "e-pack" in result.evidence_ids
    # The same package, without contradictory evidence, remains eligible.
    del facts[1]
    assert evaluate_b001(task, facts, evidence, policy).label == "pass"
