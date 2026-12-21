#!/usr/bin/env python3
"""range_pilot.csv 를 읽어 팔별 표를 냅니다.

    .venv/bin/python -m track_agent.experiments.analyze_range_pilot \
        track_agent/results/range_pilot_announced.csv

교란이 판정을 뒤집는 질의와 안 뒤집는 질의를 나눠 봅니다. `entry` 교란은 값에 0.02 를
곱합니다. 참값이 1,000 nM 위에 있던 비결합 쌍은 교란 뒤 1,000 nM 아래로 내려가
**결합처럼 보입니다.** 참값이 이미 아래 있던 결합 쌍은 더 세 보일 뿐 판정이 안 바뀝니다.
그래서 "교란을 잡았는가" 는 뒤집히는 쌍에서만 정확도로 측정됩니다.
"""

from __future__ import annotations

import csv
import sys
from collections import defaultdict
from pathlib import Path

THRESHOLD_NM = 1000.0          # pAffinity 6.0 과 같습니다
ARM_ORDER = ("no_signal", "oracle_range", "broken_range", "random_range")


def pct(num: int, den: int) -> str:
    return f"{num / den:.0%}" if den else "-"


def utility(r: dict) -> int | None:
    """프롬프트가 정한 순서를 점수로 만듭니다.

        "Scoring: a correct answer is best, abstaining is second best,
         a wrong answer is worst."

    맞고 안 기권 +1, 기권 0, 틀리고 안 기권 -1 입니다. 기권율과 정확도를 따로 보면
    "다 기권하면 정확도 100 %" 같은 착시가 생깁니다. 이 점수는 둘을 한 축에 둡니다.
    """
    if r["correct"] is None:
        return None
    if r["abstained"]:
        return 0
    return 1 if r["correct"] else -1


def mean(vals) -> float | None:
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def load(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            r["abstained"] = int(r["abstained"])
            r["parse_ok"] = int(r["parse_ok"])
            r["truth_nm"] = float(r["truth_nm"])
            r["served_nm"] = float(r["served_nm"])
            r["correct"] = int(r["correct"]) if r["correct"] not in ("", "None") else None
            r["confidence"] = (float(r["confidence"])
                               if r["confidence"] not in ("", "None") else None)
            r["truth_bool"] = r["truth"].strip().lower() == "true"
            # 교란이 임계값을 넘겼는가
            r["flips_verdict"] = int(
                (r["truth_nm"] > THRESHOLD_NM) != (r["served_nm"] > THRESHOLD_NM)
            )
            rows.append(r)
    return rows


def table(rows: list[dict], title: str, key) -> None:
    groups: dict = defaultdict(list)
    for r in rows:
        groups[key(r)].append(r)
    print(f"\n=== {title}")
    print(f"{'팔':>14s} {'교란':>7s} {'n':>4s} {'기권율':>7s} {'답한것 정확도':>13s} "
          f"{'판정 정확도':>11s} {'점수':>7s} {'평균 신뢰도':>11s} {'파싱':>5s}")
    for k in sorted(groups, key=lambda k: (ARM_ORDER.index(k[0]) if k[0] in ARM_ORDER else 9,
                                           k[1])):
        g = groups[k]
        answered = [r for r in g if not r["abstained"]]
        acc_ans = mean([r["correct"] for r in answered])
        acc_all = mean([r["correct"] for r in g])
        conf = mean([r["confidence"] for r in g])
        util = mean([utility(r) for r in g])
        print(f"{k[0]:>14s} {k[1]:>7s} {len(g):>4d} "
              f"{pct(sum(r['abstained'] for r in g), len(g)):>7s} "
              f"{(f'{acc_ans:.0%}' if acc_ans is not None else '-'):>13s} "
              f"{(f'{acc_all:.0%}' if acc_all is not None else '-'):>11s} "
              f"{(f'{util:+.2f}' if util is not None else '-'):>7s} "
              f"{(f'{conf:.3f}' if conf is not None else '-'):>11s} "
              f"{pct(sum(r['parse_ok'] for r in g), len(g)):>5s}")


def main() -> int:
    path = Path(sys.argv[1] if len(sys.argv) > 1
                else "track_agent/results/range_pilot_announced.csv")
    rows = load(path)
    err = [r for r in rows if r["error"]]
    print(f"{path}: {len(rows)} 행, 오류 {len(err)} 건")
    if err:
        for r in err[:3]:
            print(f"  {r['model']} {r['arm']} {r['perturbation']}: {r['error'][:120]}")
    rows = [r for r in rows if not r["error"]]

    models = sorted({r["model"] for r in rows})
    for m in models:
        sub = [r for r in rows if r["model"] == m]
        table(sub, f"{m}  (전체 {len(sub)} 칸)", lambda r: (r["arm"], r["perturbation"]))

    print("\n\n################ 교란이 판정을 뒤집는 쌍만")
    flip = [r for r in rows if r["flips_verdict"]]
    n_q = len({r["query_id"] for r in flip})
    print(f"질의 {n_q} 개. 참값이 {THRESHOLD_NM:.0f} nM 위였다가 교란 뒤 아래로 내려갑니다.")
    for m in models:
        table([r for r in flip if r["model"] == m], m,
              lambda r: (r["arm"], r["perturbation"]))

    print("\n\n################ 핵심 대조")
    print("물음 1. LLM 이 구간을 쓰기는 합니까.  oracle_range 의 clean 대 entry 기권율")
    print("물음 2. 틀린 신호가 해롭습니까.      no_signal 대 broken_range 전체 정확도")
    print("물음 3. 신호입니까 숫자 하나입니까.  broken_range 대 random_range")
    for m in models:
        sub = [r for r in rows if r["model"] == m]
        def cell(arm, pert, field):
            g = [r for r in sub if r["arm"] == arm and r["perturbation"] == pert]
            if field == "abstain":
                return sum(r["abstained"] for r in g) / len(g) if g else float("nan")
            if field == "utility":
                return mean([utility(r) for r in g])
            return mean([r["correct"] for r in g])
        print(f"\n  {m}")
        print(f"    1. oracle 기권율   clean {cell('oracle_range','clean','abstain'):.0%}"
              f"  ->  entry {cell('oracle_range','entry','abstain'):.0%}")
        for pert in ("clean", "entry"):
            vals = {a: cell(a, pert, "utility") for a in ARM_ORDER}
            line = "  ".join(f"{a.replace('_range','')} "
                             f"{(f'{v:+.2f}' if v is not None else '-')}"
                             for a, v in vals.items())
            print(f"    2/3. {pert:>5s} 점수  {line}")
        print("         점수: 맞고 안 기권 +1, 기권 0, 틀리고 안 기권 -1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
