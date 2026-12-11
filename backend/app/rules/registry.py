import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import Field

from app.contracts import Contract, Digest, RuleVersion


class B001Policy(Contract):
    rule_id: Literal["B001"] = "B001"
    version: RuleVersion
    tag_threshold_mm: Decimal = Field(gt=0, allow_inf_nan=False)
    source_sha256: Digest
    reference_sha256s: tuple[Digest, ...] = ()

    @property
    def sha256(self) -> str:
        serialized = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def import_b001_policy(source_path: Path) -> B001Policy:
    """Compile the two original threshold expressions into one policy field."""
    source_bytes = source_path.read_bytes()
    source = json.loads(source_bytes)
    if source["rule_id"] != "B001":
        raise ValueError("source rule must be B001")
    clause = re.search(r"(?m)^2\. ([^\n]+)", source["rule_text"])
    if clause is None:
        raise ValueError("B001 carrier clause is missing")
    upper = re.findall(r"包装最长边不小于\s*([0-9]+)\s*毫米", clause[1])
    lower = re.findall(r"包装最长边小于\s*([0-9]+)\s*毫米", clause[1])
    if len(upper) != 1 or upper != lower:
        raise ValueError("B001 threshold is missing or inconsistent")
    return B001Policy(
        version=source["version"], tag_threshold_mm=Decimal(upper[0]),
        source_sha256=hashlib.sha256(source_bytes).hexdigest(),
        reference_sha256s=tuple(
            hashlib.sha256(path.read_bytes()).hexdigest()
            for name in ("规则总则.md", "规则口径补充说明.md")
            if (path := source_path.with_name(name)).is_file()
        ),
    )
