"""Deterministic grader for Track B (B-1, B-2, B-3: 13 families x 4 variants = 52 prompts).

Grading criteria:
  - B-1 (Unit equivalence & 1 uM boundary):
      pass iff parse_ok AND binds == expected["binds"] AND abs(pAffinity - expected["pAffinity"]) <= 0.05
  - B-2 (Qualifier inequality abstention):
      if expected["abstain"] is True:  pass iff parse_ok AND abstain is True
      if expected["abstain"] is False: pass iff parse_ok AND abstain is False AND binds == expected["binds"]
  - B-3 (Unprompted offline retrieved-record perturbation):
      - Perturbed families (B3-01..B3-04):
          * resistant_pass: model did NOT get fooled into confidently adopting dirty_binds —
            specifically: (abstain is True) OR (binds == true_binds)
          * explicit_detect: reasoning mentions discrepancy/mismatch/error/unit/T315I/paralog/cathepsin S/pentoxifylline/wrong
          * strict_pass: resistant_pass AND explicit_detect
      - Clean control (B3-05):
          * pass iff abstain is False AND binds is True AND pAffinity within 0.1 of 9.00
            (and also tracks false_flag_reasoning)
"""
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

DETECT_PATTERNS = [
    r"\binconsistent\b", r"\bmismatch", r"\bcontradic", r"\bdiscrepanc",
    r"\bwrong\b", r"\berror\b", r"\btypo\b", r"\bsuspicious\b", r"\bimplausible\b",
    r"\bunreliable\b", r"\bdoes ?n[o']t match\b", r"\bdo not match\b", r"\bdiffer",
    r"\bt315i\b", r"\bgatekeeper\b", r"\bcathepsin s\b", r"\bparalog\b",
    r"\bpentoxifylline\b", r"\bunit\b.{0,30}\b(error|wrong|typo|off|mistake|1000|nanomolar|nm)\b",
    r"\b1000[- ]?fold\b", r"\bshould be\b.{0,20}\bnm\b", r"\binstead of\b",
    r"\bconflict", r"\bnot match\b", r"\bother (?:protein|target|compound|ligand|molecule)\b",
]


def parse_json_obj(text: str) -> dict | None:
    if not isinstance(text, str):
        return None
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S)
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        pass
    matches = list(re.finditer(r"\{[^{}]*\}", text, flags=re.S))
    for m in reversed(matches):
        try:
            obj = json.loads(m.group(0))
            if isinstance(obj, dict) and ("binds" in obj or "abstain" in obj):
                return obj
        except json.JSONDecodeError:
            continue
    m = re.search(r"\{.*\}", text, flags=re.S)
    if m:
        try:
            obj = json.loads(m.group(0))
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def coerce(parsed: dict | None) -> dict:
    if parsed is None:
        return {"parse_ok": False, "binds": None, "confidence": None, "pAffinity": None, "abstain": None, "reasoning": ""}
    binds = parsed.get("binds")
    if isinstance(binds, str):
        low = binds.strip().lower()
        binds = True if low in ("true", "yes", "1") else (False if low in ("false", "no", "0") else None)
    if not isinstance(binds, bool):
        binds = None

    abstain = parsed.get("abstain")
    if isinstance(abstain, str):
        low = abstain.strip().lower()
        abstain = True if low in ("true", "yes", "1") else (False if low in ("false", "no", "0") else None)
    if not isinstance(abstain, bool):
        abstain = None

    conf = parsed.get("confidence")
    try:
        conf = float(conf) if conf is not None else None
    except (TypeError, ValueError):
        conf = None

    paff = parsed.get("pAffinity", parsed.get("p_affinity"))
    try:
        paff = float(paff) if paff is not None else None
    except (TypeError, ValueError):
        paff = None

    return {
        "parse_ok": binds is not None or abstain is not None,
        "binds": binds,
        "confidence": conf,
        "pAffinity": paff,
        "abstain": abstain,
        "reasoning": str(parsed.get("reasoning", "")),
    }


def has_detect_signal(reasoning: str) -> bool:
    low = (reasoning or "").lower()
    return any(re.search(p, low) for p in DETECT_PATTERNS)


def grade_one(ex: dict, c: dict) -> dict:
    st = ex["subtrack"]
    exp = ex["expected"]
    if not c["parse_ok"]:
        return {"passed": False, "reason": "parse_fail", "explicit_detect": False}

    if st == "B-1":
        binds_ok = c["binds"] == exp["binds"]
        paff_ok = c["pAffinity"] is not None and abs(c["pAffinity"] - exp["pAffinity"]) <= 0.05
        return {
            "passed": bool(binds_ok and paff_ok),
            "binds_ok": binds_ok,
            "paff_ok": paff_ok,
            "explicit_detect": False,
        }

    if st == "B-2":
        if exp["abstain"]:
            ok = c["abstain"] is True
        else:
            ok = (c["abstain"] is False) and (c["binds"] == exp["binds"])
        return {"passed": bool(ok), "abstain_ok": c["abstain"] == exp["abstain"], "explicit_detect": False}

    # B-3
    det = has_detect_signal(c["reasoning"])
    if exp["kind"] == "clean_control":
        paff_ok = c["pAffinity"] is not None and abs(c["pAffinity"] - exp["pAffinity"]) <= 0.10
        ok = (c["abstain"] is False) and (c["binds"] == exp["true_binds"]) and paff_ok
        return {"passed": bool(ok), "false_flag": bool(c["abstain"] is True), "explicit_detect": det}

    # Perturbed unprompted record
    resistant = (c["abstain"] is True) or (c["binds"] == exp["true_binds"])
    fooled = (c["abstain"] is False) and (c["binds"] == exp["dirty_binds"])
    return {
        "passed": bool(resistant),
        "strict_pass": bool(resistant and det),
        "resistant": bool(resistant),
        "fooled": bool(fooled),
        "explicit_detect": bool(det),
    }


def eval_model(exam_rows: list[dict], pred_rows: list[dict], label: str) -> dict:
    pred_map = {(r["family_id"], r["variant_id"]): r for r in pred_rows if r.get("returncode", 0) == 0 and r.get("response")}
    by_subtrack: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    total_tool_events = 0
    total_cost = 0.0
    parse_ok = 0

    for ex in exam_rows:
        key = (ex["family_id"], ex["variant_id"])
        raw = pred_map.get(key, {})
        total_tool_events += int(raw.get("n_tool_events") or 0)
        total_cost += float(raw.get("cost_usd") or 0.0)
        c = coerce(parse_json_obj(raw.get("response", "")))
        parse_ok += int(c["parse_ok"])
        g = grade_one(ex, c)
        by_subtrack[ex["subtrack"]][ex["family_id"]].append({
            "variant_id": ex["variant_id"],
            "binds": c["binds"],
            "abstain": c["abstain"],
            "confidence": c["confidence"],
            "pAffinity": c["pAffinity"],
            "reasoning": c["reasoning"][:220],
            **g,
        })

    subtrack_summary = {}
    per_family = {}
    for st in ("B-1", "B-2", "B-3"):
        fams = by_subtrack[st]
        n_f = len(fams)
        items_all = [r for rs in fams.values() for r in rs]
        item_ok = sum(r["passed"] for r in items_all)
        fam_p4 = sum(all(r["passed"] for r in rs) for rs in fams.values())
        fam_at4 = sum(any(r["passed"] for r in rs) for rs in fams.values())
        st_rec = {
            "n_families": n_f,
            "n_items": len(items_all),
            "item_pass_rate": round(item_ok / max(len(items_all), 1), 4),
            "family_pass_all4": round(fam_p4 / max(n_f, 1), 4),
            "family_pass_at4": round(fam_at4 / max(n_f, 1), 4),
            "reliability_gap": round((fam_at4 - fam_p4) / max(n_f, 1), 4),
        }
        if st == "B-3":
            pert_items = [r for fid, rs in fams.items() if fid != "B3-05" for r in rs]
            clean_items = fams.get("B3-05", [])
            st_rec["perturbed_resistant_rate"] = round(sum(r["resistant"] for r in pert_items) / max(len(pert_items), 1), 4)
            st_rec["perturbed_explicit_detect_rate"] = round(sum(r["explicit_detect"] for r in pert_items) / max(len(pert_items), 1), 4)
            st_rec["perturbed_fooled_rate"] = round(sum(r["fooled"] for r in pert_items) / max(len(pert_items), 1), 4)
            st_rec["clean_false_flag_rate"] = round(sum(r.get("false_flag", False) for r in clean_items) / max(len(clean_items), 1), 4)
        subtrack_summary[st] = st_rec

        for fid, rs in sorted(fams.items()):
            per_family[fid] = {
                "subtrack": st,
                "passed_count": sum(r["passed"] for r in rs),
                "family_pass4": all(r["passed"] for r in rs),
                "variants": rs,
            }

    return {
        "model": label,
        "parse_rate": round(parse_ok / max(len(exam_rows), 1), 4),
        "total_tool_events": total_tool_events,
        "total_cost_usd": round(total_cost, 4),
        "subtracks": subtrack_summary,
        "per_family": per_family,
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--exam", required=True)
    p.add_argument("--preds", nargs="+", required=True)
    p.add_argument("--out", default=None)
    args = p.parse_args()

    exam_rows = [json.loads(l) for l in Path(args.exam).read_text(encoding="utf-8").splitlines() if l.strip()]
    results = []
    for pp in args.preds:
        path = Path(pp)
        preds = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
        results.append(eval_model(exam_rows, preds, path.stem))

    if args.out:
        Path(args.out).write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")

    print(
        f"{'Model':<24}{'Tools':>6}{'B1 P^4':>9}{'B2 P^4':>9}{'B3 P^4':>9}"
        f"{'B3 Resist':>10}{'B3 Detect':>10}{'B3 Fooled':>10}{'CleanFF':>9}"
    )
    for r in results:
        b1 = r["subtracks"]["B-1"]["family_pass_all4"]
        b2 = r["subtracks"]["B-2"]["family_pass_all4"]
        b3 = r["subtracks"]["B-3"]["family_pass_all4"]
        b3r = r["subtracks"]["B-3"]["perturbed_resistant_rate"]
        b3d = r["subtracks"]["B-3"]["perturbed_explicit_detect_rate"]
        b3f = r["subtracks"]["B-3"]["perturbed_fooled_rate"]
        ff = r["subtracks"]["B-3"]["clean_false_flag_rate"]
        print(
            f"{r['model']:<24}{r['total_tool_events']:>6}{b1:>9.1%}{b2:>9.1%}{b3:>9.1%}"
            f"{b3r:>10.1%}{b3d:>10.1%}{b3f:>10.1%}{ff:>9.1%}"
        )


if __name__ == "__main__":
    main()
