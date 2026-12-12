#!/usr/bin/env python
"""표본 크기를 늘려 가며 묶음 방법 사이의 격차가 유지되는지 봅니다.

왜: 방법 비교를 표본 20,000 개로 했습니다. 그 결론이 표본 크기 탓일 수 있습니다.
크기를 5 천에서 4 만까지 올리고 씨앗을 세 개 써서, 격차가 남는지 봅니다.

내는 것
    scaling_check.tsv       방법 x 크기 한 줄. 씨앗 세 개의 평균과 폭
    표준출력                sphere 0.60 대 Butina 0.60 격차를 크기별로
"""

import argparse
import csv
import statistics as st
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = Path("/data/hps/assoc/private/rsc/user/ybae/tmp/scaling")
OUT = HERE / "data" / "all" / "scaling_check.tsv"

METRICS = ["n_clusters", "largest", "singletons", "leak_median",
           "share_over_0.40", "share_over_0.60", "share_over_0.90"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", type=Path, default=BASE)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()

    # (method, n) -> metric -> [seed values]
    acc = defaultdict(lambda: defaultdict(list))
    seeds_seen = defaultdict(set)
    for d in sorted(args.base.glob("n*_s*")):
        f = d / "method_comparison.tsv"
        if not f.exists():
            print("빠짐: %s" % d.name)
            continue
        n = int(d.name.split("_")[0][1:])
        seed = int(d.name.split("_s")[1])
        with open(f, newline="") as fh:
            for r in csv.DictReader(fh, delimiter="\t"):
                key = (r["method"], n)
                seeds_seen[key].add(seed)
                for m in METRICS:
                    acc[key][m].append(float(r[m]))

    if not acc:
        raise SystemExit("읽을 결과가 없습니다: %s" % args.base)

    sizes = sorted({n for _, n in acc})
    methods = sorted({m for m, _ in acc})
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(["method", "n_sample", "n_seeds"] +
                   [x for m in METRICS for x in (m + "_mean", m + "_spread")])
        for m in methods:
            for n in sizes:
                v = acc.get((m, n))
                if not v:
                    continue
                row = [m, n, len(seeds_seen[(m, n)])]
                for k in METRICS:
                    xs = v[k]
                    row += ["%.4f" % st.mean(xs), "%.4f" % (max(xs) - min(xs))]
                w.writerow(row)
    print("적음: %s\n" % args.out)

    def g(m, n, k):
        v = acc.get((m, n))
        return st.mean(v[k]) if v else float("nan")

    def sp(m, n, k):
        v = acc.get((m, n))
        return (max(v[k]) - min(v[k])) if v else float("nan")

    print("0.60 초과 누출, 씨앗 3 개 평균 (괄호는 씨앗 사이 폭)")
    print("%-9s %22s %22s %12s" % ("표본", "sphere 0.60 (우리)", "Butina 0.60", "배수"))
    for n in sizes:
        a, b = g("sphere_060", n, "share_over_0.60"), g("butina_060", n, "share_over_0.60")
        print("%-9s %12.2f %% (%.2f) %12.2f %% (%.2f) %10.2f x"
              % (f"{n:,}", 100 * a, 100 * sp("sphere_060", n, "share_over_0.60"),
                 100 * b, 100 * sp("butina_060", n, "share_over_0.60"),
                 a / b if b else float("nan")))

    print("\n묶음 수 (두 방법이 비슷한 수를 내는지 확인)")
    print("%-9s %18s %18s" % ("표본", "sphere 0.60", "Butina 0.60"))
    for n in sizes:
        print("%-9s %18s %18s" % (f"{n:,}", f"{g('sphere_060', n, 'n_clusters'):,.0f}",
                                  f"{g('butina_060', n, 'n_clusters'):,.0f}"))

    print("\n누출 중앙값")
    print("%-9s %18s %18s" % ("표본", "sphere 0.60", "Butina 0.60"))
    for n in sizes:
        print("%-9s %18.4f %18.4f" % (f"{n:,}", g("sphere_060", n, "leak_median"),
                                      g("butina_060", n, "leak_median")))

    print("\n0.40 임계값에서도 보기")
    print("%-9s %18s %18s" % ("표본", "sphere 0.40", "Butina 0.40"))
    for n in sizes:
        print("%-9s %16.2f %% %16.2f %%" % (f"{n:,}",
              100 * g("sphere_040", n, "share_over_0.60"),
              100 * g("butina_040", n, "share_over_0.60")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
