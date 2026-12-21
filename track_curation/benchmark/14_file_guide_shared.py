#!/usr/bin/env python3
"""묶음을 받는 사람을 위한 안내서 `file_guide_shared.html` 을 **생성합니다.**

    python 12_make_bundle.py && python 14_file_guide_shared.py

`10_file_guide.py` 와 다릅니다. 그쪽은 **저장소 작업자**용이고 폴더 전체를 설명합니다.
이쪽은 **묶음을 받은 사람**용이고 묶음 안에 있는 파일만 설명합니다. 쪽은 두 군데에
씁니다. 저장소 안 (`file_guide_shared.html`) 과 묶음 안 (`<묶음>/file_guide_shared.html`)
입니다. 묶음 쪽을 같이 쓰는 이유는, 받은 사람이 저장소를 clone 하기 전에 Drive 폴더만
열어도 읽을 수 있어야 하기 때문입니다.

**숫자와 열 이름은 하나도 적어 두지 않습니다.** 줄 수와 해시는 `MANIFEST.tsv` 에서,
열 이름은 파일의 머리글에서 그때 읽습니다. 산문만 이 파일 안에 있습니다. 손으로 적은
숫자는 반드시 갈라집니다 (`10_file_guide.py` 머리글 참고).

쪽의 순서는 셋입니다.

    00 구조      파이프라인 흐름과 단계별 묶음
    01 파일      단계마다 파일 하나씩, 한 줄 설명과 실제 열 이름
    02 재현      같은 분할을 다시 만들기, 자기 분할 만들기
"""

from __future__ import annotations

import argparse
import csv
import html
import importlib.util
import json
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent

# 두 쪽의 모양을 한 곳에서 관리하려고 `10_file_guide.py` 의 STYLE 을 그대로 씁니다.
# 파일 이름이 숫자로 시작해 보통 import 가 안 되므로 importlib 로 불러옵니다.
# 10 이 사라지거나 이름이 바뀌면 여기서 바로 터집니다. 조용히 다른 모양이 되는 것보다 낫습니다.
def _load_style() -> str:
    path = HERE / "10_file_guide.py"
    spec = importlib.util.spec_from_file_location("file_guide", path)
    if spec is None or spec.loader is None:
        sys.exit(f"{path} 를 읽을 수 없습니다. 모양을 거기서 가져옵니다.")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.STYLE


STAGES = [
    ("stage0", "0", "원본", "BindingDB 에서 Kd 와 Ki 측정만 뽑은 표입니다. "
     "표준화한 분자 키가 아직 없고, 큐레이션이 무엇을 버렸는지 볼 수 있는 유일한 파일입니다."),
    ("stage1", "1", "동일성", "같은 분자와 같은 단백질을 하나로 보는 기준, 그리고 "
     "닮은 것끼리의 묶음을 만듭니다. <b>분할을 다시 만들려면 이 넷이 다 있어야 합니다.</b>"),
    ("stage2", "2", "큐레이션 측정 표", "원본 측정에 위 동일성과 묶음을 붙인 표입니다. "
     "<b>데이터셋의 기준입니다.</b>"),
    ("stage3", "3", "라벨", "같은 (분자, 단백질) 쌍의 측정을 하나로 모으고 결합 여부를 "
     "정합니다. 평가에 쓰는 문제지입니다."),
    ("stage4", "4", "분할", "train / cal / test 를 긋습니다. 머신러닝 트랙과 LLM 트랙이 "
     "실제로 읽는 것은 이 배정표입니다."),
    ("optional", "+", "선택", "기본 묶음에는 없습니다. <code>--with-pairs</code> 로 넣습니다."),
]


def esc(x) -> str:
    return html.escape(str(x))


def size_mb(n: int) -> str:
    return f"{n / (1 << 20):,.0f} MB" if n >= (1 << 20) else f"{n / 1024:,.1f} KB"


def read_manifest(bundle: Path) -> list[dict]:
    path = bundle / "MANIFEST.tsv"
    if not path.is_file():
        sys.exit(f"MANIFEST.tsv 가 없습니다: {path}\n먼저 12_make_bundle.py 를 돌리십시오.")
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def columns_of(path: Path) -> list[str]:
    """파일이 실제로 들고 있는 열 이름. 적어 두지 않고 그때 읽습니다."""
    if not path.is_file():
        return []
    if path.suffix == ".jsonl":
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    return list(json.loads(line))
        return []
    if path.suffix == ".fasta":
        return ["(FASTA. 헤더가 protein_id, 본문이 서열입니다)"]
    with path.open(encoding="utf-8") as fh:
        head = fh.readline().rstrip("\n")
    return head.split("\t") if head else []


def build(bundle: Path, rows: list[dict]) -> str:
    today = date.today().isoformat()
    total = sum(int(r["bytes"]) for r in rows)
    by_stage: dict[str, list[dict]] = {}
    for r in rows:
        by_stage.setdefault(r.get("stage", "optional"), []).append(r)

    # --- 00 구조. 단계마다 칸 하나입니다.
    flow = []
    for key, num, title, _lead in STAGES:
        if key not in by_stage or key == "optional":
            continue
        if flow:
            flow.append('<span class="ar">&rarr;</span>')
        names = "<br>".join(esc(Path(r["path"]).name) for r in by_stage[key])
        flow.append(f'<span><b>{num}. {esc(title)}</b><br>'
                    f'<span class="c2">{names}</span></span>')
    flow_html = "".join(flow)

    # --- 01 파일. 단계마다 표 하나입니다.
    sections = []
    for key, num, title, lead in STAGES:
        items = by_stage.get(key)
        if not items:
            continue
        body = []
        for r in items:
            path = bundle / r["path"]
            cols = columns_of(path)
            col_html = (
                "".join(f"<code>{esc(c)}</code> " for c in cols[:40])
                if cols else '<span class="c2">파일이 없습니다</span>'
            )
            if len(cols) > 40:
                col_html += f'<span class="c2">외 {len(cols) - 40} 개</span>'
            need = ("<b>예</b>" if r.get("needed_by_08") == "1" else "아니오")
            body.append(
                f'<tr><td class="f">{esc(Path(r["path"]).name)}</td>'
                f'<td class="num">{int(r["lines"]):,}</td>'
                f'<td class="num">{size_mb(int(r["bytes"]))}</td>'
                f'<td class="num">{need}</td>'
                f'<td class="desc">{r["note"]}</td></tr>'
                f'<tr><td class="cols" colspan="5">'
                f'<span class="collab">열 {len(cols)} 개</span>{col_html}</td></tr>'
            )
        sections.append(f"""
<h3><span class="n">{num}</span>{esc(title)}</h3>
<p class="lead">{lead}</p>
<table>
<tr><th>파일</th><th class="num">줄</th><th class="num">크기</th>
    <th class="num">분할 재생성에<br>필요한가</th><th>무엇</th></tr>
{chr(10).join(body)}
</table>""")

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>abstain-dti 벤치마크 묶음 안내</title>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+KR:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
{_load_style()}
  td.cols{{padding-top:0;border-bottom:1px solid var(--line);line-height:2.1}}
  td.cols code{{font-size:11.5px}}
  .collab{{display:inline-block;font-size:11px;color:var(--muted);
    font-family:'IBM Plex Sans KR',sans-serif;margin-right:8px}}
</style>
</head>
<body>
<div class="wrap">

<header>
  <h1>abstain-dti 벤치마크 묶음 안내</h1>
  <div class="sub">파일 {len(rows)} 개 · {size_mb(total)} · {today} 생성</div>
</header>

<div class="gen">
  <b>이 쪽은 생성물입니다.</b> 만드는 코드는 <code>14_file_guide_shared.py</code> 이고,
  줄 수와 해시는 <code>MANIFEST.tsv</code> 에서, 열 이름은 파일의 머리글에서 그때 읽습니다.
  손으로 고치지 마십시오.
</div>

<h2><span class="n">00</span>구조</h2>
<p class="lead">
  원본에서 분할까지 다섯 단계입니다. 아래 <b>01 파일</b> 절의 차례가 이 순서와 같습니다.
</p>

<div class="flow">{flow_html}</div>

<p class="desc">
  <b>분할은 묶음을 통째로 한 칸에 넣는 방식입니다.</b> 닮은 분자나 닮은 단백질이 train 과
  test 에 갈라 앉으면 test 가 새롭지 않게 되므로, 단계 1 의 묶음이 있어야 단계 4 를 그을 수
  있습니다. 표에서 "분할 재생성에 필요한가" 가 <b>예</b> 인 여섯 개가 그래서 필요합니다.
</p>

<div class="warn">
  <b>데이터셋의 기준은 <code>splits/measurements.tsv</code> 입니다.</b><br>
  한 행이 측정 하나이고, 분할을 가르는 키를 전부 들고 있습니다
  (<code>inchikey_curated</code>, <code>ligand_cluster</code>, <code>scaffold_id</code>,
  <code>protein_id</code>, <code>protein_group</code>, <code>date_publication</code>).<br>
  원본 <code>bindingdb_kdki.tsv</code> 도 같이 넣었지만 <b>기준은 아닙니다.</b> 큐레이션
  키가 없기 때문입니다. BindingDB 가 저장한 <code>Ligand InChI Key</code> 는 분자의
  37.2 % 에서 입체층이 비어 있어서, 그 키로 묶으면 서로 다른 분자의 측정이 한 쌍에
  뭉칩니다. 그래서 식별은 <code>03</code> 이 SMILES 에서 다시 계산한 키로 합니다.
  원본을 넣는 이유는 <b>큐레이션이 무엇을 버렸는지 볼 수 있는 유일한 파일</b>이고,
  <code>chembl_id</code>, <code>target_name</code>, <code>uniprot_swissprot</code>,
  <code>organism</code> 같은 원본 열이 거기에만 있기 때문입니다.
</div>

<h2><span class="n">01</span>파일</h2>
<p class="lead">
  파일마다 한 줄 설명과 <b>실제 열 이름</b>입니다. 열은 파일에서 직접 읽었습니다.
</p>
{"".join(sections)}

<h2><span class="n">02</span>재현</h2>

<p class="lead"><b>먼저 받은 것이 온전한지 확인합니다.</b></p>
<pre>git clone https://github.com/Pseudo-Lab/abstain-dti
cd abstain-dti/track_curation/benchmark
rsync -a &lt;내려받은 폴더&gt;/data/ data/

python 13_verify_bundle.py --bundle &lt;내려받은 폴더&gt;</pre>
<p class="desc">
  <code>MANIFEST.tsv</code> 의 sha256 과 대조하고, 분할이 정말 큐레이션 표 위에 서 있는지
  네 가지를 더 봅니다 (L1-L4). 한 줄이라도 어긋나면 종료 코드가 0 이 아닙니다. Drive 를
  거치면서 파일이 잘리는 일이 있으므로 <b>학습 전에 이것부터 돌리십시오.</b>
</p>

<p class="lead"><b>같은 분할을 다시 만듭니다.</b></p>
<pre>python 08_make_splits.py --out-dir /tmp/repro
cmp /tmp/repro/splits_assignment.tsv data/all/splits_assignment.tsv</pre>
<p class="desc">
  <code>cmp</code> 가 조용하면 바이트 단위로 같습니다. 씨앗 42 와 내용 기반
  <code>query_id</code> 덕분입니다. <b>RDKit 과 MMseqs2 는 필요 없습니다.</b> 위 표에서
  "08 이 읽나" 가 <b>예</b> 인 파일만 있으면 됩니다.
</p>

<p class="lead"><b>자기 분할을 만듭니다.</b> 규칙은 그대로 두고 손잡이만 바꿉니다.</p>
<pre><span class="c"># 동결본을 덮어쓰지 않게 --out-dir 을 꼭 주십시오</span>
python 08_make_splits.py --seed 7 --out-dir data/all/splits_seed7
python 08_make_splits.py --train-fraction 0.6 --out-dir data/all/splits_60
python 08_make_splits.py --cutoff-year 2023 --out-dir data/all/splits_cut2023</pre>

<table>
<tr><th>손잡이</th><th>기본</th><th>무엇을 바꾸나</th></tr>
<tr><td class="f">--seed</td><td class="num">42</td>
    <td class="desc">그룹을 어느 칸에 넣을지. 분할 정의는 그대로입니다</td></tr>
<tr><td class="f">--train-fraction</td><td class="num">0.7</td>
    <td class="desc">train 비중. 나머지가 holdout 이고 cal 과 test 로 반 갈립니다</td></tr>
<tr><td class="f">--test-fraction-of-holdout</td><td class="num">0.5</td>
    <td class="desc">holdout 을 cal 과 test 로 가르는 비율</td></tr>
<tr><td class="f">--cutoff-year</td><td class="num">2025</td>
    <td class="desc"><code>temporal</code> 의 경계. 이 연도 이상이 holdout</td></tr>
</table>

<div class="warn">
  <b>분할을 새로 만들면 누출을 다시 재야 합니다.</b> 분할 이름이 cold 라고 해서 test 가
  train 과 정말 다르다는 보장은 없습니다. test 분자가 train 분자와 얼마나 닮았는지 재는
  방법이 저장소 <code>track_curation/benchmark/README.md</code> 에 있습니다 ("5c 를 08
  평면에 돌리는 법" 절입니다. 분할 표를 유사도 계산이 읽는 모양으로 편 다음 재는
  두 단계입니다).<br><br>
  <b><code>cold_both</code> 와 <code>cold_both_cluster</code> 는 <code>--train-fraction</code>
  을 제곱근으로 씁니다.</b> 두 축을 각각 가르기 때문입니다. train 은 0.70 이 되지만 holdout 은
  <code>(1 - 0.7**0.5)**2 = 0.027</code> 이고 한쪽만 걸치는 쌍은 <code>drop</code> 입니다.
  <code>temporal</code> 은 이 값을 아예 읽지 않습니다. 경계 연도가 크기를 정합니다.
</div>

<div class="warn">
  <b>주의: <code>measurement_type</code> 의 표기가 두 벌입니다.</b><br>
  <code>measurements.tsv</code> 와 <code>pairs.tsv</code> 는 BindingDB 표기를 그대로 받아
  <code>Kd</code> 와 <code>Ki</code> 로 적고, 쿼리 메타와 <code>pairs_08.tsv</code> 는
  <code>kd</code> 와 <code>ki</code> 로 적습니다. 두 표를 <b>이 열로 join 하면 오류 없이
  0 행이 나옵니다.</b> 맞출 때까지는 양쪽을 소문자로 내려서 비교하십시오.
</div>

<footer>
  출처: BindingDB 202610
  (<a href="https://www.bindingdb.org/rwd/bind/downloads/">다운로드</a>).
  <b>라이선스:</b> <code>curation_source</code> 가 <code>ChEMBL</code> 인 행은
  <b>CC BY-SA 3.0</b> 입니다 (측정의 66 %). 이 묶음은 <b>팀 내부 공유용</b>이고 공개
  재배포본이 아닙니다. 공개하려면 그 행을 걸러야 합니다
  (<code>06_split_license.py</code>).
  자세한 설명은 저장소의 <code>track_curation/benchmark/README.md</code> 와
  <code>docs/BENCHMARK_PIPELINE.md</code> 에 있습니다.
</footer>

</div>
</body>
</html>
"""


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--bundle", type=Path, default=HERE / "data" / "all" / "bundle")
    p.add_argument("--out", type=Path, default=HERE / "file_guide_shared.html",
                   help="저장소 안의 사본")
    args = p.parse_args()

    rows = read_manifest(args.bundle)
    page = build(args.bundle, rows)

    args.out.write_text(page, encoding="utf-8")
    print(f"{args.out.name}  {args.out.stat().st_size:,} B  (파일 {len(rows)} 개)")

    # 묶음 안에도 같이 둡니다. 받은 사람이 clone 전에 Drive 폴더만 열어도 읽게 합니다.
    in_bundle = args.bundle / args.out.name
    in_bundle.write_text(page, encoding="utf-8")
    print(f"{in_bundle}")


if __name__ == "__main__":
    main()
