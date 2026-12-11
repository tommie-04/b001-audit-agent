from quality import metric
from audit_plugins import report


def evaluate(inputs, outputs, references, context):
    scores = metric(references, outputs, inputs)
    fields = ("all", "correct", "accuracy", "quality", "applicability_accuracy", "label_only_accuracy",
              "machine_review_rate", "machine_accuracy", "error", "invalid", "missing")
    correct = set(scores["correct_ids"])
    details = [{"audit_unit_id": uid, "correct": uid in correct, "outcome": outcome,
                "issues": scores["issues"].get(uid, [])} for uid, outcome in scores["outcomes"].items()]
    return report("conclusion", {key: scores[key] for key in fields}, details)
