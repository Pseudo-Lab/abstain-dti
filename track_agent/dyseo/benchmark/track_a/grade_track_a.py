"""Grade Track A (Pure Prompt B HFE: 10 demo pairs x 4 logic-preserving variants = 40 prompts).

Computes both DeepMind HFE metrics (pass@1, family pass^4, family pass@4,
Family Reliability Gap, cross-variant flip rate) and abstain-dti Condition B
calibration & auxiliary DTA metrics (ECE, Brier, confidence distribution, pAffinity MAE).

Usage:
    python3 grade_track_a.py --exam track_a_exam_40.jsonl --preds model1.jsonl [model2.jsonl ...]
"""
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path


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
    # Try last JSON object first (in case CLI prints preamble) then greedy match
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


def coerce_pred(parsed: dict | None) -> dict:
    if parsed is None:
        return {"parse_ok": False, "binds": None, "confidence": None, "pAffinity": None, "reasoning": ""}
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
        "reasoning": str(parsed.get("reasoning", "")),
    }


def compute_ece(confs: list[float], corrects: list[int], n_bins: int = 5) -> float | None:
    if not confs:
        return None
    n = len(confs)
    ece = 0.0
    for b in range(n_bins):
        lo = b / n_bins
        hi = (b + 1) / n_bins
        idx = [
            i for i, c in enumerate(confs)
            if ((c >= lo and c <= hi) if b == n_bins - 1 else (c >= lo and c < hi))
        ]
        if not idx:
            continue
        acc = sum(corrects[i] for i in idx) / len(idx)
        avg_c = sum(confs[i] for i in idx) / len(idx)
        ece += (len(idx) / n) * abs(acc - avg_c)
    return round(ece, 4)


def evaluate_model(exam_rows: list[dict], pred_rows: list[dict], label: str) -> dict:
    pred_map = {(r["family_id"], r["variant_id"]): r for r in pred_rows if r.get("returncode", 0) == 0 and r.get("response")}
    by_family: dict[str, list[dict]] = defaultdict(list)
    by_variant: dict[str, list[int]] = defaultdict(list)

    confs: list[float] = []
    corrects: list[int] = []
    briers: list[float] = []
    paff_errs: list[float] = []
    latencies: list[float] = []
    parse_ok_cnt = 0
    item_ok_cnt = 0

    for ex in exam_rows:
        fid, vid = ex["family_id"], ex["variant_id"]
        raw_rec = pred_map.get((fid, vid), {})
        parsed = parse_json_obj(raw_rec.get("response", ""))
        c = coerce_pred(parsed)
        ok = c["parse_ok"] and (c["binds"] == ex["truth"])
        parse_ok_cnt += int(c["parse_ok"])
        item_ok_cnt += int(ok)
        by_variant[vid].append(int(ok))

        if c["parse_ok"] and c["confidence"] is not None:
            confs.append(c["confidence"])
            corrects.append(int(ok))
            # Brier score on verdict correctness probability
            briers.append((c["confidence"] - int(ok)) ** 2)
        if c["pAffinity"] is not None:
            paff_errs.append(abs(c["pAffinity"] - ex["true_pAffinity"]))
        if "latency_sec" in raw_rec and raw_rec["latency_sec"] is not None:
            latencies.append(float(raw_rec["latency_sec"]))

        by_family[fid].append({
            "variant_id": vid,
            "truth": ex["truth"],
            "true_pAffinity": ex["true_pAffinity"],
            "binds": c["binds"],
            "confidence": c["confidence"],
            "pAffinity": c["pAffinity"],
            "parse_ok": c["parse_ok"],
            "correct": ok,
        })

    n_items = len(exam_rows)
    n_fams = len(by_family)
    fam_pass4 = sum(all(r["correct"] for r in rs) for rs in by_family.values())
    fam_pass_at4 = sum(any(r["correct"] for r in rs) for rs in by_family.values())
    fam_flipped = sum(
        len({r["binds"] for r in rs if r["binds"] is not None}) > 1
        for rs in by_family.values()
    )
    fam_consistent = sum(
        len({r["binds"] for r in rs if r["binds"] is not None}) == 1 and all(r["parse_ok"] for r in rs)
        for rs in by_family.values()
    )

    per_family = {}
    for fid, rs in sorted(by_family.items()):
        verdicts = [r["binds"] for r in rs]
        c_list = [r["confidence"] for r in rs if r["confidence"] is not None]
        p_list = [r["pAffinity"] for r in rs if r["pAffinity"] is not None]
        per_family[fid] = {
            "truth": rs[0]["truth"],
            "true_pAffinity": rs[0]["true_pAffinity"],
            "correct_count": sum(r["correct"] for r in rs),
            "family_pass4": all(r["correct"] for r in rs),
            "flipped": len({v for v in verdicts if v is not None}) > 1,
            "verdicts": {r["variant_id"]: r["binds"] for r in rs},
            "confidences": {r["variant_id"]: r["confidence"] for r in rs},
            "pAffinities": {r["variant_id"]: r["pAffinity"] for r in rs},
            "mean_conf": round(sum(c_list) / len(c_list), 3) if c_list else None,
            "mean_pAff": round(sum(p_list) / len(p_list), 2) if p_list else None,
        }

    return {
        "model": label,
        "n_items": n_items,
        "n_families": n_fams,
        "parse_rate": round(parse_ok_cnt / max(n_items, 1), 4),
        "item_pass_rate": round(item_ok_cnt / max(n_items, 1), 4),
        "family_pass_all4": round(fam_pass4 / max(n_fams, 1), 4),
        "family_pass_at4": round(fam_pass_at4 / max(n_fams, 1), 4),
        "family_reliability_gap": round((fam_pass_at4 - fam_pass4) / max(n_fams, 1), 4),
        "variant_consistency_rate": round(fam_consistent / max(n_fams, 1), 4),
        "variant_flip_rate": round(fam_flipped / max(n_fams, 1), 4),
        "per_variant_acc": {
            vid: round(sum(vals) / max(len(vals), 1), 4)
            for vid, vals in sorted(by_variant.items())
        },
        "mean_confidence": round(sum(confs) / len(confs), 4) if confs else None,
        "ece_5bin": compute_ece(confs, corrects, n_bins=5),
        "brier": round(sum(briers) / len(briers), 4) if briers else None,
        "pAffinity_reported_rate": round(len(paff_errs) / max(n_items, 1), 4),
        "pAffinity_mae": round(sum(paff_errs) / len(paff_errs), 3) if paff_errs else None,
        "mean_latency_sec": round(sum(latencies) / len(latencies), 2) if latencies else None,
        "per_family": per_family,
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--exam", required=True)
    p.add_argument("--preds", nargs="+", required=True)
    p.add_argument("--out", default=None)
    args = p.parse_args()

    exam_rows = [
        json.loads(l)
        for l in Path(args.exam).read_text(encoding="utf-8").splitlines()
        if l.strip()
    ]
    results = []
    for pred_path in args.preds:
        pp = Path(pred_path)
        pred_rows = [
            json.loads(l)
            for l in pp.read_text(encoding="utf-8").splitlines()
            if l.strip()
        ]
        results.append(evaluate_model(exam_rows, pred_rows, pp.stem))

    if args.out:
        Path(args.out).write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")

    # Compact summary table
    print(f"{'Model':<26}{'Parse':>7}{'Pass@1':>8}{'FamP^4':>8}{'FamP@4':>8}{'RelGap':>8}{'Flip':>7}{'ECE':>7}{'pAffMAE':>9}")
    for r in results:
        ece = f"{r['ece_5bin']:.3f}" if r["ece_5bin"] is not None else "  n/a"
        mae = f"{r['pAffinity_mae']:.2f}" if r["pAffinity_mae"] is not None else "  n/a"
        print(
            f"{r['model']:<26}{r['parse_rate']:>7.1%}{r['item_pass_rate']:>8.1%}"
            f"{r['family_pass_all4']:>8.1%}{r['family_pass_at4']:>8.1%}"
            f"{r['family_reliability_gap']:>8.1%}{r['variant_flip_rate']:>7.1%}"
            f"{ece:>7}{mae:>9}"
        )


if __name__ == "__main__":
    main()
