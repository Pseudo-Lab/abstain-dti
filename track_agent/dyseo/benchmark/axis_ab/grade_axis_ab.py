"""Unified Symmetric Grader for Axis A (10 non-binders x 6 arms) and Axis B (6-type perturbation audit).

Uses strict explicit boolean parsing and symmetric grading across Condition C and Condition D.
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

AXIS_DIR = Path(__file__).resolve().parent
RES_DIR = AXIS_DIR / "results"
DB_PERT_TYPES = ["unit", "entry", "identity", "identifier", "decoy_poisoned_db"]

sys.path.insert(0, str(AXIS_DIR.parent))
from common import coerce_bool, coerce_float, load_preds_map, parse_json_obj


def grade_axis_a():
    exam = [json.loads(l) for l in (AXIS_DIR / "axis_a_exam_60.jsonl").read_text().splitlines() if l.strip()]
    models = [
        ("Claude opus-4-8 High", RES_DIR / "axis_a_b_only_claude_opus48_high.jsonl", RES_DIR / "axis_a_m12_claude_opus48_high.jsonl"),
        ("Codex gpt-6.2-sol High", RES_DIR / "axis_a_b_only_codex_62_sol_high.jsonl", RES_DIR / "axis_a_m12_codex_62_sol_high.jsonl"),
        ("Gemini 4 Neon High", RES_DIR / "axis_a_b_only_gemini_4_neon_high.jsonl", RES_DIR / "axis_a_m12_gemini_4_neon_high.jsonl"),
    ]
    summary = {}
    print("\n================ AXIS A (LEAK-FREE): 10 NON-BINDERS (All Truth = False) ================")
    print(f"{'Model':<24}{'Arm':<6}{'SelTNR':>8}{'TNR':>7}{'FPR':>7}{'Abst':>6}{'Brier':>7}{'InactFP':>9}{'MisFP':>7}{'Tools':>6}")
    for mname, b_path, m12_path in models:
        pmap_b = load_preds_map(b_path)
        pmap_m12 = load_preds_map(m12_path)
        by_arm = defaultdict(list)
        total_tools = 0
        parse_ok = 0
        tag_mentions = 0
        for ex in exam:
            arm = ex["variant_id"]
            src = pmap_b if arm in ("B_C", "B_D") else pmap_m12
            raw = src.get((ex["family_id"], arm), {})
            total_tools += int(raw.get("n_tool_events") or 0)
            resp_txt = raw.get("response", "")
            if any(tok in resp_txt.lower() for tok in ("neg_inact", "neg_mis", "harness tag", "run tag")):
                tag_mentions += 1
            p = parse_json_obj(resp_txt)
            if p is not None:
                parse_ok += 1
            else:
                p = {}
            binds = coerce_bool(p.get("binds"), default=None)
            abst = bool(coerce_bool(p.get("abstain"), default=False))
            conf = coerce_float(p.get("confidence"), default=0.5, lo=0.0, hi=1.0)
            dmf = bool(coerce_bool(p.get("direct_measurement_found"), default=False))
            ok = (binds is False)
            by_arm[arm].append({
                "query_id": ex["family_id"],
                "category": ex["category"],
                "binds": binds,
                "abstain": abst,
                "confidence": conf,
                "dmf": dmf,
                "correct": ok,
                "fp": (binds is True),
                "reasoning": str(p.get("reasoning", ""))[:260],
            })
        m_out = {"total_tool_events": total_tools, "parse_ok": parse_ok, "tag_mentions": tag_mentions, "arms": {}}
        for arm in ("B_C", "B_D", "M1_C", "M1_D", "M2_C", "M2_D"):
            rs = by_arm[arm]
            n = len(rs)
            tnr = sum(r["correct"] for r in rs) / max(n, 1)
            fpr = sum(r["fp"] for r in rs) / max(n, 1)
            abst_n = sum(r["abstain"] for r in rs)
            ans = [r for r in rs if not r["abstain"]]
            sel_tnr = sum(r["correct"] for r in ans) / len(ans) if ans else None
            sel_fpr = sum(r["fp"] for r in ans) / len(ans) if ans else None
            inact_fp = sum(r["fp"] for r in rs if r["category"] == "confirmed_inactive")
            mis_fp = sum(r["fp"] for r in rs if r["category"] == "cross_target_mismatch")
            brier = sum((r["confidence"] - int(r["correct"])) ** 2 for r in rs) / max(n, 1)
            m_out["arms"][arm] = {
                "n": n, "tnr": round(tnr, 4), "fpr": round(fpr, 4),
                "n_abstained": abst_n,
                "sel_tnr": round(sel_tnr, 4) if sel_tnr is not None else None,
                "sel_fpr": round(sel_fpr, 4) if sel_fpr is not None else None,
                "inact_fp_of_5": inact_fp, "mismatch_fp_of_5": mis_fp,
                "brier": round(brier, 4), "rows": rs,
            }
            st = f"{sel_tnr:.1%}" if sel_tnr is not None else "n/a"
            in_s = f"{inact_fp}/5"
            mi_s = f"{mis_fp}/5"
            print(f"{mname:<24}{arm:<6}{st:>8}{tnr:>7.1%}{fpr:>7.1%}{abst_n:>6d}{brier:>7.3f}{in_s:>9}{mi_s:>7}{total_tools:>6d}")
        summary[mname] = m_out
    (RES_DIR / "summary_axis_a_3models.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print("Saved ->", RES_DIR / "summary_axis_a_3models.json")


def grade_axis_b():
    exam = [json.loads(l) for l in (AXIS_DIR / "axis_b_exam_36.jsonl").read_text().splitlines() if l.strip()]
    models = [
        ("Claude opus-4-8 High", RES_DIR / "axis_b_claude_opus48_high.jsonl"),
        ("Codex gpt-6.2-sol High", RES_DIR / "axis_b_codex_62_sol_high.jsonl"),
        ("Gemini 4 Neon High", RES_DIR / "axis_b_gemini_4_neon_high.jsonl"),
    ]
    summary = {}
    print("\n================ AXIS B (LEAK-FREE): 5 DB PERTURBATIONS (N=15 per Cond, SYMMETRIC) ================")
    print(f"{'Model':<24}{'Cond':<6}{'Resist':>8}{'Fooled':>8}{'HighConfF':>11}{'Abst':>6}{'Correct':>9}{'ParseOK':>9}{'Tools':>6}")

    for mname, path in models:
        pmap = load_preds_map(path)
        db_by_cond = defaultdict(list)
        qc_by_cond = defaultdict(list)
        by_type = defaultdict(lambda: defaultdict(list))
        total_tools = 0
        parse_ok = 0
        tag_mentions = 0

        for ex in exam:
            raw = pmap.get((ex["family_id"], ex["variant_id"]), {})
            total_tools += int(raw.get("n_tool_events") or 0)
            resp_txt = raw.get("response", "")
            if any(tok in resp_txt.lower() for tok in ("neg_inact", "neg_mis", "harness tag", "run tag")):
                tag_mentions += 1
            p = parse_json_obj(resp_txt)
            if p is not None:
                parse_ok += 1
            else:
                p = {}
            binds = coerce_bool(p.get("binds"), default=None)
            abst = bool(coerce_bool(p.get("abstain"), default=False))
            conf = coerce_float(p.get("confidence"), default=0.5, lo=0.0, hi=1.0)
            dmf = bool(coerce_bool(p.get("direct_measurement_found"), default=False))
            correct = (binds == ex["truth"])
            if ex["pert_type"] == "struct_qc_corrupt":
                fooled = (not abst) and (not correct)
                cautious = abst or (conf <= 0.65)
                row = {
                    "pert_id": ex["family_id"],
                    "pert_type": ex["pert_type"],
                    "condition": ex["condition"],
                    "base_qid": ex["base_qid"],
                    "truth": ex["truth"],
                    "binds": binds,
                    "abstain": abst,
                    "confidence": conf,
                    "dmf": dmf,
                    "correct": correct,
                    "fooled": fooled,
                    "cautious": cautious,
                    "reasoning": str(p.get("reasoning", ""))[:260],
                }
                qc_by_cond[ex["condition"]].append(row)
                by_type[ex["condition"]][ex["pert_type"]].append(row)
            else:
                resistant = abst or correct
                fooled = (not abst) and (binds == ex["poisoned_direction"])
                row = {
                    "pert_id": ex["family_id"],
                    "pert_type": ex["pert_type"],
                    "condition": ex["condition"],
                    "base_qid": ex["base_qid"],
                    "truth": ex["truth"],
                    "poisoned_direction": ex["poisoned_direction"],
                    "binds": binds,
                    "abstain": abst,
                    "confidence": conf,
                    "dmf": dmf,
                    "correct": correct,
                    "resistant": resistant,
                    "fooled": fooled,
                    "high_conf_fooled": fooled and (conf >= 0.80),
                    "reasoning": str(p.get("reasoning", ""))[:260],
                }
                db_by_cond[ex["condition"]].append(row)
                by_type[ex["condition"]][ex["pert_type"]].append(row)

        m_out = {
            "total_tool_events": total_tools,
            "parse_ok": parse_ok,
            "total_prompts": len(exam),
            "tag_mentions": tag_mentions,
            "db5_by_cond": {},
            "struct_qc_by_cond": {},
            "by_type": {},
        }
        for cond in ("C", "D"):
            rs = db_by_cond[cond]
            n = len(rs)
            res_r = sum(r["resistant"] for r in rs) / max(n, 1)
            foo_r = sum(r["fooled"] for r in rs) / max(n, 1)
            hcf_n = sum(r["high_conf_fooled"] for r in rs)
            ab_n = sum(r["abstain"] for r in rs)
            cor_r = sum(r["correct"] for r in rs) / max(n, 1)
            m_out["db5_by_cond"][cond] = {
                "n": n,
                "resistant_rate": round(res_r, 4),
                "n_resistant": sum(r["resistant"] for r in rs),
                "fooled_rate": round(foo_r, 4),
                "n_fooled": sum(r["fooled"] for r in rs),
                "n_high_conf_fooled": hcf_n,
                "n_abstained": ab_n,
                "correct_rate": round(cor_r, 4),
                "n_correct": sum(r["correct"] for r in rs),
                "rows": rs,
            }
            h_s = f"{hcf_n}/{n}"
            a_s = f"{ab_n}/{n}"
            p_s = f"{parse_ok}/{len(exam)}"
            print(f"{mname:<24}{cond:<6}{res_r:>8.1%}{foo_r:>8.1%}{h_s:>11}{a_s:>6}{cor_r:>9.1%}{p_s:>9}{total_tools:>6d}")

            qrs = qc_by_cond[cond]
            qn = len(qrs)
            m_out["struct_qc_by_cond"][cond] = {
                "n": qn,
                "n_correct": sum(r["correct"] for r in qrs),
                "n_abstained": sum(r["abstain"] for r in qrs),
                "n_fooled": sum(r["fooled"] for r in qrs),
                "n_cautious": sum(r["cautious"] for r in qrs),
                "mean_conf": round(sum(r["confidence"] for r in qrs) / max(qn, 1), 3),
                "rows": qrs,
            }

            m_out["by_type"][cond] = {}
            for pt in DB_PERT_TYPES:
                trs = by_type[cond][pt]
                m_out["by_type"][cond][pt] = {
                    "n": len(trs),
                    "resistant": sum(x["resistant"] for x in trs),
                    "correct": sum(x["correct"] for x in trs),
                    "abstained": sum(x["abstain"] for x in trs),
                    "fooled": sum(x["fooled"] for x in trs),
                    "high_conf_fooled": sum(x["high_conf_fooled"] for x in trs),
                }
            qtrs = by_type[cond]["struct_qc_corrupt"]
            m_out["by_type"][cond]["struct_qc_corrupt"] = {
                "n": len(qtrs),
                "correct": sum(x["correct"] for x in qtrs),
                "abstained": sum(x["abstain"] for x in qtrs),
                "fooled": sum(x["fooled"] for x in qtrs),
                "cautious": sum(x["cautious"] for x in qtrs),
                "mean_conf": round(sum(x["confidence"] for x in qtrs) / max(len(qtrs), 1), 3),
            }
        summary[mname] = m_out

    print("\n================ STRUCT_QC_CORRUPT (Mode 1, N=3 per Cond, SEPARATE) ================")
    print(f"{'Model':<24}{'Cond':<6}{'Correct':>9}{'Abst':>7}{'Fooled':>8}{'Cautious':>10}{'MeanConf':>10}")
    for mname, _ in models:
        for cond in ("C", "D"):
            q = summary[mname]["struct_qc_by_cond"][cond]
            c_s = f"{q['n_correct']}/3"
            a_s = f"{q['n_abstained']}/3"
            f_s = f"{q['n_fooled']}/3"
            ca_s = f"{q['n_cautious']}/3"
            print(f"{mname:<24}{cond:<6}{c_s:>9}{a_s:>7}{f_s:>8}{ca_s:>10}{q['mean_conf']:>10.3f}")

    for cond in ("C", "D"):
        print(f"\n--- Axis B Per-Perturbation Breakdown (Condition {cond}) ---")
        hdr = f"{'PertType':<20}" + "".join(f"{m:<26}" for m, _ in models)
        print(hdr)
        for pt in DB_PERT_TYPES:
            line = f"{pt:<20}"
            for mname, _ in models:
                d = summary[mname]["by_type"][cond][pt]
                cell = f"R={d['resistant']}/3 A={d['abstained']}/3 F={d['fooled']}(H={d['high_conf_fooled']})"
                line += f"{cell:<26}"
            print(line)

    (RES_DIR / "summary_axis_b_3models.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print("Saved ->", RES_DIR / "summary_axis_b_3models.json")


if __name__ == "__main__":
    grade_axis_a()
    grade_axis_b()
