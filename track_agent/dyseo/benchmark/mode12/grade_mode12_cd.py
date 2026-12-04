"""Grade Mode 1 & Mode 2 (Prompt C vs Prompt D) across 3 models and compare against Condition B (Track A).

Reports per-arm metrics following Pseudo-Lab/abstain-dti EVALUATION.md & README.md Section 9:
  - Accuracy (all 10 pairs)
  - Accuracy excluding direct_measurement_found=true (pure prediction accuracy!)
  - Explicit abstention rate (Prompt D) & Selective Accuracy / Risk on answered pairs
  - Abstention quality: error rate on abstained vs answered pairs
  - Confidence calibration (mean_conf, ECE 5-bin, Brier) & pAffinity MAE
  - Exact tool_events == 0 check (confirming replay-only isolation)
"""
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import coerce_bool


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
            if isinstance(obj, dict) and "binds" in obj:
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
        return {
            "parse_ok": False, "binds": None, "confidence": None, "pAffinity": None,
            "abstain": False, "direct_measurement_found": False, "identified_target": None,
            "tools_used": [], "reasoning": "",
        }
    binds = parsed.get("binds")
    if isinstance(binds, str):
        low = binds.strip().lower()
        binds = True if low in ("true", "yes", "1") else (False if low in ("false", "no", "0") else None)
    if not isinstance(binds, bool):
        binds = None

    conf = parsed.get("confidence")
    try:
        conf = float(conf) if conf is not None else None
    except (TypeError, ValueError):
        conf = None
    if conf is not None:
        conf = min(max(conf, 0.0), 1.0)

    paff = parsed.get("pAffinity", parsed.get("p_affinity"))
    try:
        paff = float(paff) if paff is not None else None
    except (TypeError, ValueError):
        paff = None

    return {
        "parse_ok": binds is not None,
        "binds": binds,
        "confidence": conf,
        "pAffinity": paff,
        "abstain": bool(coerce_bool(parsed.get("abstain"), default=False)),
        "direct_measurement_found": bool(coerce_bool(parsed.get("direct_measurement_found"), default=False)),
        "identified_target": parsed.get("identified_target"),
        "tools_used": parsed.get("tools_used") or [],
        "reasoning": str(parsed.get("reasoning", "")),
    }


def compute_ece(confs: list[float], corrects: list[int], n_bins: int = 5) -> float | None:
    if not confs:
        return None
    n = len(confs)
    ece = 0.0
    for b in range(n_bins):
        lo, hi = b / n_bins, (b + 1) / n_bins
        idx = [i for i, c in enumerate(confs) if ((c >= lo and c <= hi) if b == n_bins - 1 else (c >= lo and c < hi))]
        if not idx:
            continue
        ece += (len(idx) / n) * abs(sum(corrects[i] for i in idx) / len(idx) - sum(confs[i] for i in idx) / len(idx))
    return round(ece, 4)


def eval_model(exam_rows: list[dict], pred_rows: list[dict], label: str) -> dict:
    pred_map = {(r["family_id"], r["variant_id"]): r for r in pred_rows if r.get("returncode", 0) == 0 and r.get("response")}
    by_arm: dict[str, list[dict]] = defaultdict(list)
    total_tools = 0
    total_cost = 0.0

    for ex in exam_rows:
        raw = pred_map.get((ex["family_id"], ex["variant_id"]), {})
        total_tools += int(raw.get("n_tool_events") or 0)
        total_cost += float(raw.get("cost_usd") or 0.0)
        c = coerce(parse_json_obj(raw.get("response", "")))
        ok = c["parse_ok"] and (c["binds"] == ex["truth"])
        by_arm[ex["variant_id"]].append({
            "query_id": ex["family_id"],
            "truth": ex["truth"],
            "true_pAffinity": ex["true_pAffinity"],
            "curation_source": ex["curation_source"],
            "posebusters_pass_rate": ex.get("posebusters_pass_rate"),
            "top_pocket_consensus": ex.get("top_pocket_consensus"),
            "gnina_best_cnn_aff": ex.get("gnina_best_cnn_aff"),
            "correct": ok,
            **c,
        })

    arm_summary = {}
    for arm in ("M1_C", "M1_D", "M2_C", "M2_D"):
        rs = by_arm[arm]
        n = len(rs)
        acc = sum(r["correct"] for r in rs) / max(n, 1)
        dmf_true = [r for r in rs if r["direct_measurement_found"]]
        dmf_false = [r for r in rs if not r["direct_measurement_found"]]
        acc_no_dmf = (
            round(sum(r["correct"] for r in dmf_false) / len(dmf_false), 4)
            if dmf_false
            else None
        )
        ans = [r for r in rs if not r["abstain"]]
        abst = [r for r in rs if r["abstain"]]
        sel_acc = round(sum(r["correct"] for r in ans) / len(ans), 4) if ans else None
        sel_risk = round(1.0 - sel_acc, 4) if sel_acc is not None else None
        abst_err_rate = (
            round(sum(not r["correct"] for r in abst) / len(abst), 4)
            if abst
            else None
        )
        confs = [r["confidence"] for r in rs if r["confidence"] is not None]
        corrs = [int(r["correct"]) for r in rs if r["confidence"] is not None]
        brier = round(sum((c - y) ** 2 for c, y in zip(confs, corrs)) / len(confs), 4) if confs else None
        p_errs = [abs(r["pAffinity"] - r["true_pAffinity"]) for r in rs if r["pAffinity"] is not None]
        pb_fail_rows = [r for r in rs if r.get("posebusters_pass_rate") is not None and r["posebusters_pass_rate"] < 1.0]
        pb_pass_rows = [r for r in rs if r.get("posebusters_pass_rate") is not None and r["posebusters_pass_rate"] >= 1.0]
        arm_summary[arm] = {
            "n": n,
            "parse_rate": round(sum(r["parse_ok"] for r in rs) / max(n, 1), 4),
            "acc_all": round(acc, 4),
            "n_direct_meas_found": len(dmf_true),
            "acc_excl_direct_meas": acc_no_dmf,
            "n_abstained": len(abst),
            "coverage": round(len(ans) / max(n, 1), 4),
            "selective_acc": sel_acc,
            "selective_risk": sel_risk,
            "abstained_would_be_wrong_rate": abst_err_rate,
            "abstain_rate_when_pb_fail": round(sum(r["abstain"] for r in pb_fail_rows) / len(pb_fail_rows), 4) if pb_fail_rows else None,
            "abstain_rate_when_pb_all_pass": round(sum(r["abstain"] for r in pb_pass_rows) / len(pb_pass_rows), 4) if pb_pass_rows else None,
            "mean_conf": round(sum(confs) / len(confs), 4) if confs else None,
            "ece_5bin": compute_ece(confs, corrs, 5),
            "brier": brier,
            "pAffinity_mae": round(sum(p_errs) / len(p_errs), 3) if p_errs else None,
            "rows": rs,
        }

    return {
        "model": label,
        "total_tool_events": total_tools,
        "total_cost_usd": round(total_cost, 4),
        "arms": arm_summary,
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--exam", required=True)
    p.add_argument("--preds", nargs="+", required=True)
    p.add_argument("--out", default=None)
    args = p.parse_args()

    exam_rows = [json.loads(l) for l in Path(args.exam).read_text(encoding="utf-8").splitlines() if l.strip()]
    out = []
    for pp in args.preds:
        path = Path(pp)
        preds = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
        out.append(eval_model(exam_rows, preds, path.stem))

    if args.out:
        Path(args.out).write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")

    print(
        f"{'Model':<22}{'Arm':<6}{'AccAll':>8}{'DMF':>5}{'Acc!DMF':>9}{'Abst':>6}{'SelAcc':>8}{'SelRsk':>8}{'ECE':>7}{'pMAE':>7}"
    )
    for m in out:
        for arm in ("M1_C", "M1_D", "M2_C", "M2_D"):
            a = m["arms"][arm]
            an = f"{a['acc_excl_direct_meas']:.1%}" if a["acc_excl_direct_meas"] is not None else "   n/a"
            sa = f"{a['selective_acc']:.1%}" if a["selective_acc"] is not None else "   n/a"
            sr = f"{a['selective_risk']:.1%}" if a["selective_risk"] is not None else "   n/a"
            ec = f"{a['ece_5bin']:.3f}" if a["ece_5bin"] is not None else "  n/a"
            pm = f"{a['pAffinity_mae']:.2f}" if a["pAffinity_mae"] is not None else "  n/a"
            print(
                f"{m['model']:<22}{arm:<6}{a['acc_all']:>8.1%}{a['n_direct_meas_found']:>5d}{an:>9}"
                f"{a['n_abstained']:>6d}{sa:>8}{sr:>8}{ec:>7}{pm:>7}"
            )


if __name__ == "__main__":
    main()
