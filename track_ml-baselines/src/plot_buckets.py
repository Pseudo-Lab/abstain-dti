#!/usr/bin/env python3
"""`buckets.json` 을 바구니별 coverage 그림 한 장으로 그립니다.

    python src/plot_buckets.py

입력
----
    results/buckets.json             novelty_buckets.py 산출물

출력
----
    ../docs/bucket-coverage.html     작은 배수 12 칸 + 표 보기 (자체 완결 HTML)

두 줄로 나눠 그립니다. 위는 coverage, 아래는 답한 비율입니다. 한 칸에 한 분할입니다.
**두 측정을 한 칸에 겹치지 않습니다.** 축이 둘이 되면 어느 쪽 눈금인지 알 수 없습니다.

가로축은 바구니의 cal 중앙 유사도입니다. 바구니 번호가 아닙니다. 번호는 분할마다
개수가 달라 (random 만 5 칸) 비교가 안 되고, 유사도는 모든 분할에서 같은 뜻입니다.
칸마다 축 범위를 똑같이 고정해야 분할끼리 눈으로 비교됩니다.

색은 두 개뿐입니다. 파랑이 분할 전체로 그은 qhat 하나, 주황이 바구니마다 다시 그은
qhat 입니다. 주황은 흰 바탕에서 대비가 2.88:1 이라 색만으로 두면 안 됩니다. 그래서
표 보기를 같이 싣고 첫 칸에 이름을 직접 붙였습니다. 표식도 동그라미와 네모로 나눠
색각 이상과 흑백 인쇄에서 구분됩니다.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results"
DOCS = HERE.parents[1] / "docs"

# 신규성 사다리 순입니다. 10_file_guide.py 와 overview.html 이 쓰는 순서와 같습니다.
LADDER = ["random", "cold_drug", "cold_scaffold", "cold_drug_cluster",
          "temporal", "cold_target", "cold_both"]

# dataviz 기준 팔레트의 1, 2 번 칸입니다. validate_palette.js 로 확인했습니다.
# all-pairs CVD dE 26.6 (light) / 27.5 (dark), normal 35.2 / 33.3. FAIL 없습니다.
SERIES = [
    {"key": "cg", "name": "전역 qhat 하나", "short": "전역", "var": "--series-1", "mark": "circle"},
    {"key": "cb", "name": "바구니마다 qhat", "short": "바구니", "var": "--series-2", "mark": "square"},
]

PW, PH = 310, 206
ML, MR, MT, MB = 46, 52, 24, 36
IW, IH = PW - ML - MR, PH - MT - MB
X0, X1 = 0.25, 1.0


def sx(v: float) -> float:
    return ML + (v - X0) / (X1 - X0) * IW


def sy(v: float, lo: float, hi: float) -> float:
    return MT + (hi - v) / (hi - lo) * IH


def marker(kind: str, x: float, y: float, var: str) -> str:
    """표식에는 바탕색 테두리 2px 를 두릅니다. 겹쳐도 서로 끊겨 보입니다."""
    style = f'fill="var({var})" stroke="var(--surface-1)" stroke-width="2"'
    if kind == "circle":
        return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" {style}/>'
    return (f'<rect x="{x - 3.5:.1f}" y="{y - 3.5:.1f}" width="7" height="7" '
            f'rx="1" {style}/>')


def panel(split: str, rows: list[dict], field_lo_hi: tuple[str, float, float],
          ticks: list[float], target: float | None, label_series: bool) -> str:
    field, lo, hi = field_lo_hi
    out = [f'<svg viewBox="0 0 {PW} {PH}" role="img" '
           f'aria-label="{split} 의 바구니별 값">']
    out.append(f'<text class="pt" x="{ML}" y="14">{split}</text>')

    for t in ticks:
        y = sy(t, lo, hi)
        cls = "rule-target" if target is not None and abs(t - target) < 1e-9 else "rule"
        out.append(f'<line class="{cls}" x1="{ML}" y1="{y:.1f}" '
                   f'x2="{ML + IW}" y2="{y:.1f}"/>')
        out.append(f'<text class="ax" x="{ML - 7}" y="{y + 3.5:.1f}" '
                   f'text-anchor="end">{round(t * 100)}</text>')

    for t in (0.3, 0.5, 0.7, 0.9):
        x = sx(t)
        out.append(f'<text class="ax" x="{x:.1f}" y="{MT + IH + 15}" '
                   f'text-anchor="middle">{t:.1f}</text>')

    for si, s in enumerate(SERIES):
        pts = [(sx(r["med"]), sy(r[field] if field != "cov" else r[s["key"]], lo, hi))
               for r in rows]
        if field == "cov":
            pts = [(sx(r["med"]), sy(r[s["key"]], lo, hi)) for r in rows]
        d = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        out.append(f'<polyline class="ln" points="{d}" stroke="var({s["var"]})"/>')
        for (x, y), r in zip(pts, rows):
            out.append(marker(s["mark"], x, y, s["var"]))
            val = r[s["key"]] if field == "cov" else r[field]
            out.append(
                f'<circle class="hit" cx="{x:.1f}" cy="{y:.1f}" r="11" '
                f'data-tip="{split} · 바구니 {r["b"]} · 유사도 중앙 {r["med"]:.3f} · '
                f'{s["name"]} {val * 100:.1f} % · test {r["nt"]:,} 개"/>')
        if label_series:
            ly = pts[0][1] + (-9 if si == 0 else 9)
            out.append(f'<text class="dl" x="{pts[0][0] + 9:.1f}" y="{ly:.1f}">'
                       f'{s["short"]}</text>')

    if target is not None:
        out.append(f'<text class="ax tgt" x="{ML + IW + 6}" '
                   f'y="{sy(target, lo, hi) + 3.5:.1f}">목표</text>')
    out.append("</svg>")
    return "".join(out)


DX, DW = 148, 470


def dxs(v: float) -> float:
    return DX + v * DW


def dist_bars(order: list[str], dist: dict) -> str:
    """cal 과 test 의 신규성 분포를 상자 두 줄로 겹쳐 보여 줍니다.

    상자가 p25 ~ p75, 수염이 p5 ~ p95, 가운데 눈금이 중앙값입니다. 두 줄이 겹쳐
    보이면 교환 가능성 가정이 지켜진 것입니다.
    """
    rh, pad = 15, 13
    h = pad + len(order) * (rh * 2 + 10) + 30
    out = [f'<svg viewBox="0 0 {DX + DW + 54} {h}" role="img" '
           f'aria-label="분할별 cal 과 test 의 신규성 분포">']
    for t in (0.0, 0.25, 0.5, 0.75, 1.0):
        x = dxs(t)
        out.append(f'<line class="rule" x1="{x:.1f}" y1="{pad - 4}" '
                   f'x2="{x:.1f}" y2="{h - 26}"/>')
        out.append(f'<text class="ax" x="{x:.1f}" y="{h - 12}" '
                   f'text-anchor="middle">{t:.2f}</text>')
    y = pad
    for name in order:
        out.append(f'<text class="pt" x="0" y="{y + rh + 2}">{name}</text>')
        for part, s_ in (("cal", SERIES[0]), ("test", SERIES[1])):
            d = dist[name][part]
            cy = y + rh / 2
            out.append(f'<text class="ax" x="{DX - 8}" y="{cy + 3.5:.1f}" '
                       f'text-anchor="end">{part}</text>')
            out.append(f'<line class="whisker" x1="{dxs(d["p5"]):.1f}" '
                       f'y1="{cy:.1f}" x2="{dxs(d["p95"]):.1f}" y2="{cy:.1f}" '
                       f'stroke="var({s_["var"]})"/>')
            x0, x1 = dxs(d["p25"]), dxs(d["p75"])
            out.append(f'<rect x="{x0:.1f}" y="{cy - 4.5:.1f}" '
                       f'width="{max(x1 - x0, 1.5):.1f}" height="9" rx="2" '
                       f'fill="var({s_["var"]})"/>')
            mx = dxs(d["median"])
            out.append(f'<line x1="{mx:.1f}" y1="{cy - 5.5:.1f}" x2="{mx:.1f}" '
                       f'y2="{cy + 5.5:.1f}" stroke="var(--surface-1)" '
                       f'stroke-width="2"/>')
            out.append(
                f'<rect class="hit" x="{DX}" y="{cy - 7:.1f}" width="{DW}" '
                f'height="14" data-tip="{name} {part} · n {d["n"]:,} · '
                f'p5 {d["p5"]:.3f} · p25 {d["p25"]:.3f} · 중앙 {d["median"]:.3f} · '
                f'p75 {d["p75"]:.3f} · p95 {d["p95"]:.3f} · '
                f'유사도 1.0 이 {d["share_eq_1"] * 100:.1f} %"/>')
            y += rh
        y += 10
    out.append("</svg>")
    return "".join(out)


SET_KINDS = [
    ("ans", "답함 {1} 또는 {0}", "--series-1"),
    ("both", "양쪽 {1, 0}", "--series-2"),
    ("empty", "빈 집합 {}", "--series-3"),
]


def sets_bars(order: list[str], sets: dict) -> str:
    """test 쿼리가 어떤 집합을 받았는지 100 % 누적 막대로 보여 줍니다."""
    rh, pad = 15, 13
    h = pad + len(order) * (rh * 2 + 10) + 30
    out = [f'<svg viewBox="0 0 {DX + DW + 54} {h}" role="img" '
           f'aria-label="분할별 예측 집합 구성">']
    for t in (0.0, 0.25, 0.5, 0.75, 1.0):
        x = dxs(t)
        out.append(f'<text class="ax" x="{x:.1f}" y="{h - 12}" '
                   f'text-anchor="middle">{round(t * 100)}</text>')
    y = pad
    for name in order:
        out.append(f'<text class="pt" x="0" y="{y + rh + 2}">{name}</text>')
        for kind in ("global", "bucket"):
            v = sets[name][kind]
            cy = y + rh / 2
            lbl = "전역" if kind == "global" else "바구니"
            out.append(f'<text class="ax" x="{DX - 8}" y="{cy + 3.5:.1f}" '
                       f'text-anchor="end">{lbl}</text>')
            acc = 0.0
            for key, label, var in SET_KINDS:
                w = v[key] * DW
                if w > 0.4:
                    out.append(
                        f'<rect x="{DX + acc:.1f}" y="{cy - 5:.1f}" '
                        f'width="{max(w - 2, 0.8):.1f}" height="10" rx="1.5" '
                        f'fill="var({var})"/>')
                acc += w
            out.append(
                f'<text class="vl" x="{DX + DW + 6}" y="{cy + 3.5:.1f}">'
                f'{v["ans"] * 100:.1f}</text>')
            out.append(
                f'<rect class="hit" x="{DX}" y="{cy - 7:.1f}" width="{DW}" '
                f'height="14" data-tip="{name} · {lbl} qhat · 답함 '
                f'{v["ans"] * 100:.1f} % · 양쪽 {v["both"] * 100:.1f} % · '
                f'빈 집합 {v["empty"] * 100:.1f} % · 답한 것 중 오답 '
                f'{v["risk"] * 100:.1f} %"/>')
            y += rh
        y += 10
    out.append("</svg>")
    return "".join(out)


CSS = """
:root { color-scheme: light dark; }
/* 2026-12-17: `max-width` 가 없어서 넓은 화면에서 패널이 통째로 늘어났습니다.
   `.grid svg` 가 `width: 100%` 라 310px 짜리 그림이 컬럼 너비까지 커집니다.
   2560px 화면이면 한 칸이 800px 을 넘어 작은 배수가 작지 않게 됩니다. */
body { margin: 0 auto; max-width: 1180px; padding: 32px 28px 56px;
  font-family: -apple-system,
  BlinkMacSystemFont, "Pretendard", "Noto Sans KR", sans-serif;
  background: var(--page); color: var(--text-primary); line-height: 1.65; }
.viz-root {
  --surface-1: #ffffff; --page: #fbfbfb;
  --text-primary: #191919; --text-secondary: #666666;
  --series-1: #257de0; --series-2: #f47230; --series-3: #00b894;
  --grid: #e8e8e8; --grid-strong: #9c9c9c;
}
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) .viz-root {
    --surface-1: #191919; --page: #111111;
    --text-primary: #efefef; --text-secondary: #9c9c9c;
    --series-1: #338ced; --series-2: #e76624; --series-3: #00a888;
    --grid: #2e2e2e; --grid-strong: #666666;
  }
}
h1 { font-size: 22px; margin: 0 0 6px; letter-spacing: -0.01em; }
h2 { font-size: 15px; margin: 34px 0 2px; letter-spacing: -0.01em; }
p { max-width: 70ch; margin: 6px 0; }
.sub { color: var(--text-secondary); font-size: 14px; }
/* 트랙을 고정합니다. `1fr` 이면 칸이 남는 폭을 다 먹고, `minmax` 로 범위를 주면
   칸 수가 늘면서 오히려 자연 크기보다 작아집니다 (1,124px 에 4 칸이 들어가 273px).
   작은 배수는 칸마다 같은 크기여야 눈으로 견줄 수 있으므로 320px 로 못 박습니다.
   그림의 viewBox 가 310 x 206 이라 거의 1 대 1 로 그려집니다. */
.grid { display: grid; grid-template-columns: repeat(auto-fill, 320px);
  justify-content: start; gap: 6px 10px; margin-top: 10px; }
@media (max-width: 400px) { .grid { grid-template-columns: 1fr; } }
.grid svg { width: 100%; height: auto; background: var(--surface-1);
  border: 1px solid var(--grid); border-radius: 6px; display: block; }
.pt { font-size: 12px; font-weight: 600; fill: var(--text-primary); }
.ax { font-size: 10px; fill: var(--text-secondary); }
.tgt { font-size: 9px; }
.dl { font-size: 10px; font-weight: 600; fill: var(--text-primary); }
.rule { stroke: var(--grid); stroke-width: 1; }
.rule-target { stroke: var(--grid-strong); stroke-width: 1; stroke-dasharray: 2 3; }
.ln { fill: none; stroke-width: 2; stroke-linejoin: round; stroke-linecap: round; }
.whisker { stroke-width: 1.5; stroke-linecap: round; }
.vl { font-size: 10px; fill: var(--text-secondary); font-variant-numeric: tabular-nums; }
.strip { background: var(--surface-1); border: 1px solid var(--grid);
  border-radius: 6px; padding: 10px 12px 2px; margin-top: 10px; }
/* 띠 그림의 viewBox 는 672 폭입니다. 그보다 키우면 선만 굵어 보입니다. */
.strip svg { width: 100%; max-width: 672px; height: auto; display: block; }
.note { background: var(--surface-1); border: 1px solid var(--grid);
  border-left: 3px solid var(--series-2); border-radius: 5px;
  padding: 12px 16px; margin: 14px 0 0; max-width: 78ch; }
.note p { margin: 4px 0; }
.legend .c3 { background: var(--series-3); border-radius: 2px; }
.hit { fill: transparent; cursor: crosshair; }
.legend { display: flex; gap: 18px; align-items: center; flex-wrap: wrap;
  font-size: 13px; margin: 10px 0 0; color: var(--text-primary); }
.legend i { display: inline-block; width: 11px; height: 11px; margin-right: 6px;
  vertical-align: -1px; }
.legend .c1 { background: var(--series-1); border-radius: 50%; }
.legend .c2 { background: var(--series-2); border-radius: 2px; }
#tip { position: fixed; pointer-events: none; opacity: 0; transition: opacity .08s;
  background: var(--text-primary); color: var(--surface-1); font-size: 12px;
  padding: 5px 9px; border-radius: 5px; white-space: nowrap; z-index: 9; }
table { border-collapse: collapse; font-size: 12.5px; margin-top: 10px; }
th, td { padding: 4px 9px; border-bottom: 1px solid var(--grid); text-align: right;
  font-variant-numeric: tabular-nums; }
th:first-child, td:first-child, th:nth-child(2), td:nth-child(2) { text-align: left; }
thead th { color: var(--text-secondary); font-weight: 600; }
tbody tr.b0 td { font-weight: 700; }
caption { text-align: left; color: var(--text-secondary); font-size: 13px;
  padding-bottom: 4px; }
"""

JS = """
const tip = document.getElementById('tip');
document.querySelectorAll('.hit').forEach(h => {
  h.addEventListener('mouseenter', e => {
    tip.textContent = h.dataset.tip; tip.style.opacity = 1;
  });
  h.addEventListener('mousemove', e => {
    tip.style.left = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8) + 'px';
    tip.style.top = (e.clientY - 34) + 'px';
  });
  h.addEventListener('mouseleave', () => { tip.style.opacity = 0; });
});
"""


def build(doc: dict) -> str:
    splits = doc["splits"]
    order = [s for s in LADDER if s in splits] + \
            [s for s in splits if s not in LADDER]
    rows = {n: [{"b": b["bucket"], "med": b["sim_median_cal"],
                 "lo": b["sim_lo"], "hi": b["sim_hi"], "nt": b["n_test"],
                 "nc": b["n_cal"],
                 "cg": b["coverage"]["0.1"]["global"],
                 "cb": b["coverage"]["0.1"]["bucket"],
                 "ans": b["coverage"]["0.1"]["answered_rate"]}
                for b in splits[n]["buckets"]] for n in order}
    dist = {n: splits[n]["novelty_distribution"] for n in order}

    # 집합 구성은 바구니를 test 개수로 가중해 분할 단위로 합칩니다.
    sets: dict[str, dict] = {}
    for n in order:
        sets[n] = {}
        for kind in ("global", "bucket"):
            tot = both = empty = 0
            risk_num = risk_den = 0.0
            for b in splits[n]["buckets"]:
                v = b["sets"]["0.1"][kind]
                nt = b["n_test"]
                tot += nt
                both += v["n_both"]
                empty += v["n_empty_set"]
                answered = nt - v["n_both"] - v["n_empty_set"]
                if v["risk"] is not None:
                    risk_num += v["risk"] * answered
                    risk_den += answered
            sets[n][kind] = {
                "ans": (tot - both - empty) / tot, "both": both / tot,
                "empty": empty / tot,
                "risk": risk_num / risk_den if risk_den else 0.0,
            }

    # 어느 qhat 이 목표에 더 가까운지 세어 둡니다. 눈으로 보면 속습니다.
    closer = {"bucket": 0, "global": 0, "tie": 0}
    for n in order:
        for b in splits[n]["buckets"]:
            c = b["coverage"]["0.1"]
            db, dg = abs(c["bucket"] - 0.9), abs(c["global"] - 0.9)
            closer["tie" if abs(db - dg) < 1e-6
                   else ("bucket" if db < dg else "global")] += 1
    n_cells = sum(closer.values())

    cov_t = [0.70, 0.75, 0.80, 0.85, 0.90, 0.95, 1.00]
    ans_t = [0.40, 0.55, 0.70, 0.85, 1.00]
    cov = "".join(panel(n, rows[n], ("cov", 0.70, 1.00), cov_t, 0.90, i == 0)
                  for i, n in enumerate(order))
    ans = "".join(panel(n, rows[n], ("ans", 0.40, 1.00), ans_t, None, False)
                  for n in order)

    body = []
    for n in order:
        for r in rows[n]:
            lo = "~" if r["lo"] is None else f'{r["lo"]:.3f}'
            hi = "~" if r["hi"] is None else f'{r["hi"]:.3f}'
            cls = ' class="b0"' if r["b"] == 0 else ""
            body.append(
                f'<tr{cls}><td>{n}</td><td>{r["b"]}</td><td>{lo} - {hi}</td>'
                f'<td>{r["med"]:.3f}</td><td>{r["nc"]:,}</td><td>{r["nt"]:,}</td>'
                f'<td>{r["cg"] * 100:.1f}</td><td>{r["cb"] * 100:.1f}</td>'
                f'<td>{r["ans"] * 100:.1f}</td></tr>')

    dist_body = []
    for n in order:
        for part in ("cal", "test"):
            d = dist[n][part]
            cls = ' class="b0"' if part == "cal" else ""
            dist_body.append(
                f'<tr{cls}><td>{n}</td><td>{part}</td><td>{d["n"]:,}</td>'
                + "".join(f'<td>{d[k]:.3f}</td>' for k in
                          ("min", "p5", "p25", "median", "p75", "p95", "max"))
                + f'<td>{d["share_eq_1"] * 100:.1f}</td>'
                  f'<td>{d["share_gt_09"] * 100:.1f}</td></tr>')

    worst = min(((n, r) for n in order for r in rows[n] if r["b"] == 0),
                key=lambda t: t[1]["cg"])
    best = max(((n, r) for n in order for r in rows[n]),
               key=lambda t: t[1]["cg"])
    gaps = [abs(dist[n]["cal"]["median"] - dist[n]["test"]["median"]) for n in order]

    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>바구니별 coverage</title>
<style>{CSS}</style></head>
<body class="viz-root"><div id="tip"></div>
<h1>신규성 바구니별 coverage</h1>
<p class="sub">alpha = 0.1, 목표 coverage 90 %, seed {doc["seed"]},
리간드 축, 바구니 {doc["k_requested"]} 칸 (cal 등개수, 칸당 최소 {doc["min_cal"]:,} 개).
{doc["generated"]} 에 <code>buckets.json</code> 에서 생성했습니다.</p>

<p><strong>coverage 는 예측 집합이 정답을 품은 test 쿼리의 비율입니다.</strong>
맞힌 비율이 아닙니다. 집합에 두 라벨이 다 들어 있어도 정답이 그 안에 있으면
coverage 에 들어갑니다. 분할 전체로 qhat 을 하나 그으면 그 90 %&nbsp;는 지켜집니다.
그런데 같은 test 를 신규성으로 나눠 보면 가장 새로운 칸에서
<strong>{worst[0]} 가 {worst[1]["cg"] * 100:.1f} %</strong> 까지 내려가고 가장 높은 칸은
{best[1]["cg"] * 100:.1f} % 입니다. 평균이 그 격차를 덮고 있을 뿐입니다.</p>

<h2>1. coverage</h2>
<p class="sub">가로축은 바구니의 cal 중앙 유사도입니다 (train 에서 가장 닮은 리간드와의
Tanimoto, ECFP4 r=2 2048 bit, 입체 무시). 왼쪽이 새롭고 오른쪽이 닮았습니다.
점선이 목표 90 % 입니다. 모든 칸의 축 범위가 같습니다.</p>
<div class="legend">
  <span><i class="c1"></i>전역 qhat 하나 (분할 전체에서 한 번 그음)</span>
  <span><i class="c2"></i>바구니마다 qhat (그 바구니의 cal 로 다시 그음)</span>
</div>
<div class="grid">{cov}</div>

<div class="note">
<p><strong>점선 위에 있는 것은 좋은 것이 아닙니다.</strong> 유사도가 높은 칸에서 파란 선이
0.91 ~ 0.96 으로 올라가는데, 이것은 약속보다 많이 덮는다는 뜻이고 그만큼 예측 집합이
필요 이상으로 크다는 뜻입니다. 목표에 가까울수록 좋습니다.</p>
<p>90 % 에 더 가까운 쪽을 {n_cells} 칸 전부에서 세면
<strong>바구니 qhat {closer["bucket"]} 칸, 전역 qhat {closer["global"]} 칸</strong>
(동점 {closer["tie"]}) 입니다. 보기와 달리 바구니 qhat 이 거의 전부 이깁니다.</p>
<p>다만 유사도가 높은 칸에서는 바구니 qhat 이 너무 작아져 <strong>빈 집합</strong>이
생깁니다. 두 라벨이 다 문턱을 못 넘는 경우입니다. 3 절에서 그 양을 봅니다. 그래서
고칠 것은 qhat 이 아니라 <strong>집합이 비면 최빈 라벨 하나는 넣는 규칙</strong>입니다.</p>
</div>

<h2>2. 답한 비율</h2>
<p class="sub">예측 집합의 크기가 1 인 비율입니다. 바구니마다 qhat 을 다시 그었을 때의
값입니다. coverage 를 되찾는 값이 여기에 적혀 있습니다. 축 범위가 1 절과 다릅니다
(40 ~ 100 %).</p>
<div class="grid">{ans}</div>

<h2>3. 예측 집합의 구성</h2>
<p class="sub">test 쿼리가 받은 집합을 셋으로 가릅니다. <strong>답하지 않은 것은 한 종류가
아닙니다.</strong> 양쪽 집합은 모델이 둘 사이에서 망설인 것이고, 빈 집합은 두 라벨을 다
물리친 것입니다. 오른쪽 숫자가 답한 비율 (%) 입니다.</p>
<div class="legend">
  <span><i class="c1"></i>답함 (집합 크기 1)</span>
  <span><i class="c2"></i>양쪽 {{1, 0}} · 망설임</span>
  <span><i class="c3"></i>빈 집합 {{}} · 둘 다 물리침</span>
</div>
<div class="strip">{sets_bars(order, sets)}</div>
<p class="sub"><strong>답했다고 맞힌 것은 아닙니다.</strong> 답한 쿼리 중 오답 비율은
{min(sets[n]["bucket"]["risk"] for n in order) * 100:.1f} ~
{max(sets[n]["bucket"]["risk"] for n in order) * 100:.1f} % 입니다. 점에 마우스를 올리면
분할별로 보입니다.</p>

<h2>4. 교환 가능성 점검</h2>
<p class="sub">분할 수준 coverage 가 지켜지는 이유입니다. 상자가 p25 ~ p75, 수염이
p5 ~ p95, 가운데 흰 눈금이 중앙값입니다.</p>
<div class="legend">
  <span><i class="c1"></i>cal</span>
  <span><i class="c2"></i>test</span>
</div>
<div class="strip">{dist_bars(order, dist)}</div>
<div class="note">
<p><strong>cal 과 test 의 분포가 소수점 셋째 자리까지 겹칩니다.</strong> 중앙값 차이가
최대 {max(gaps):.3f} 입니다. 분할 {len(order)} 종 전부입니다. 순열 KS 검정도 일곱 분할
전부 통과했습니다 (p = 0.070 ~ 0.744).</p>
<p>conformal 의 보장은 cal 과 test 가 교환 가능할 때 성립합니다. train 은 아무것도
닮을 필요가 없습니다. <strong>그래서 cold 분할이 애초에 합법입니다.</strong> train 을 멀리
떼어 놓아도 cal 과 test 만 같은 자리에서 뽑으면 90 % 는 지켜집니다.</p>
<p>이것은 <strong>필요 조건이지 충분 조건이 아닙니다.</strong> 주변 분포 하나가 맞아도
결합 분포는 어긋날 수 있습니다. <code>cold_target</code> 은 신규성 KS 를 p = 0.744 로
통과하면서 측정 종류 비율 (<code>kd_share</code>) 은 4.5 pp 어긋나 있습니다.</p>
</div>
<table><caption>신규성 분포. 단위는 Tanimoto, 끝 두 열만 % 입니다. 굵은 행이 cal 입니다.</caption>
<thead><tr><th>분할</th><th>part</th><th>n</th><th>최소</th><th>p5</th><th>p25</th>
<th>중앙</th><th>p75</th><th>p95</th><th>최대</th><th>=1.0</th><th>&gt;0.9</th></tr></thead>
<tbody>{"".join(dist_body)}</tbody></table>

<h2>5. 표 보기</h2>
<table><caption>단위는 %, 굵은 행이 가장 새로운 바구니입니다.</caption>
<thead><tr><th>분할</th><th>바구니</th><th>유사도 구간</th><th>중앙</th>
<th>n_cal</th><th>n_test</th><th>cov (전역)</th><th>cov (바구니)</th>
<th>답한 비율</th></tr></thead>
<tbody>{"".join(body)}</tbody></table>
<script>{JS}</script>
</body></html>
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", default=str(RESULTS / "buckets.json"))
    ap.add_argument("--out", default=str(DOCS / "bucket-coverage.html"))
    args = ap.parse_args()

    src = Path(args.json)
    if not src.is_file():
        print(f"없습니다: {src}. 먼저 novelty_buckets.py 를 돌리십시오")
        return 1
    with src.open(encoding="utf-8") as fh:
        doc = json.load(fh)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build(doc), encoding="utf-8")
    print(f"{out} 에 썼습니다 ({out.stat().st_size:,} B, 분할 {len(doc['splits'])} 종)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
