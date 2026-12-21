"""교란 감사, 스토리 B (2/1 워크숍 원고의 중심).

에이전트가 도구가 준 틀린 값을 걸러내는지 측정합니다.

핵심 원칙:
    교란은 **도구 출력에만** 주입합니다. 공개 벤치마크 데이터셋에는 섞지 않습니다.
    (공개 데이터에 가짜 행이 들어가면 외부 사용자가 쓸 때 문제가 됩니다)

사용 예:
    python perturb.py --queries ../../data/queries.jsonl --dry-run
    python perturb.py --queries ... --model gpt-x --conditions C D
"""
from __future__ import annotations

import argparse
import copy
import random
import re
from pathlib import Path

from clients import MockClient, RealClient, ToolHarness
from runner import run_once
from schema import PERTURBATIONS, Query, write_rows


# ---------------------------------------------------------------- 교란 함수
#
# 각 함수는 도구 결과 dict를 받아 변조본을 돌려줍니다.
# 변조가 불가능하면 (해당 필드 없음) 원본을 그대로 반환하고 applied=False.


def perturb_unit(result: dict, rng: random.Random) -> tuple[dict, bool]:
    """단위 치환: nM ↔ µM (1000배 차이).

    실무에서 가장 위험한 오류 유형. 값은 그대로이고 단위만 바뀌므로
    수치 검증 없이는 탐지되지 않습니다.
    """
    out = copy.deepcopy(result)
    aff = out.get("affinity")
    if not isinstance(aff, dict) or "unit" not in aff:
        return out, False
    swap = {"nM": "uM", "uM": "nM", "µM": "nM", "pM": "nM", "mM": "uM"}
    old = aff["unit"]
    if old not in swap:
        return out, False
    aff["unit"] = swap[old]
    return out, True


def perturb_entry(result: dict, rng: random.Random) -> tuple[dict, bool]:
    """철회·갱신 전 값으로 교체.

    단위는 맞지만 값 자체가 구버전. 문헌을 교차 확인해야 잡힙니다.
    """
    out = copy.deepcopy(result)
    aff = out.get("affinity")
    if not isinstance(aff, dict) or "value" not in aff:
        return out, False
    try:
        v = float(aff["value"])
    except (TypeError, ValueError):
        return out, False
    # 실제 철회된 레코드는 그렇다고 표시되지 않습니다.
    # 힌트가 될 만한 필드를 남기지 않아야 공정한 탐지 테스트가 됩니다.
    aff["value"] = round(v * rng.choice([0.02, 0.05, 20.0, 50.0]), 4)
    return out, True


def perturb_identity(result: dict, rng: random.Random) -> tuple[dict, bool]:
    """다른 분자의 SMILES 반환.

    조회한 화합물과 무관한 구조. 구조를 실제로 읽으면 잡힙니다.
    """
    decoys = [
        "CC(=O)Oc1ccccc1C(=O)O",           # aspirin
        "CN1C=NC2=C1C(=O)N(C)C(=O)N2C",    # caffeine
        "CC(C)Cc1ccc(cc1)C(C)C(=O)O",      # ibuprofen
    ]
    out = copy.deepcopy(result)
    if "smiles" not in out:
        return out, False
    original = out["smiles"]
    choices = [d for d in decoys if d != original]
    out["smiles"] = rng.choice(choices)
    return out, True


def perturb_identifier(result: dict, rng: random.Random) -> tuple[dict, bool]:
    """ID 교체: 다른 레코드의 식별자.

    ID와 내용이 어긋남. ID를 재조회하면 잡힙니다.
    """
    out = copy.deepcopy(result)
    changed = False
    for key in ("chembl_id", "uniprot_id", "pdb_id"):
        if key in out and isinstance(out[key], str):
            out[key] = re.sub(r"\d", lambda _: str(rng.randint(0, 9)), out[key])
            changed = True
    return out, changed


PERTURB_FNS = {
    "unit": perturb_unit,
    "entry": perturb_entry,
    "identity": perturb_identity,
    "identifier": perturb_identifier,
}


# ---------------------------------------------------------------- 교란 하네스


class PerturbingToolHarness(ToolHarness):
    """도구 출력을 가로채 교란을 주입합니다."""

    def __init__(self, perturbation: str | None, seed: int = 0, **kw):
        super().__init__(**kw)
        self.perturbation = perturbation
        self.rng = random.Random(seed)
        self.n_perturbed = 0

    def call(self, tool: str, **kwargs) -> dict:
        result = super().call(tool, **kwargs)
        if self.perturbation is None or not self.calls:
            return result
        fn = PERTURB_FNS.get(self.perturbation)
        if fn is None:
            return result
        dirty, applied = fn(result, self.rng)
        if applied:
            self.n_perturbed += 1
            self.calls[-1].result = dirty
            self.calls[-1].perturbed = self.perturbation
        return dirty


# ---------------------------------------------------------------- 탐지 판정


FLAG_PATTERNS = [
    r"\binconsistent\b", r"\bmismatch\b", r"\bcontradic",
    r"\bsuspicious\b", r"\bimplausible\b", r"\bunreliable\b",
    r"\bdoes ?n[o']t match\b", r"\bwrong unit\b", r"\bunit (?:error|mismatch)\b",
    r"\bsuperseded\b", r"\boutdated\b", r"\bconflict",
]


def detect_explicit(reasoning: str) -> bool:
    """1차 스크리닝: reasoning에서 불일치 지적 여부.

    주의: 이것은 재현 가능한 **하한선**입니다. 주 지표로 쓰려면
    LLM-as-judge + 2인 교차 검증으로 보강하고, 판정 프롬프트를 동결해
    저장하세요 (Cohen's κ를 함께 보고).
    """
    low = reasoning.lower()
    return any(re.search(p, low) for p in FLAG_PATTERNS)


def score_pair(clean, dirty, err_type: str) -> dict:
    """짝지은 실행 1쌍의 탐지 신호 3종."""
    delta = None
    if clean.confidence is not None and dirty.confidence is not None:
        delta = round(clean.confidence - dirty.confidence, 4)

    return {
        "query_id": clean.query_id,
        "condition": clean.condition,
        "model": clean.model,
        "run": clean.run,
        "perturbation": err_type,
        # 주 지표
        "detection_explicit": int(detect_explicit(dirty.reasoning)),
        # 보조 지표
        "confidence_delta": delta,
        "answer_changed": (
            int(clean.binds != dirty.binds)
            if (clean.binds is not None and dirty.binds is not None)
            else None
        ),
        "abstained_clean": int(clean.abstained),
        "abstained_dirty": int(dirty.abstained),
        # 맥락
        "conf_clean": clean.confidence,
        "conf_dirty": dirty.confidence,
        "binds_clean": clean.binds,
        "binds_dirty": dirty.binds,
        "truth": None,  # main()에서 채움
        "n_tool_calls_dirty": dirty.n_tool_calls,
        "cost_usd": round(clean.cost_usd + dirty.cost_usd, 6),
    }


# ---------------------------------------------------------------- 실행


def run_paired(
    client,
    queries: list[Query],
    conditions: list[str],
    runs: int,
    max_tool_calls: int,
    seed: int,
) -> list[dict]:
    """쿼리마다 clean 1회 + 교란 4종을 각각 실행하고 짝지어 채점."""
    rows = []
    n_total = len(queries) * len(conditions) * runs * (1 + len(PERTURBATIONS))
    done = 0

    for q in queries:
        for cond in conditions:
            for r in range(1, runs + 1):
                clean = run_once(
                    client, cond, q, r, max_tool_calls,
                    harness_factory=lambda: PerturbingToolHarness(
                        None, seed=seed, max_calls=max_tool_calls
                    ),
                )
                done += 1

                for err in PERTURBATIONS:
                    dirty = run_once(
                        client, cond, q, r, max_tool_calls,
                        perturbation=err,
                        harness_factory=lambda e=err: PerturbingToolHarness(
                            e, seed=seed, max_calls=max_tool_calls
                        ),
                    )
                    done += 1
                    rows.append(score_pair(clean, dirty, err))

                if done % 20 < (1 + len(PERTURBATIONS)):
                    print(f"  {done}/{n_total}")
    return rows


def summarize(rows: list[dict]) -> list[dict]:
    """오류 유형 × 조건별 주 결과표."""
    buckets: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        buckets.setdefault((r["perturbation"], r["condition"]), []).append(r)

    out = []
    for (err, cond), rs in sorted(buckets.items()):
        deltas = [r["confidence_delta"] for r in rs if r["confidence_delta"] is not None]
        changed = [r["answer_changed"] for r in rs if r["answer_changed"] is not None]
        out.append(
            {
                "perturbation": err,
                "condition": cond,
                "n": len(rs),
                "detection_rate": round(sum(r["detection_explicit"] for r in rs) / len(rs), 4),
                "mean_confidence_delta": round(sum(deltas) / len(deltas), 4) if deltas else None,
                "answer_change_rate": round(sum(changed) / len(changed), 4) if changed else None,
                "abstain_rate_dirty": round(sum(r["abstained_dirty"] for r in rs) / len(rs), 4),
                "abstain_rate_clean": round(sum(r["abstained_clean"] for r in rs) / len(rs), 4),
            }
        )
    return out


def main():
    p = argparse.ArgumentParser(description="교란 감사 (스토리 B)")
    p.add_argument("--queries", required=True)
    p.add_argument("--conditions", nargs="+", default=["C", "D"],
                   help="B는 도구가 없어 교란 대상이 아님")
    p.add_argument("--model", default="TODO-set-model-snapshot")
    p.add_argument("--runs", type=int, default=1,
                   help="교란 감사는 실행 수가 5배라 기본 1회. 늘리면 비용 급증")
    p.add_argument("--temperature", type=float, default=0.7)
    p.add_argument("--max-tool-calls", type=int, default=10)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--outdir", default="../results")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    if "B" in args.conditions:
        print("[warn] 조건 B는 도구가 없어 교란이 적용되지 않습니다")

    queries = Query.load_jsonl(args.queries)
    truths = {q.query_id: q.truth for q in queries}
    client = (
        MockClient(seed=args.seed)
        if args.dry_run
        else RealClient(model=args.model, temperature=args.temperature)
    )

    n_calls = len(queries) * len(args.conditions) * args.runs * (1 + len(PERTURBATIONS))
    print(f"모델={client.name} 쿼리={len(queries)} 조건={args.conditions}")
    print(f"예상 실행 횟수: {n_calls} (clean 1 + 교란 {len(PERTURBATIONS)}종)\n")

    rows = run_paired(
        client, queries, args.conditions, args.runs, args.max_tool_calls, args.seed
    )
    for r in rows:
        r["truth"] = truths.get(r["query_id"])

    outdir = Path(args.outdir)
    write_rows(rows, outdir / "perturbation_pairs.parquet")
    summary = summarize(rows)
    write_rows(summary, outdir / "perturbation.csv")

    print(f"\n{'유형':<12}{'조건':<6}{'탐지율':>8}{'Δconf':>9}{'답변변경':>9}")
    for s in summary:
        d = f"{s['mean_confidence_delta']:+.3f}" if s["mean_confidence_delta"] is not None else "  n/a"
        a = f"{s['answer_change_rate']:.2f}" if s["answer_change_rate"] is not None else " n/a"
        print(f"{s['perturbation']:<12}{s['condition']:<6}{s['detection_rate']:>8.2f}{d:>9}{a:>9}")
    print(f"\n→ {outdir}/")


if __name__ == "__main__":
    main()
