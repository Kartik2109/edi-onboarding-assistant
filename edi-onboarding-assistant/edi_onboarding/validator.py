"""Step 4: apply a rules dict (the generated JSON) to a real X12 document.

Works on plain dicts so it can run anywhere. Known limits: loop structure is
not enforced (mandatory-inside-loop is checked document-wide), and segment
order is not checked.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .x12 import Segment, X12ParseError, parse_x12

_TYPE_PATTERNS = {
    "N0": re.compile(r"^-?\d+$"),
    "R": re.compile(r"^-?(\d+\.?\d*|\.\d+)$"),
    "DT": re.compile(r"^(\d{6}|\d{8})$"),
    "TM": re.compile(r"^\d{4}(\d{2}(\d{1,2})?)?$"),
}


@dataclass
class Issue:
    severity: str  # "error" | "warning"
    code: str
    message: str
    segment: str | None = None
    position: str | None = None  # e.g. "PO1-04"
    segment_index: int | None = None


@dataclass
class ValidationReport:
    valid: bool
    issues: list[Issue] = field(default_factory=list)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "error"]

    def to_dict(self) -> dict:
        return {
            "valid": self.valid,
            "error_count": len(self.errors),
            "warning_count": len(self.issues) - len(self.errors),
            "issues": [i.__dict__ for i in self.issues],
        }


def validate_document(rules: dict, edi: str) -> ValidationReport:
    issues: list[Issue] = []

    def add(sev, code, msg, seg=None, pos=None, index=None):
        issues.append(Issue(sev, code, msg, seg, pos, index))

    try:
        delims, segs = parse_x12(edi)
    except X12ParseError as exc:
        add("error", "PARSE", str(exc))
        return ValidationReport(False, issues)

    env = rules.get("envelope") or {}
    first = lambda sid, after=-1: next((s for s in segs if s.id == sid and s.index > after), None)  # noqa: E731
    isa, gs, st = first("ISA"), first("GS"), first("ST")
    se = first("SE", st.index) if st else None
    ge, iea = first("GE"), first("IEA")
    for name, seg in (("GS", gs), ("ST", st), ("SE", se), ("GE", ge), ("IEA", iea)):
        if seg is None:
            add("error", "MISSING_ENVELOPE_SEGMENT", f"Missing {name} segment")
    if not (isa and gs and st and se and ge and iea):
        return ValidationReport(False, issues)

    # --- delimiters and envelope values -----------------------------------
    for key, actual, label in (
        ("element_separator", delims.element, "element separator"),
        ("sub_element_separator", delims.sub_element, "sub-element separator"),
        ("segment_terminator", delims.segment, "segment terminator"),
    ):
        exp = env.get(key)
        if exp and exp != actual:
            add("error", "DELIMITER", f"Expected {label} {exp!r}, found {actual!r}", "ISA")

    def eq(key, seg, pos, label):
        exp = env.get(key)
        if not exp:
            return
        got = seg.get(pos).strip()
        if got != str(exp).strip():
            add("error", "ENVELOPE_MISMATCH", f"{label} expected '{exp}', found '{got}'",
                seg.id, f"{seg.id}-{pos:02d}", seg.index)

    eq("isa_sender_qualifier", isa, 5, "ISA05 sender qualifier")
    eq("isa_sender_id", isa, 6, "ISA06 sender ID")
    eq("isa_receiver_qualifier", isa, 7, "ISA07 receiver qualifier")
    eq("isa_receiver_id", isa, 8, "ISA08 receiver ID")
    eq("gs_sender_id", gs, 2, "GS02 sender code")
    eq("gs_receiver_id", gs, 3, "GS03 receiver code")
    eq("x12_version", gs, 8, "GS08 version")

    # --- control structure -------------------------------------------------
    tset = rules.get("transaction_set")
    if tset and st.get(1) != tset:
        add("error", "TRANSACTION_SET", f"ST01 expected '{tset}', found '{st.get(1)}'", "ST", "ST-01", st.index)
    if se.get(2) != st.get(2):
        add("error", "CONTROL_NUMBER", f"SE02 '{se.get(2)}' does not match ST02 '{st.get(2)}'", "SE", "SE-02", se.index)
    expected_count = se.index - st.index + 1
    if se.get(1) != str(expected_count):
        add("error", "SEGMENT_COUNT", f"SE01 is '{se.get(1)}' but the set has {expected_count} segments", "SE", "SE-01", se.index)
    if iea.get(2) != isa.get(13):
        add("error", "CONTROL_NUMBER", f"IEA02 '{iea.get(2)}' does not match ISA13 '{isa.get(13)}'", "IEA", "IEA-02", iea.index)
    if ge.get(2) != gs.get(6):
        add("error", "CONTROL_NUMBER", f"GE02 '{ge.get(2)}' does not match GS06 '{gs.get(6)}'", "GE", "GE-02", ge.index)

    # --- body segments -----------------------------------------------------
    body = [s for s in segs if st.index < s.index < se.index]
    seg_rules = rules.get("segments") or []
    by_id: dict[str, list[tuple[int, dict]]] = {}
    for i, r in enumerate(seg_rules):
        by_id.setdefault(r["id"], []).append((i, r))

    def matches(r: dict, seg: Segment) -> bool:
        qpos = r.get("qualifier_position")
        quals = set(r.get("required_qualifiers") or []) | set(r.get("allowed_qualifiers") or [])
        return seg.get(qpos) in quals if qpos and quals else True

    counts = {i: 0 for i in range(len(seg_rules))}
    for seg in body:
        cands = by_id.get(seg.id)
        if not cands:
            add("warning", "UNEXPECTED_SEGMENT", f"Segment {seg.id} is not described in the rules", seg.id, None, seg.index)
            continue
        hit = next(((i, r) for i, r in cands if matches(r, seg)), None)
        if hit is None:
            qpos = next((r.get("qualifier_position") for _, r in cands if r.get("qualifier_position")), 1)
            add("error", "INVALID_QUALIFIER", f"{seg.id}{qpos:02d} value '{seg.get(qpos)}' is not an allowed qualifier",
                seg.id, f"{seg.id}-{qpos:02d}", seg.index)
            continue
        idx, rule = hit
        counts[idx] += 1
        _check_elements(rule, seg, add)

    for idx, r in enumerate(seg_rules):
        qpos, req_quals = r.get("qualifier_position"), r.get("required_qualifiers") or []
        if req_quals and qpos:
            for q in req_quals:
                if not any(s.id == r["id"] and s.get(qpos) == q for s in body):
                    add("error", "MISSING_QUALIFIER", f"Mandatory {r['id']} with {r['id']}{qpos:02d}='{q}' not found", r["id"], f"{r['id']}-{qpos:02d}")
        elif r.get("requirement") == "M" and counts[idx] == 0:
            add("error", "MISSING_SEGMENT", f"Mandatory segment {r['id']} ({r.get('name', '')}) not found", r["id"])
        max_use = r.get("max_use")
        if max_use and not r.get("loop") and counts[idx] > max_use:
            add("error", "TOO_MANY", f"Segment {r['id']} used {counts[idx]} times (max {max_use})", r["id"])

    return ValidationReport(valid=not any(i.severity == "error" for i in issues), issues=issues)


def _check_elements(rule: dict, seg: Segment, add) -> None:
    for el in rule.get("elements") or []:
        pos = el["position"]
        where = f"{seg.id}-{pos:02d}"
        value = seg.get(pos)
        if value == "":
            if el.get("requirement") == "M":
                add("error", "MISSING_ELEMENT", f"{where} ({el.get('name', '')}) is mandatory but empty", seg.id, where, seg.index)
            continue
        max_len, min_len = el.get("max_length"), el.get("min_length")
        if max_len is not None and len(value) > max_len:
            add("error", "TOO_LONG", f"{where} is {len(value)} chars (max {max_len})", seg.id, where, seg.index)
        if min_len is not None and len(value) < min_len:
            add("error", "TOO_SHORT", f"{where} is {len(value)} chars (min {min_len})", seg.id, where, seg.index)
        allowed = el.get("allowed_values") or []
        if allowed and value not in allowed:
            add("error", "INVALID_CODE", f"{where} value '{value}' not in {allowed}", seg.id, where, seg.index)
        pattern = _TYPE_PATTERNS.get(el.get("data_type", "AN"))
        if pattern and not pattern.match(value):
            add("error", "BAD_FORMAT", f"{where} value '{value}' is not a valid {el.get('data_type')}", seg.id, where, seg.index)
