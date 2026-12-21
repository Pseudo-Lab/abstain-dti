#!/usr/bin/env python3
"""qhat 을 한 분할에서 구해 다른 분할에 적용하면 coverage 가 지켜지는지 봅니다.

    python src/qhat_transfer.py

입력: results/raw/A_{split}_{seed}.csv   (3 단계 산출물)
출력: results/A_qhat_transfer.csv        source x target 행렬

**왜 필요한가.** `A_conformal_curve.csv` 는 분할마다 그 분할의 cal 로 qhat 을 구합니다.
그러면 주변 coverage 는 구성상 지켜집니다. 깨지지 않습니다. 비용은 집합 크기로만 나타납니다.

배포에서 깨지는 방식은 다릅니다. 한 번 보정하고 새 화학식에 그대로 씁니다. 그 상황을
재려면 qhat 을 **다른** 분포에서 가져와야 합니다. 이 스크립트가 그걸 합니다.

대각선은 정직한 경우입니다. 분할마다 따로 보정했습니다.
비대각선은 전이한 경우입니다. `random` 행이 가장 현실적인 실패입니다.
`pooled` 행은 모든 cal 을 합쳐 qhat 하나를 쓴 경우입니다. "한 번 보정" 에 해당합니다.

**2026-12-17 에 한계가 풀렸습니다.**

그 전까지 `results/raw/A_*.csv` 의 `query_id` 는 `kd_100` 꼴이었고 배정표
`data/all/splits_assignment.tsv` 와 겹침이 **0** 이었습니다. 2026-11-27 에 query_id 를
내용 기반으로 바꾸면서 생긴 어긋남이고, 그래서 이 표는 수치가 아니라 **메커니즘**만
보여 줄 수 있었습니다.

지금은 raw 가 현재 배정표에서 다시 나왔으므로 query_id 가 같은 공간에 있습니다.
**raw 를 다시 만들 때마다 이 스크립트도 같이 돌려야 합니다.** 안 돌리면 이 표만
옛 세대로 남습니다. 실제로 2026-12-15 자 파일이 두 세대 뒤처진 채 남아 있었습니다.

분할 이름도 8 개가 아니라 이전 5 개입니다. test 도 표본입니다.
최종 그림은 `src/novelty_buckets.py` 가 신규성 바구니로 냅니다.
"""

from __future__ import annotations

import argparse
import csv
import re
from pathlib import Path

import numpy as np

from curves import lac_qhat, read_raw

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results"
ALPHAS = (0.05, 0.1, 0.2)


def load_splits(raw_dir: Path, seed: int) -> dict[str, dict[str, tuple[np.ndarray, np.ndarray]]]:
    """분할 이름 -> part -> (y, p). **씨앗 하나만 읽습니다.**

    2026-12-17 에 이것 때문에 조용히 틀릴 뻔했습니다. 전에는 `A_*_*.csv` 를 전부 돌면서
    `out[분할] = ...` 로 덮어썼습니다. 씨앗이 42 하나일 때는 아무 일도 없었는데, 42·43·44
    를 다 돌리자 정렬 순서상 **마지막 44 만** 남았습니다. `novelty_buckets.py` 는 42 를
    쓰므로 이 표만 다른 씨앗이 되어 두 표를 나란히 읽으면 어긋납니다. 그래서 명시로 거릅니다.
    """
    out = {}
    for path in sorted(raw_dir.glob(f"A_*_{seed}.csv")):
        m = re.fullmatch(rf"A_(.+)_{seed}", path.stem)
        if not m:
            continue
        out[m.group(1)] = read_raw(path)
    return out


def evaluate(qhat: float, y_test: np.ndarray, p_test: np.ndarray) -> dict:
    """qhat 하나를 test 에 적용한 결과입니다. curves.conformal_rows 와 같은 규칙입니다."""
    in_true = (1.0 - p_test) <= qhat
    in_false = p_test <= qhat
    size = in_true.astype(int) + in_false.astype(int)
    singleton = size == 1
    covered = np.where(y_test == 1, in_true, in_false)
    if singleton.sum():
        answered_pred = np.where(in_true[singleton], 1, 0)
        risk = float((answered_pred != y_test[singleton]).mean())
    else:
        risk = float("nan")
    return {
        "empirical_coverage": round(float(covered.mean()), 6),
        "answered_rate": round(float(singleton.mean()), 6),
        "risk": round(risk, 6) if risk == risk else None,
        "n_both": int((size == 2).sum()),
        "n_empty_set": int((size == 0).sum()),
        "n_test": int(len(y_test)),
    }


def marginal_answers(q_wrong: float, q_right: float,
                     y: np.ndarray, p: np.ndarray) -> dict:
    """전이된 qhat 이 추가로 답하게 만든 쌍들의 오답률입니다.

    답변이 늘어나는 방향은 qhat 이 0.5 의 어느 쪽이냐로 갈립니다. 이진 분류에서 점수는
    `1-p` 와 `p` 뿐이고, 작은 쪽은 항상 0.5 이하, 큰 쪽은 항상 0.5 이상이기 때문입니다.

        qhat >= 0.5 이면 빈 집합이 안 나옵니다. qhat 을 낮추면 크기 2 가 줄어 답이 늘어납니다.
        qhat <  0.5 이면 크기 2 가 안 나옵니다. qhat 을 낮추면 빈 집합이 늘어 답이 줄어듭니다.

    그래서 전이된 qhat 이 더 작아도 답이 줄 수 있습니다. 그때는 더 보수적으로 바뀐 것이라
    우리가 찾는 실패가 아닙니다. `risk_of_extra` 는 답이 **늘어난** 경우에만 뜻이 있습니다.
    늘지 않았으면 None 을 돌려줍니다. 음수끼리 나누면 비율처럼 보이는 가짜 숫자가 나옵니다.
    """
    def answered(q):
        in_true = (1.0 - p) <= q
        size = in_true.astype(int) + (p <= q).astype(int)
        single = size == 1
        wrong = np.where(in_true, 1, 0)[single] != y[single]
        return int(single.sum()), int(wrong.sum()), float(wrong.mean()) if single.sum() else float("nan")

    n_w, e_w, risk_w = answered(q_wrong)
    n_r, e_r, risk_r = answered(q_right)
    extra, extra_err = n_w - n_r, e_w - e_r
    return {
        "n_answered_own": n_r, "n_wrong_own": e_r, "risk_own": round(risk_r, 6),
        "n_answered_transferred": n_w, "n_wrong_transferred": e_w,
        "risk_transferred": round(risk_w, 6),
        "n_extra_answers": extra, "n_extra_wrong": extra_err,
        "risk_of_extra": round(extra_err / extra, 6) if extra > 0 else None,
        "times_worse_than_own": round((extra_err / extra) / risk_r, 4)
                                if extra > 0 and risk_r else None,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=42,
                    help="읽을 씨앗. `novelty_buckets.py` 와 같아야 두 표를 나란히 읽습니다")
    args = ap.parse_args()

    splits = load_splits(RESULTS / "raw", args.seed)
    if not splits:
        print(f"입력이 없습니다: {RESULTS / 'raw'} (씨앗 {args.seed})")
        return 1

    names = sorted(splits)
    print(f"씨앗 {args.seed}")
    cal = {s: splits[s]["cal"] for s in names if "cal" in splits[s]}
    test = {s: splits[s]["test"] for s in names if "test" in splits[s]}
    print(f"분할 {len(names)} 개: {', '.join(names)}")
    for s in names:
        n_cal = len(cal[s][0]) if s in cal else 0
        n_test = len(test[s][0]) if s in test else 0
        print(f"  {s:14s} cal {n_cal:6,d}  test {n_test:6,d}")

    sources = dict(cal)
    sources["pooled"] = (
        np.concatenate([cal[s][0] for s in cal]),
        np.concatenate([cal[s][1] for s in cal]),
    )

    rows = []
    qhats_by_alpha = {}
    for alpha in ALPHAS:
        qhats = {src: lac_qhat(y, p, alpha) for src, (y, p) in sources.items()}
        qhats_by_alpha[alpha] = qhats
        for src in sorted(qhats):
            for tgt in sorted(test):
                r = evaluate(qhats[src], *test[tgt])
                rows.append({
                    "alpha": alpha,
                    "qhat_source": src,
                    "test_split": tgt,
                    "qhat": round(qhats[src], 6),
                    "n_calibration": int(len(sources[src][0])),
                    "target_coverage": 1 - alpha,
                    **r,
                })

    marg = []
    for alpha in ALPHAS:
        for tgt in sorted(test):
            q_right = lac_qhat(*cal[tgt], alpha)
            for src in sorted(sources):
                if src == tgt:
                    continue
                marg.append({
                    "alpha": alpha, "qhat_source": src, "test_split": tgt,
                    "qhat_transferred": round(qhats_by_alpha[alpha][src], 6),
                    "qhat_own": round(q_right, 6),
                    **marginal_answers(qhats_by_alpha[alpha][src], q_right, *test[tgt]),
                })
    out_m = RESULTS / "A_qhat_transfer_marginal.csv"
    with out_m.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(marg[0]))
        w.writeheader()
        w.writerows(marg)

    out = RESULTS / "A_qhat_transfer.csv"
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"\n적음: {out}  ({len(rows)} 행)")

    for alpha in ALPHAS:
        print(f"\n=== empirical_coverage, alpha={alpha} (목표 {1-alpha:.2f}) ===")
        tgts = sorted(test)
        print(f"{'qhat 출처':>16s} {'qhat':>7s} " + " ".join(f"{t[:12]:>13s}" for t in tgts))
        for src in sorted(sources):
            cells = []
            qh = None
            for t in tgts:
                r = next(x for x in rows
                         if x["alpha"] == alpha and x["qhat_source"] == src
                         and x["test_split"] == t)
                qh = r["qhat"]
                mark = "*" if src == t else " "
                cells.append(f"{r['empirical_coverage']:12.4f}{mark}")
            print(f"{src:>16s} {qh:7.4f} " + " ".join(cells))
        print("  * 는 대각선입니다. 자기 분할에서 보정한 경우입니다.")

    print(f"\n적음: {out_m}  ({len(marg)} 행)")
    print("\n=== random 의 qhat 을 쓸 때 늘어난 답변의 오답률, alpha=0.1 ===")
    print("  (답이 줄어든 분할은 보수적으로 바뀐 것이라 뺐습니다)")
    print(f"{'test 분할':>14s} {'자기 qhat':>10s} {'전이 qhat':>10s} "
          f"{'추가 답':>8s} {'추가 오답':>10s} {'추가 오답률':>12s} {'자기 risk 대비':>14s}")
    for m in marg:
        if m["alpha"] != 0.1 or m["qhat_source"] != "random" or m["n_extra_answers"] <= 0:
            continue
        print(f"{m['test_split']:>14s} {m['qhat_own']:10.4f} {m['qhat_transferred']:10.4f} "
              f"{m['n_extra_answers']:8,d} {m['n_extra_wrong']:10,d} "
              f"{m['risk_of_extra']:11.1%} {m['times_worse_than_own']:13.2f} 배")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
