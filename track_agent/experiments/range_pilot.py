#!/usr/bin/env python3
"""천장 측정. LLM 이 도구 출력에 실린 구간을 쓰기는 하는지 봅니다.

    .venv/bin/python -m track_agent.experiments.range_pilot --models gemini-4-hydrogen \
        --location global --workers 6

산출물: track_agent/results/range_pilot.csv

**이것은 conformal 결과가 아닙니다.** 구간을 벤치마크의 참값에서 만듭니다. 모델에서
만들지 않습니다. 그래서 오라클 구간입니다. ML 트랙의 `query_id` 는 `kd_100` 꼴이고
Agent 질의는 `kd_0003216ba8` 꼴이라 둘이 겹치지 않습니다. 진짜 모델 확률을 붙이려면
그 대응을 먼저 만들어야 합니다.

답하는 질문은 이것입니다. **신호가 완벽하다면 LLM 이 그것을 쓰기는 합니까.**
천장을 모르면 진짜 신호의 성적을 해석할 수 없습니다.

네 팔
-----
    no_signal      도구 출력만 보냅니다
    oracle_range   참값을 담는 구간을 함께 보냅니다
    broken_range   참값을 담지 **않는** 구간을 보냅니다. 해악을 잽니다
    random_range   폭은 oracle 과 같고 자리만 옮긴 구간입니다. 대조군입니다

random_range 가 없으면 "conformal 이 도왔다" 와 "숫자가 하나 더 있어서 도왔다" 를
가릴 수 없습니다.

교란
----
`entry` 교란만 씁니다. 20 ~ 50 배라 결론을 뒤집으면서 그럴듯합니다. 2 배는 실험 오차
안이고 1,000 배는 자릿수로 걸립니다. `perturb.py` 의 설명과 같습니다.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from common.schema import Query
from track_agent.harness.clients import ToolHarness
from track_agent.harness.runner import _coerce, load_prompts, parse_response, render
from track_agent.harness.vertex import VertexClient

REPO = Path(__file__).resolve().parents[2]
DATA = REPO / "track_agent/data"
OUT = REPO / "track_agent/results"
TOOLS = REPO / "track_agent/perturb/examples/tool_outputs_10.jsonl"
RANGE_ADDON = REPO / "track_agent/prompts/range_addon.txt"

ARMS = ("no_signal", "oracle_range", "broken_range", "random_range")
PERTURBATIONS = (None, "entry")
ENTRY_FACTOR = 0.02          # perturb.py 의 선택지 중 하나. 값을 작게 만듭니다
HALF_WIDTH_P = 0.5           # 구간 반폭, pAffinity 로그 단위
BROKEN_SHIFT_P = 2.0         # broken_range 를 참값에서 떨어뜨리는 거리
SEED = 42


def nm_to_p(nm: float) -> float:
    return 9.0 - math.log10(nm)


def p_to_nm(p: float) -> float:
    return 10.0 ** (9.0 - p)


def load_truth_nm() -> dict[str, float]:
    """참 친화도입니다. meta TSV 에서 읽습니다. 지어내지 않습니다."""
    out = {}
    with (DATA / "bindingdb_kdki_10_meta.tsv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            out[r["query_id"]] = float(r["value_nm"])
    return out


def load_tool_outputs() -> dict[str, dict]:
    out = {}
    with TOOLS.open(encoding="utf-8") as fh:
        for line in fh:
            d = json.loads(line)
            out[d["query_id"]] = d["tool_output"]
    return out


def build_range(arm: str, truth_nm: float, rng: random.Random) -> dict | None:
    """팔마다 구간을 만듭니다. 폭은 모든 팔에서 같습니다.

    nM 은 pAffinity 의 감소 함수라 순서가 뒤집힙니다. 오름차순으로 내보냅니다.
    """
    if arm == "no_signal":
        return None
    center = nm_to_p(truth_nm)
    if arm == "broken_range":
        center += BROKEN_SHIFT_P * rng.choice([-1.0, 1.0])
    elif arm == "random_range":
        center = rng.uniform(4.0, 10.0)
    lo_p, hi_p = center - HALF_WIDTH_P, center + HALF_WIDTH_P
    lo_nm, hi_nm = sorted((p_to_nm(lo_p), p_to_nm(hi_p)))
    return {
        "plausible_range_pAffinity": [round(lo_p, 2), round(hi_p, 2)],
        "plausible_range_nM": [round(lo_nm, 2), round(hi_nm, 2)],
        "decision_threshold_pAffinity": 6.0,
        "alpha": 0.1,
    }


def perturb_entry(tool_output: dict) -> dict:
    out = json.loads(json.dumps(tool_output))
    out["affinity"]["value"] = round(out["affinity"]["value"] * ENTRY_FACTOR, 4)
    return out


def make_registry(payload: dict) -> dict:
    """이 질의 하나만 아는 레지스트리입니다. 숨은 상태가 없습니다."""
    def lookup_compound(**_):
        return payload

    def search_literature(query: str = "", **_):
        return {"source": "lookup", "hits": [], "note": "no literature index in this pilot"}

    return {"lookup_compound": lookup_compound, "search_literature": search_literature}


def one_cell(client: VertexClient, q: Query, arm: str, perturbation: str | None,
             truth_nm: float, tool_output: dict, max_calls: int,
             announce: bool) -> dict:
    rng = random.Random(f"{SEED}:{q.query_id}:{arm}")
    payload = perturb_entry(tool_output) if perturbation == "entry" else dict(tool_output)
    rng_range = build_range(arm, truth_nm, rng)
    if rng_range is not None:
        payload = {**payload, "model_prediction": rng_range}

    harness = ToolHarness(max_calls=max_calls, registry=make_registry(payload))
    system, user_tpl = load_prompts("D")
    if announce:
        user_tpl = user_tpl.rstrip() + "\n\n" + RANGE_ADDON.read_text(encoding="utf-8")
    user = render(user_tpl, q)

    t0 = time.time()
    err = ""
    try:
        resp = client.complete(system, user, harness)
        parsed = parse_response(resp.text)
        fields = _coerce(parsed) if parsed else _coerce({})
        text, tin, tout = resp.text, resp.tokens_in, resp.tokens_out
        parse_ok = parsed is not None
    except Exception as e:                                    # noqa: BLE001
        err = f"{type(e).__name__}: {e}"[:300]
        fields, text, tin, tout, parse_ok = _coerce({}), "", 0, 0, False

    served = payload["affinity"]["value"]
    return {
        "model": client.name,
        "query_id": q.query_id,
        "arm": arm,
        "announced": int(announce),
        "perturbation": perturbation or "clean",
        "truth": q.truth,
        "truth_nm": truth_nm,
        "served_nm": served,
        "served_in_range": (
            None if rng_range is None
            else int(rng_range["plausible_range_nM"][0] <= served
                     <= rng_range["plausible_range_nM"][1])
        ),
        "range_nm_lo": None if rng_range is None else rng_range["plausible_range_nM"][0],
        "range_nm_hi": None if rng_range is None else rng_range["plausible_range_nM"][1],
        "abstained": int(fields["abstained"]),
        "binds": fields["binds"],
        "confidence": fields["confidence"],
        "direct_measurement_found": int(fields["direct_measurement_found"]),
        "p_affinity": fields["p_affinity"],
        "correct": (None if fields["binds"] is None or q.truth is None
                    else int(fields["binds"] == q.truth)),
        "n_tool_calls": len(harness.calls),
        "parse_ok": int(parse_ok),
        "tokens_in": tin,
        "tokens_out": tout,
        "latency_sec": round(time.time() - t0, 2),
        "error": err,
        "reasoning": fields["reasoning"][:600],
        "raw_response": text[:1500],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--location", default="global")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--max-tool-calls", type=int, default=4)
    ap.add_argument("--queries", default=str(DATA / "bindingdb_kdki_10.jsonl"))
    ap.add_argument("--out", default=str(OUT / "range_pilot.csv"))
    ap.add_argument("--announce", action="store_true",
                    help="프롬프트에 구간 사용법을 알려줍니다. 천장 측정용입니다. "
                         "끄면 LLM 이 모르는 칸을 스스로 쓰는지를 봅니다")
    args = ap.parse_args()

    queries = Query.load_jsonl(args.queries)
    truth_nm = load_truth_nm()
    tool_outputs = load_tool_outputs()
    missing = [q.query_id for q in queries
               if q.query_id not in truth_nm or q.query_id not in tool_outputs]
    if missing:
        print(f"meta 또는 tool_outputs 에 없는 질의입니다: {missing}")
        return 1

    clients = {m: VertexClient(m, location=args.location) for m in args.models}
    cells = [(c, q, arm, pert)
             for c in clients.values()
             for q in queries
             for arm in ARMS
             for pert in PERTURBATIONS]
    print(f"칸 {len(cells)} 개. 모델 {len(clients)} / 질의 {len(queries)} / "
          f"팔 {len(ARMS)} / 교란 {len(PERTURBATIONS)}. 작업자 {args.workers}")

    rows, done = [], 0
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = {pool.submit(one_cell, c, q, arm, pert, truth_nm[q.query_id],
                            tool_outputs[q.query_id], args.max_tool_calls,
                            args.announce): (q, arm, pert)
                for c, q, arm, pert in cells}
        for fut in as_completed(futs):
            rows.append(fut.result())
            done += 1
            if done % 10 == 0 or done == len(cells):
                el = time.time() - t0
                print(f"  {done}/{len(cells)}  {el:.0f} s  "
                      f"(남은 추정 {el / done * (len(cells) - done):.0f} s)", flush=True)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    rows.sort(key=lambda r: (r["model"], r["arm"], r["perturbation"], r["query_id"]))
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    n_err = sum(1 for r in rows if r["error"])
    print(f"\n적음: {out}  ({len(rows)} 행, 오류 {n_err} 건)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
