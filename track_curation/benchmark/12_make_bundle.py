#!/usr/bin/env python3
"""팀에 넘길 벤치마크 묶음을 모으고 해시를 적습니다.

    python 12_make_bundle.py                 # 기본 묶음
    python 12_make_bundle.py --with-pairs    # 쌍 수준 표까지

**묶음은 저장소의 폴더 구조를 그대로 흉내 냅니다.** 받은 사람이 `data/` 를 자기
`track_curation/benchmark/data/` 위에 덮으면 `08_make_splits.py` 가 경로를 하나도 고치지
않고 돕니다. 이름을 평평하게 바꾸면 그 성질이 사라집니다.

복사가 아니라 **하드링크**입니다. 원본과 같은 파일시스템이라 공간을 쓰지 않습니다. 링크가
안 되면 (다른 장치) 복사로 떨어집니다. 하드링크이므로 묶음 안의 파일을 고치면 원본도
바뀝니다. 묶음은 업로드용 전시대이지 사본이 아닙니다.

**데이터셋의 기준은 큐레이션 측정 표입니다** (`splits/measurements.tsv`). 한 행이 측정
하나이고 `inchikey_curated`, `ligand_cluster`, `scaffold_id`, `protein_id`, `protein_group`,
`date_publication` 을 들고 있습니다. 분할을 가르는 키가 전부 이 표 안에 있습니다. 원본
`bindingdb_kdki.tsv` 는 큐레이션 키가 없어 **기준은 아니지만** 묶음에 같이 넣습니다.
큐레이션이 무엇을 버렸는지 (키가 안 나온 측정 2,784 건) 볼 수 있는 유일한 파일이고,
`ligand_inchikey`, `chembl_id`, `target_name`, `uniprot_swissprot`, `organism`,
`article_doi` 같은 BindingDB 원본 열은 거기에만 있습니다.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHUNK = 1 << 20


@dataclass(frozen=True)
class Item:
    """묶음에 들어가는 파일 하나.

    `rel` 은 묶음 안에서의 경로이고 저장소 안에서의 경로와 같습니다. 두 경로를 하나로
    두는 것이 이 묶음의 유일한 설계 결정입니다. 받은 사람이 덮어쓰기만 하면 되게 합니다.
    """

    rel: str
    tier: str
    needed_by_08: bool
    stage: str
    note: str


ITEMS = (
    # 순서가 곧 파이프라인 순서입니다. 안내 페이지와 MANIFEST 가 이 순서를 그대로 씁니다.
    #
    # **설명에 스크립트 번호를 쓰지 않습니다.** 이 글은 묶음을 받는 사람이 읽고, 그 사람은
    # `02` 나 `08` 이 무엇인지 모릅니다 (예지님, 2026-12-20). 무엇을 하는 단계인지 풀어 씁니다.
    Item("data/all/bindingdb_kdki.tsv", "core", False, "stage0",
         "BindingDB 원본에서 Kd 와 Ki 측정만 뽑은 표입니다. 한 행이 측정 하나이고, 부등호는 "
         "값과 따로 적혀 있습니다. 표준화한 분자 키가 아직 없습니다"),
    Item("data/all/ligands_curated.tsv", "core", True, "stage1",
         "SMILES 를 씻어 분자마다 <b>표준화한 키</b>를 다시 계산한 표입니다. 염과 용매를 떼고 "
         "전하를 중화합니다. 같은 분자를 하나로 보는 기준이 여기서 정해집니다"),
    Item("data/all/ligand_clusters.tsv", "core", True, "stage1",
         "분자를 <b>닮은 것끼리 묶은</b> 표입니다. 지문 유사도 0.60 묶음과 고리 뼈대 묶음 "
         "두 가지가 들어 있습니다. 비슷한 분자가 train 과 test 로 갈리지 않게 하는 데 씁니다"),
    Item("data/all/proteins_grouped.tsv", "core", True, "stage1",
         "단백질을 <b>닮은 것끼리 묶은</b> 표입니다. 서열 동일성 30 % 와 50 % 묶음, 그리고 "
         "같은 UniProt 번호를 공유하는지가 들어 있습니다"),
    Item("data/all/proteins.fasta", "core", True, "stage1",
         "고유 단백질 서열입니다. 머리글이 서열의 짧은 이름이고 본문이 서열입니다. 쿼리의 "
         "서열을 위 묶음 표에 잇는 다리로 씁니다"),
    Item("data/all/splits/measurements.tsv", "core", False, "stage2",
         "<b>큐레이션 측정 표. 데이터셋의 기준입니다.</b> 원본 측정에 표준화한 분자 키와 "
         "분자·단백질 묶음을 붙인 것이라, 데이터를 나누는 데 쓰는 기준이 전부 이 한 표에 "
         "모여 있습니다"),
    Item("data/all/bindingdb_all_queries.jsonl", "core", True, "stage3",
         "<b>평가에 쓰는 문제지입니다.</b> 같은 (분자, 단백질) 쌍의 측정을 하나로 모으고 "
         "결합 여부를 정했습니다. 열은 네 개뿐입니다. 모델에게 주는 것은 SMILES 와 서열이고 "
         "<code>truth</code> 는 채점용입니다"),
    Item("data/all/bindingdb_all_queries_meta.tsv", "core", True, "stage3",
         "같은 문제지의 <b>뒷면</b>입니다. 측정값, 부등호, 몇 건을 합쳤는지, 출처, 논문 "
         "발행일, 표준화한 분자 키가 들어 있습니다. 발행일로 나누는 분할이 이 파일을 읽습니다"),
    Item("data/all/splits_assignment.tsv", "core", False, "stage4",
         "<b>동결한 분할 9 종입니다.</b> 문제마다 train / cal / test / drop 중 하나가 "
         "분할마다 적혀 있습니다. 다시 만들면 이 파일과 바이트 단위로 같아야 합니다"),
    Item("data/all/splits_summary.tsv", "core", False, "stage4",
         "분할마다 각 칸의 크기, 결합 비율, Kd 비율, 부등호 값 비율을 적은 요약입니다. "
         "분할이 치우쳐 있는지 한눈에 보는 용도입니다"),
    Item("data/all/splits/pairs_08.tsv", "core", False, "stage4",
         "표준화한 분자 키와 분할 9 열을 한 줄에 둔 표입니다. test 가 train 과 정말 다른지 "
         "(누출을 재는) 계산의 입력입니다"),
    Item("data/all/splits/pairs.tsv", "pairs", False, "optional",
         "쌍 수준 표입니다. 대표값이 부등호 없는 측정만의 중앙값이라 <b>이미 합치는 규칙을 "
         "적용했습니다.</b> 그래서 기본 묶음에서는 뺍니다"),
)


def digest_and_count(path: Path) -> tuple[str, int, int]:
    """(sha256, 바이트, 줄 수). 파일을 한 번만 읽습니다.

    줄 수는 텍스트 파일에만 뜻이 있습니다. 바이너리에는 개행이 우연히 들어 있을 뿐이라
    호출하는 쪽이 쓸지 말지 정합니다. 1 GB 가 넘는 파일이 있으므로 compute node 에서
    돌리십시오.
    """
    h = hashlib.sha256()
    size = 0
    lines = 0
    with path.open("rb") as fh:
        while block := fh.read(CHUNK):
            h.update(block)
            size += len(block)
            lines += block.count(b"\n")
    return h.hexdigest(), size, lines


def place(src: Path, dst: Path) -> str:
    """하드링크를 걸고, 안 되면 복사합니다. 이미 같은 inode 면 아무것도 하지 않습니다."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        if dst.samefile(src):
            return "link"
        dst.unlink()
    try:
        os.link(src, dst)
        return "link"
    except OSError:
        shutil.copy2(src, dst)
        return "copy"


def size_mb(n: int) -> str:
    return f"{n / (1 << 20):,.0f} MB"


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--out", type=Path, default=HERE / "data" / "all" / "bundle",
                   help="묶음을 놓을 폴더. 기본은 data/all/bundle (gitignore 안쪽입니다)")
    p.add_argument("--with-pairs", action="store_true",
                   help="쌍 수준 pairs.tsv 를 같이 넣습니다 (480 MB). 이미 병합 규칙을 "
                        "적용한 표라 기본에서는 뺍니다")
    args = p.parse_args()

    tiers = {"core"}
    if args.with_pairs:
        tiers.add("pairs")
    chosen = [it for it in ITEMS if it.tier in tiers]

    missing = [it.rel for it in chosen if not (HERE / it.rel).is_file()]
    if missing:
        sys.exit(
            "묶음에 넣을 파일이 없습니다:\n  " + "\n  ".join(missing) +
            "\n먼저 해당 단계를 돌리십시오 (README 의 단계 표 참고)."
        )

    args.out.mkdir(parents=True, exist_ok=True)
    print(f"묶음 {args.out}")
    print(f"파일 {len(chosen)} 개\n")

    rows = []
    total = 0
    for it in chosen:
        src = HERE / it.rel
        how = place(src, args.out / it.rel)
        sha, size, lines = digest_and_count(src)
        total += size
        rows.append((it, sha, size, lines))
        print(f"  {how}  {it.rel:<46} {size_mb(size):>10}  {lines:>9,} 줄  {sha[:12]}")

    manifest = args.out / "MANIFEST.tsv"
    with manifest.open("w", encoding="utf-8") as fh:
        fh.write("path\ttier\tstage\tbytes\tlines\tsha256\tneeded_by_08\tnote\n")
        for it, sha, size, lines in rows:
            fh.write(f"{it.rel}\t{it.tier}\t{it.stage}\t{size}\t{lines}\t{sha}\t"
                     f"{int(it.needed_by_08)}\t{it.note}\n")

    (args.out / "README.md").write_text(readme(rows, total), encoding="utf-8")

    print(f"\n합계 {size_mb(total)}")
    print(f"{manifest}")
    print(f"{args.out / 'README.md'}")


def readme(rows, total: int) -> str:
    """받은 사람이 읽을 안내. 저장소가 아니라 Drive 폴더 안에 놓입니다."""
    table = "\n".join(
        f"| `{it.rel}` | {size_mb(size)} | {lines:,} | {'예' if it.needed_by_08 else '아니오'} | {it.note} |"
        for it, _sha, size, lines in rows
    )
    return f"""# abstain-dti 벤치마크 묶음

생성 `12_make_bundle.py`. 합계 {size_mb(total)}.

이 폴더는 **저장소의 폴더 구조를 그대로 흉내 냅니다.** `data/` 를 저장소의
`track_curation/benchmark/data/` 위에 덮으면 경로를 고치지 않고 코드가 돕니다.

```bash
git clone https://github.com/Pseudo-Lab/abstain-dti
cd abstain-dti/track_curation/benchmark
rsync -a <내려받은 폴더>/data/ data/
```

## 들어 있는 것

| 파일 | 크기 | 줄 | `08` 이 읽나 | 무엇 |
| --- | ---: | ---: | --- | --- |
{table}

**데이터셋의 기준은 `data/all/splits/measurements.tsv` 입니다.** 한 행이 측정 하나이고,
분할을 가르는 키 (`inchikey_curated`, `ligand_cluster`, `scaffold_id`, `protein_id`,
`protein_group`, `date_publication`) 를 전부 들고 있습니다. 원본 `bindingdb_kdki.tsv` 는
큐레이션 키가 없어 기준이 아닙니다.

## 받은 것이 온전한지

```bash
python track_curation/benchmark/13_verify_bundle.py --bundle <내려받은 폴더>
```

`MANIFEST.tsv` 의 sha256 과 대조합니다. 한 줄이라도 어긋나면 종료 코드가 0 이 아닙니다.

## 같은 분할을 다시 만들기

```bash
cd track_curation/benchmark
python 08_make_splits.py
cmp data/all/splits_assignment.tsv <내려받은 폴더>/data/all/splits_assignment.tsv
```

`cmp` 가 조용하면 바이트 단위로 같습니다. 씨앗 42 와 내용 기반 `query_id` 덕분입니다.

## 자기 분할 만들기

같은 규칙에 손잡이만 바꿉니다. **배정표를 덮어쓰지 않게 `--out-dir` 을 주십시오.**

```bash
# 씨앗을 바꿉니다
python 08_make_splits.py --seed 7 --out-dir data/all/splits_seed7

# 비율을 바꿉니다 (train 0.6, 나머지 절반씩)
python 08_make_splits.py --train-fraction 0.6 --out-dir data/all/splits_60

# temporal 경계 연도를 바꿉니다
python 08_make_splits.py --cutoff-year 2023 --out-dir data/all/splits_cut2023
```

손잡이는 넷입니다.

| 손잡이 | 기본 | 무엇을 바꾸나 |
| --- | --- | --- |
| `--seed` | 42 | 그룹을 어느 칸에 넣을지. 분할 정의는 그대로입니다 |
| `--train-fraction` | 0.7 | train 비중. 나머지가 holdout 이고 cal 과 test 로 반 갈립니다 |
| `--test-fraction-of-holdout` | 0.5 | holdout 을 cal 과 test 로 가르는 비율 |
| `--cutoff-year` | 2025 | `temporal` 의 경계. 이 연도 이상이 holdout |

**`cold_both` 와 `cold_both_cluster` 는 `--train-fraction` 을 제곱근으로 씁니다.** 두 축을
각각 가르기 때문입니다. train 은 0.70 이 되지만 holdout 은 `(1 - 0.7**0.5)**2 = 0.027` 이고
한쪽만 걸치는 쌍은 `drop` 입니다. `temporal` 은 이 값을 아예 읽지 않습니다.

분할을 새로 만들면 **누출을 다시 재야 합니다.** 분할 이름이 cold 라고 해서 test 가 train 과
다르다는 보장이 없습니다. 재는 법은 저장소의 `track_curation/benchmark/README.md` 의
"5c 를 08 평면에 돌리는 법" 절에 있습니다.

## 라이선스

`curation_source` 가 `ChEMBL` 인 행은 **CC BY-SA 3.0** 입니다 (측정의 66 %). 이 묶음은
**팀 내부 공유용**이고 공개 재배포본이 아닙니다. 공개하려면 그 행을 걸러야 합니다
(`06_split_license.py`).
"""


if __name__ == "__main__":
    main()
