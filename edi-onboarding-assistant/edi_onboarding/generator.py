"""Step 3b: build a sample X12 file that follows a rules dict."""
from __future__ import annotations

from datetime import datetime

_FUNCTIONAL_ID = {"850": "PO", "855": "PR", "856": "SH", "810": "IN", "860": "PC", "820": "RA", "997": "FA"}


def _pad(value: str, width: int) -> str:
    return value[:width].ljust(width)


def _fill(el: dict, seg_id: str, pos: int, po1_count: int) -> str:
    allowed = el.get("allowed_values") or []
    if allowed:
        return allowed[0]
    lo, hi = el.get("min_length") or 1, el.get("max_length")
    kind = el.get("data_type", "AN")
    if seg_id == "CTT" and pos == 1:
        return str(po1_count)
    if kind == "DT":
        return "260101" if hi == 6 else "20260101"
    if kind == "TM":
        return "1200"
    if kind == "N0":
        value = "1".zfill(lo)
    elif kind == "R":
        value = "1.00" if (hi or 4) >= 4 else "1"
    else:
        value = "TEST"
        value = value.ljust(lo, "X")
    return value[:hi] if hi else value


def generate_sample(rules: dict, control_number: int = 1, include_optional: bool = False) -> str:
    env = rules.get("envelope") or {}
    tset = rules.get("transaction_set", "850")
    es = env.get("element_separator") or "*"
    st_ = env.get("segment_terminator") or "~"
    sub = env.get("sub_element_separator") or ">"
    version = env.get("x12_version") or "004010"
    now = datetime(2026, 1, 1, 12, 0)

    snd_q, rcv_q = env.get("isa_sender_qualifier") or "ZZ", env.get("isa_receiver_qualifier") or "ZZ"
    snd, rcv = env.get("isa_sender_id") or "SENDERID", env.get("isa_receiver_id") or "RECEIVERID"
    gs_snd, gs_rcv = env.get("gs_sender_id") or snd.strip(), env.get("gs_receiver_id") or rcv.strip()
    ctl = f"{control_number:09d}"
    isa = es.join([
        "ISA", "00", " " * 10, "00", " " * 10, _pad(snd_q, 2), _pad(snd, 15), _pad(rcv_q, 2), _pad(rcv, 15),
        now.strftime("%y%m%d"), now.strftime("%H%M"), "^" if version.startswith("005") else "U",
        version[:5], ctl, "0", "T", sub,
    ])
    assert len(isa) == 105, f"ISA must be 105 chars before the terminator, got {len(isa)}"

    seg_rules = rules.get("segments") or []

    def emit_count(r: dict) -> int:
        return len(r.get("required_qualifiers") or []) or 1

    po1_count = sum(emit_count(r) for r in seg_rules if r["id"] == "PO1" and r.get("requirement") == "M") or 1

    body: list[str] = []
    for r in seg_rules:
        quals = list(r.get("required_qualifiers") or [])
        if not quals and r.get("requirement") != "M":
            if not include_optional:
                continue
            quals = list((r.get("allowed_qualifiers") or [])[:1])
        qpos = r.get("qualifier_position")
        for q in quals or [None]:
            by_pos = {e["position"]: e for e in r.get("elements") or []}
            top = max([*by_pos, qpos or 0], default=0)
            vals = []
            for pos in range(1, top + 1):
                el = by_pos.get(pos)
                if q is not None and pos == qpos:
                    vals.append(q)
                elif el and el.get("requirement") == "M":
                    vals.append(_fill(el, r["id"], pos, po1_count))
                else:
                    vals.append("")
            while vals and vals[-1] == "":
                vals.pop()
            if not vals and r.get("requirement") != "M":
                continue  # optional segment with nothing mandatory to say
            body.append(es.join([r["id"], *vals]))

    group_ctl = "1"
    st_seg = es.join(["ST", tset, "0001"])
    se_seg = es.join(["SE", str(len(body) + 2), "0001"])
    gs_seg = es.join(["GS", _FUNCTIONAL_ID.get(tset, "XX"), gs_snd, gs_rcv, now.strftime("%Y%m%d"),
                      now.strftime("%H%M"), group_ctl, "X", version])
    segments = [isa, gs_seg, st_seg, *body, se_seg, es.join(["GE", "1", group_ctl]), es.join(["IEA", "1", ctl])]
    return "".join(s + st_ + "\n" for s in segments)
