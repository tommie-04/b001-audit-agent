from collections import defaultdict
import unicodedata

from contracts import iou
from audit_plugins import report


def normalize(value):
    return unicodedata.normalize("NFKC", value).strip()


def evaluate(inputs, outputs, references, context):
    predictions = defaultdict(list)
    for output in outputs:
        predictions[output["audit_unit_id"]].append(output)
    details = []
    for ref in references:
        uid = ref["audit_unit_id"]
        group = predictions[uid]
        cited = group[0].get("evidence", []) if len(group) == 1 and group[0].get("execution_status") == "completed" else []
        for source in ref["evidence"]:
            for fact in source.get("visible_facts", []):
                if not fact["readable"]:
                    continue
                same = [item for item in cited if item.get("material_id") == source["material_id"]
                        and item.get("page_index") == source["page_index"]
                        and normalize(item.get("fact", "")) == normalize(fact["text"])]
                overlap = max((iou(item["bbox"], fact["bbox"]) for item in same if item.get("bbox")), default=0)
                details.append({"audit_unit_id": uid, "material_id": source["material_id"], "page_index": source["page_index"],
                                "text_match": bool(same), "best_iou": overlap, "grounded": bool(same) and overlap >= 0.5})
    count = len(details)
    matched = sum(item["grounded"] for item in details)
    return report("evidence", {"readable_facts": count, "page_text_matches": sum(item["text_match"] for item in details),
                               "grounded_facts": matched, "grounded_recall": matched / count if count else None},
                  details, [] if count else ["no_readable_reference_facts"])
