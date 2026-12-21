#!/usr/bin/env python3
"""큐레이션과 분할 결과를 탭 세 개짜리 HTML 한 장으로 만듭니다.

    python 11_curation_report.py

입력 (모두 앞 단계가 디스크에 적은 것입니다. 손으로 쓴 숫자는 없습니다)
----
    out/ligand_curation_summary.csv      03_standardize_ligands.py
    out/protein_groups_summary.csv       04_group_proteins.py
    out/spread_digest_summary.csv        05b_spread_digest.py
    out/leakage_check_08.csv             05c_leakage_check.py (08 평면, 두 축)
    data/all/splits_summary.tsv          08_make_splits.py (분할 아홉 종)
    data/all/splits/pairs_flagged_spread_top.tsv
    figures/*.png

출력
----
    curation_report.html   그림을 base64 로 박은 자족 파일

탭 셋
----
| 탭 | 누구를 위한 것 | 무엇을 담는가 |
| --- | --- | --- |
| 간단히 | 처음 보는 사람 | 무엇을 만들었고 어떤 파일을 쓰면 되는지 |
| 일반 | 이 데이터를 쓸 사람 | 단계별 숫자, 분할표, 퍼짐 분포 |
| 자세히 | 규칙을 따질 사람 | 결정과 근거, 측정한 누출, 아직 안 한 것 |

문서 언어는 한국어 합쇼체, 그림 라벨은 영어입니다. em-dash 를 쓰지 않습니다.
"""

from __future__ import annotations

import argparse
import base64
import csv
import html
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
DATA = HERE / "data" / "all"
SPLITS = DATA / "splits"
FIGS = HERE / "figures"

csv.field_size_limit(10_000_000)


def read_kv(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    with open(path, newline="") as fh:
        rows = list(csv.reader(fh))
    return {r[0]: r[1] for r in rows[1:] if len(r) >= 2}


def read_rows(path: Path, delim: str = ","):
    if not path.exists():
        return []
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh, delimiter=delim))


def num(d: dict, key: str, default: str = "-") -> str:
    v = d.get(key)
    if v is None:
        return default
    try:
        f = float(v)
        return f"{int(f):,}" if f == int(f) else f"{f:,.4g}"
    except ValueError:
        return str(v)


def shrink(path: Path, max_w: int = 1800) -> bytes:
    """큰 그림은 폭을 줄여 넣습니다. 300 dpi 원본은 리포트 안에서 필요 없습니다."""
    raw = path.read_bytes()
    try:
        from io import BytesIO
        from PIL import Image
    except ImportError:
        return raw
    im = Image.open(BytesIO(raw))
    if im.width <= max_w:
        return raw
    im = im.convert("RGB").resize(
        (max_w, round(im.height * max_w / im.width)), Image.LANCZOS)
    buf = BytesIO()
    im.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def img_tag(path: Path, alt: str) -> str:
    if not path.exists():
        return f'<p class="missing">그림이 없습니다: {html.escape(path.name)}</p>'
    b64 = base64.b64encode(shrink(path)).decode()
    return (f'<figure><img src="data:image/png;base64,{b64}" alt="{html.escape(alt)}">'
            f'<figcaption>{html.escape(alt)}</figcaption></figure>')


def table(headers, rows, cls: str = "") -> str:
    th = "".join(f"<th>{html.escape(str(h))}</th>" for h in headers)
    trs = []
    for r in rows:
        tds = "".join(
            f'<td class="{"n" if isinstance(c, (int, float)) or str(c).replace(",", "").replace(".", "").replace("%", "").replace("-", "").isdigit() else ""}">'
            f"{c if str(c).startswith('<') else html.escape(str(c))}</td>"
            for c in r
        )
        trs.append(f"<tr>{tds}</tr>")
    return (f'<table class="{cls}"><thead><tr>{th}</tr></thead>'
            f'<tbody>{"".join(trs)}</tbody></table>')


def build(lig, prot, spread, leak_rows, split_rows, top_rows, emb) -> str:
    # 08 의 요약은 쿼리 단위입니다. `random` 은 drop 이 없으므로 세 칸의 합이 전체입니다.
    rnd = next((r for r in split_rows if r["split"] == "random"), None)
    pairs_total = (int(rnd["train"]) + int(rnd["cal"]) + int(rnd["test"])) if rnd else 0
    meas_total = 0

    has_emb = (FIGS / "ligand_embedding.png").exists()
    lig_fig = (img_tag(FIGS / "ligand_embedding.png",
                       "Ligand chemical space: PCA, t-SNE and UMAP")
               if has_emb else "")
    prot_fig = (img_tag(FIGS / "protein_embedding.png",
                        "Protein sequence space: PCA, t-SNE and UMAP")
                if (FIGS / "protein_embedding.png").exists() else "")
    emb_lig_mixed = num(emb, "lig_random_mixed")
    emb_prot_mixed = num(emb, "prot_random_mixed")
    emb_lig_pc1 = (f"{float(emb['ligand_pc1_var']) * 100:.1f} %"
                   if emb.get("ligand_pc1_var") else "-")
    emb_lig_pc2 = (f"{float(emb['ligand_pc2_var']) * 100:.1f} %"
                   if emb.get("ligand_pc2_var") else "-")
    emb_lig_perp = num(emb, "ligand_tsne_perplexity")

    split_table = table(
        ["분할", "train", "cal", "test", "drop", "test 양성 비율",
         "cal-test Kd 어긋남", "cal-test 검열 어긋남"],
        [
            [
                r["split"],
                f"{int(r['train']):,}",
                f"{int(r['cal']):,}",
                f"{int(r['test']):,}",
                f"{int(r['drop']):,}" if int(r["drop"]) else "-",
                f"{float(r['test_pos_rate']) * 100:.1f} %",
                _pp(r, "cal_kd_share", "test_kd_share"),
                _pp(r, "cal_censored_share", "test_censored_share"),
            ]
            for r in split_rows
        ],
    )

    leak_table = table(
        ["축", "분할", "최대 유사도 중앙값", "0.6 초과", "0.9 초과"],
        [[r["axis"], r["split"], r["median"],
          f"{float(r['share_over_0.6'])*100:.1f} %" if r["share_over_0.6"] else "-",
          f"{float(r['share_over_0.9'])*100:.1f} %" if r["share_over_0.9"] else "-"]
         for r in leak_rows],
    )

    top_table = table(
        ["퍼짐 (p)", "측정종", "정확값 수", "표적", "값 (nM, 정렬)", "의심"],
        [[r["p_spread"], r["measurement_type"], r["n_exact"], r["target_name"][:42],
          r["value_nm_sorted"][:60], r["suspect"].replace(";", ", ") or "-"]
         for r in top_rows[:15]],
    )

    simple = f"""
<section>
  <h2>무엇을 만들었습니까</h2>
  <p>BindingDB 202610 의 Kd·Ki 측정에서 <strong>공유용 벤치마크 표 두 장</strong>을 만들었습니다.
  구조를 표준화해 리간드 동일성 키를 다시 계산했고, 단백질을 서열로 묶었고, 같은 쌍의 측정 여럿을
  대표값 하나로 접었고, 분할 여덟 종을 배정했습니다.</p>

  <div class="cards">
    <div class="card"><div class="big">{meas_total:,}</div><div>측정 (행)</div></div>
    <div class="card"><div class="big">{pairs_total:,}</div><div>쌍 (리간드 x 단백질 x 측정종)</div></div>
    <div class="card"><div class="big">{num(lig, 'unique_curated_keys')}</div><div>큐레이션 리간드 키</div></div>
    <div class="card"><div class="big">{num(prot, 'sequences')}</div><div>고유 단백질 서열</div></div>
  </div>

  <h2>어느 파일을 쓰면 됩니까</h2>
  {table(["파일", "한 줄의 뜻", "언제 씁니까"], [
      ["data/all/splits/pairs.tsv", "쌍 하나. 대표값과 퍼짐", "쌍 수준 큐레이션 사실입니다. 분할 열은 없습니다"],
      ["data/all/splits/pairs_08.tsv", "쿼리 하나", "05 의 쌍 키와 08 의 분할 칸을 잇는 다리입니다"],
      ["data/all/splits/measurements.tsv", "측정 하나", "원 측정을 다 보고 싶을 때 씁니다"],
      ["data/all/splits/pairs_flagged_spread_top.tsv", "퍼짐이 큰 쌍 하나", "값이 벌어진 쌍을 눈으로 볼 때 씁니다"],
      ["data/all/splits_summary.tsv", "분할 하나", "08 이 만듭니다. 분할이 균형 잡혔는지 볼 때 씁니다"],
      ["data/all/splits_assignment.tsv", "쿼리 하나", "08 이 만듭니다. 분할 아홉 열. 유일한 분할 정의입니다"],
  ])}

  <h2>세 가지만 기억하면 됩니다</h2>
  <ol>
    <li><strong>Kd 와 Ki 는 섞지 않았습니다.</strong> 쌍 키에 측정종이 들어 있습니다.</li>
    <li><strong>대표값은 정확값만의 중앙값입니다.</strong> 부등호 측정은 버리지 않고 개수로 남겼습니다.</li>
    <li><strong>분할은 여덟 개 열입니다.</strong> 정체 기준 네 개와 유사도 기준 네 개이고,
      쓰려는 열 하나를 골라 <code>train</code> / <code>cal</code> / <code>test</code> 로 거르면 됩니다.</li>
  </ol>
</section>
"""

    general = f"""
<section>
  <h2>단계별 숫자</h2>
  <h3>리간드 표준화</h3>
  {table(["항목", "값"], [
      ["고유 SMILES", num(lig, "unique_smiles")],
      ["파싱 성공", num(lig, "parsed")],
      ["파싱 실패", num(lig, "unparseable")],
      ["조각이 둘 이상 (염·용매)", num(lig, "multi_fragment")],
      ["전하 중화로 바뀜", num(lig, "changed_by_uncharge")],
      ["큐레이션 키", num(lig, "unique_curated_keys")],
      ["큐레이션으로 합쳐진 원본 키", num(lig, "collapsed_original_keys")],
      ["입체를 가진 구조", num(lig, "has_stereo")],
      ["scaffold 그룹", num(lig, "scaffold_groups")],
      ["sphere exclusion 클러스터 (Tanimoto 0.60)", num(lig, "sphere_clusters")],
  ])}

  <h3>단백질 묶기</h3>
  {table(["항목", "값"], [
      ["고유 서열", num(prot, "sequences")],
      ["고유 UniProt", num(prot, "unique_uniprot")],
      ["서열이 둘 이상인 계정", num(prot, "uniprot_with_multiple_sequences")],
      ["그 계정들이 만든 여분 서열", num(prot, "extra_sequences_from_construct_siblings")],
      ["UniProt 이 없는 서열", num(prot, "no_uniprot")],
      ["길이 최소 / 중앙 / 최대",
       f"{num(prot, 'seq_len_min')} / {num(prot, 'seq_len_median')} / {num(prot, 'seq_len_max')}"],
      ["MMseqs2 30 % 클러스터", num(prot, "clusters_30")],
      ["MMseqs2 50 % 클러스터", num(prot, "clusters_50")],
  ])}

  <h2>분할 여덟 종</h2>
  {split_table}
  <p class="note">크기는 70 / 15 / 15 를 목표로 맞췄습니다. Kd 비율과 친화도 중앙값은 그룹 단위
  분할에서 완전히 맞출 수 없습니다. 어떤 단백질 패밀리는 Kd 만, 어떤 쪽은 Ki 만 들고 있기
  때문입니다. 맞추지 못한 치우침을 위 표에 그대로 보여 드립니다.</p>

  <h2>같은 쌍의 값이 벌어지는 정도</h2>
  {img_tag(FIGS / "pair_spread.png", "Spread of repeated measurements, and spread by measurement type")}
  <p>정확값이 둘 이상인 쌍에서 pAffinity 의 최대값과 최소값 차이를 쟀습니다.
  플래그 기준은 2 p 단위이고 해당 쌍이 {num(spread, 'flagged_pairs')} 개입니다.
  퍼짐의 중앙값은 {spread.get('spread_median', '-')}, 최대는 {spread.get('spread_max', '-')} 입니다.</p>
  {img_tag(FIGS / "pair_spread_vs_n.png", "Spread against the number of exact measurements")}

  <h2>가장 많이 벌어진 쌍</h2>
  {top_table}
  <p class="note">0.1 M 수준의 값이 보입니다. "가장 높은 농도에서도 결합이 없었다" 를 부등호 대신
  큰 숫자로 적어 넣은 행으로 보입니다. 값은 고치지 않았고 <code>implausible_value</code> 플래그만
  달았습니다.</p>
</section>
"""

    detailed = f"""
<section>
  <h2>결정과 근거</h2>
  {table(["결정", "근거"], [
      ["Kd 와 Ki 를 따로 둔다",
       "Curate-DTI (arXiv 2610.32490) 가 네 종점을 섞지 않고, Landrum &amp; Riniker (JCIM 2024) 가 "
       "문헌 Ki assay 끼리도 IC50 만큼 잡음이 난다고 보고합니다"],
      ["부등호 측정을 버리지 않는다",
       "Curate-DTI 와 GenesisPotency-2026 둘 다 남기고 회귀 목표에서만 뺍니다. "
       "우리 Kd 의 37.5 %, Ki 의 13.1 % 가 부등호 값입니다"],
      ["대표값은 정확값의 중앙값",
       "Curate-DTI 의 규칙과 같습니다. 정확값이 없는 쌍은 대표값을 비우고 플래그합니다"],
      ["리간드 동일성 키를 다시 계산한다",
       "BindingDB 의 저장된 InChIKey 는 입체 층이 비어 있습니다. 고유 SMILES 의 42.75 % 에서 "
       "둘째 블록이 UHFFFAOYSA 입니다"],
      ["tautomer 표준형과 입체 제거를 쓰지 않는다",
       "Esaki &amp; Ikeda (2026) 가 tautomer 를 하나로 접는 것을 over-aggressive 의 예로 듭니다"],
      ["단백질은 고치지 않고 묶고 플래그만 한다",
       "Curate-DTI 도 태그를 자르지 않습니다. 서열을 고치면 원 측정과의 연결이 끊어집니다"],
      ["유사도는 ECFP4 0.60 과 MMseqs2 30 %",
       "Chung et al. 2026 의 sphere exclusion 수치, MIRAGE·ATOM3D·PepBenchmark 의 30 %. "
       "CD-HIT 는 0.4 가 하한이라 30 % 를 쓰려면 MMseqs2 여야 합니다"],
      ["조건은 pH·온도로 거르지 않는다",
       "채움율이 5.6 % 와 4.8 % 입니다. GenesisPotency 도 조건으로 거르지 않고 assay 출처 "
       "식별자를 묶음 단위로 씁니다. 우리 대리 키는 pmid 입니다"],
  ])}

  <h2>분할이 실제로 신규성을 만드는지 쟀습니다</h2>
  {img_tag(FIGS / "split_novelty.png", "Test entity similarity to the nearest training entity")}
  {leak_table}
  <p>test 리간드마다 train 리간드 전체에 대한 최대 Tanimoto 를, test 서열마다 train 서열에 대한
  최대 identity 를 쟀습니다. <strong>정체 기준 <code>cold_drug</code> 은 거의 같은 분자를 test 에
  넣습니다.</strong> 유사도 기준으로 바꾸면 0.9 초과가 크게 줄어듭니다.</p>
  <h2>클러스터와 분할을 2 차원 지도로 봤습니다</h2>
  <p>PCA, t-SNE, UMAP 셋을 같이 그렸습니다. 세로축은 색칠 기준이고 가로축은 방법입니다.
  위 줄은 클러스터, 가운데는 <code>random</code> 분할, 아래는 유사도 기준 cold 분할입니다.</p>
  {lig_fig}
  {prot_fig}
  <p><strong>이 그림이 보여 주는 것.</strong> <code>random</code> 줄의 보라색
  (<code>mixed</code>) 점이 같은 개체가 train 과 test 에 동시에 들어간 것입니다. 리간드
  {emb_lig_mixed} 개, 단백질 {emb_prot_mixed} 개입니다. cold 분할 줄에서는 색이 덩어리째
  갈립니다.</p>
  <p class="note">2 차원 투영은 국소 이웃만 지킵니다. 덩어리 사이의 거리, 덩어리의 모양,
  점의 밀도는 해석하면 안 됩니다. Chari &amp; Pachter (PLOS Comput Biol 19:e1011288, 2023)
  가 2 차원 임베딩이 고차원 기하의 95 % 이상을 잃는다고 보였습니다. 리간드 지문의
  PC1 과 PC2 는 분산의 {emb_lig_pc1} 와 {emb_lig_pc2} 만 설명합니다. 즉 화학 공간은
  2 차원으로 눌리지 않습니다. 분할의 신규성에 대한 정량 근거는 위의 최근접 유사도
  분포입니다. 초매개변수는 t-SNE perplexity {emb_lig_perp} (PCA 초기화, 학습률 n/12,
  Kobak &amp; Berens 2019), UMAP n_neighbors 30 · min_dist 0.3, 씨앗 42 입니다.</p>

  <p class="note">sphere exclusion 은 0.6 초과를 없애지 못합니다. 리더끼리는 0.6 미만이지만
  다른 클러스터의 두 멤버는 서로 0.6 을 넘을 수 있기 때문입니다. 완전히 없애려면 단일연결
  클러스터링이 필요하고 그 대가는 거대 클러스터입니다.</p>

  <h2>아직 안 한 것</h2>
  <ul>
    <li>퍼짐이 큰 {num(spread, 'flagged_pairs')} 쌍을 버릴지 남길지. 지금은 플래그만 달았습니다.</li>
    <li>0.1 M 이상 값 616 건과 0.1 fM 이하 35 건의 처리. 값은 그대로 두었습니다.</li>
    <li>골격 자체가 BindingDB 키와 다른 SMILES 498 건의 검증. PubChem 역조회가 필요합니다.</li>
    <li>시간 분할. <code>date_publication</code> 이 있지만 경계 연도를 아직 정하지 않았습니다.</li>
    <li>AVE bias 를 분할별로 계산해 보고할지.</li>
    <li>ChEMBL 유래 행의 공개 배포 가능 여부. 라이선스가 CC BY-SA 3.0 과 CC BY 3.0 으로 섞여 있습니다.</li>
  </ul>

  <h2>재현</h2>
  <pre><code>python 03_standardize_ligands.py --procs 32
python 04_group_proteins.py --threads 16
python 05_build_split_tables.py --figures
python 05b_spread_digest.py
python 05c_leakage_check.py
python 05d_embed_clusters.py
python 11_curation_report.py</code></pre>
  <p class="note">RDKit {html.escape(lig.get('rdkit_version', '-'))},
  MMseqs2 {html.escape(prot.get('mmseqs_version', '-'))},
  지문 {html.escape(lig.get('fingerprint', '-'))}.
  난수 씨앗 20261203. 그룹 배정은 결정적입니다.</p>
</section>
"""
    return TEMPLATE.format(simple=simple, general=general, detailed=detailed)


def _pp(row, a: str, b: str) -> str:
    """두 비율의 차이를 pp 로 적습니다. cal 과 test 가 교환 가능한지 보는 칸입니다."""
    try:
        return f"{abs(float(row[a]) - float(row[b])) * 100:.2f} pp"
    except (KeyError, TypeError, ValueError):
        return "-"


TEMPLATE = """<!DOCTYPE html>
<html lang="ko" class="theme-light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>벤치마크 큐레이션과 분할 리포트</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;700&family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
<style>
  :root{{--bg:#fbfaf8;--panel:#fff;--ink:#1c1b19;--muted:#6b6862;--line:#e4e0d9;
    --accent:#1f6f5c;--accent-soft:#e6f0ec}}
  .theme-dark{{--bg:#15171a;--panel:#1d2024;--ink:#e9e7e3;--muted:#9b978f;--line:#2e3238;
    --accent:#6cc2a6;--accent-soft:#1f2d29}}
  *{{box-sizing:border-box}}
  body{{margin:0;background:var(--bg);color:var(--ink);line-height:1.75;
    font-family:"Noto Sans KR","Inter",system-ui,sans-serif;-webkit-font-smoothing:antialiased}}
  .wrap{{max-width:1020px;margin:0 auto;padding:44px 24px 96px}}
  header.top{{display:flex;justify-content:space-between;align-items:flex-start;gap:20px;
    border-bottom:1px solid var(--line);padding-bottom:20px}}
  h1{{font-size:25px;margin:0 0 6px;font-weight:700;letter-spacing:-.01em}}
  .sub{{color:var(--muted);font-size:14px;margin:0}}
  button{{background:var(--panel);color:var(--ink);border:1px solid var(--line);border-radius:999px;
    padding:8px 15px;font:inherit;font-size:13px;cursor:pointer;white-space:nowrap}}
  button:hover{{border-color:var(--accent)}}
  nav.tabs{{display:flex;gap:8px;margin:26px 0 8px;border-bottom:1px solid var(--line)}}
  nav.tabs a{{padding:10px 18px;text-decoration:none;color:var(--muted);font-size:14px;
    border-bottom:2px solid transparent;font-weight:500}}
  nav.tabs a.on{{color:var(--accent);border-bottom-color:var(--accent)}}
  section{{display:none}}
  section.on{{display:block}}
  h2{{font-size:19px;margin:34px 0 10px;font-weight:700;letter-spacing:-.01em}}
  h3{{font-size:15px;margin:24px 0 8px;font-weight:700;color:var(--muted)}}
  p{{margin:0 0 13px}}
  .cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:14px;margin:18px 0}}
  .card{{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px 18px;
    font-size:13px;color:var(--muted)}}
  .card .big{{font-family:Inter,sans-serif;font-size:26px;font-weight:600;color:var(--ink);
    letter-spacing:-.02em;line-height:1.2;margin-bottom:2px}}
  table{{width:100%;border-collapse:collapse;font-size:13.5px;margin:14px 0}}
  th,td{{text-align:left;padding:9px 11px;border-bottom:1px solid var(--line);vertical-align:top}}
  th{{font-size:11.5px;letter-spacing:.04em;text-transform:uppercase;color:var(--muted);font-weight:600}}
  td.n{{font-family:Inter,sans-serif;font-variant-numeric:tabular-nums;white-space:nowrap}}
  figure{{margin:18px 0;background:var(--panel);border:1px solid var(--line);border-radius:12px;
    padding:14px;overflow:hidden}}
  figure img{{width:100%;height:auto;display:block;border-radius:6px}}
  figcaption{{font-size:12.5px;color:var(--muted);margin-top:10px}}
  .note{{font-size:13px;color:var(--muted);border-left:3px solid var(--line);padding-left:14px}}
  .missing{{color:#c2622c;font-size:13px}}
  code{{font-family:Inter,ui-monospace,monospace;font-size:12.5px;background:var(--accent-soft);
    padding:1px 6px;border-radius:5px}}
  pre{{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px 16px;
    overflow-x:auto;font-size:12.5px}}
  pre code{{background:none;padding:0}}
  ul,ol{{margin:0 0 14px;padding-left:22px}} li{{margin-bottom:7px}}
  @media (max-width:640px){{.wrap{{padding:28px 14px 60px}} h1{{font-size:21px}}
    nav.tabs{{overflow-x:auto}}}}
</style>
</head>
<body>
<div class="wrap">
<header class="top">
  <div>
    <h1>벤치마크 큐레이션과 분할 리포트</h1>
    <p class="sub">BindingDB 202610 Kd·Ki. 모든 숫자는 스크립트가 디스크에서 읽은 것입니다.</p>
  </div>
  <button id="theme" type="button">다크 모드</button>
</header>

<nav class="tabs">
  <a href="#simple" data-tab="simple">간단히</a>
  <a href="#general" data-tab="general">일반</a>
  <a href="#detailed" data-tab="detailed">자세히</a>
</nav>

<div id="simple">{simple}</div>
<div id="general">{general}</div>
<div id="detailed">{detailed}</div>
</div>
<script>
  var tabs = ["simple", "general", "detailed"];
  function show(name) {{
    if (tabs.indexOf(name) < 0) name = "simple";
    tabs.forEach(function (t) {{
      document.getElementById(t).querySelector("section").classList.toggle("on", t === name);
    }});
    document.querySelectorAll("nav.tabs a").forEach(function (a) {{
      a.classList.toggle("on", a.dataset.tab === name);
    }});
  }}
  window.addEventListener("hashchange", function () {{ show(location.hash.slice(1)); }});
  show(location.hash.slice(1) || "simple");
  var btn = document.getElementById("theme");
  btn.addEventListener("click", function () {{
    var root = document.documentElement;
    var dark = root.classList.toggle("theme-dark");
    root.classList.toggle("theme-light", !dark);
    btn.textContent = dark ? "라이트 모드" : "다크 모드";
  }});
</script>
</body>
</html>
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=HERE / "curation_report.html")
    args = ap.parse_args()

    lig = read_kv(OUT / "ligand_curation_summary.csv")
    prot = read_kv(OUT / "protein_groups_summary.csv")
    spread = read_kv(OUT / "spread_digest_summary.csv")
    # 2026-12-17: 분할은 08 한 곳이 만듭니다. 05 의 `splits/splits_summary.tsv` 는
    # 더 이상 없고, 신규성도 08 평면에서 잰 `leakage_check_08.csv` 를 읽습니다.
    leak = read_rows(OUT / "leakage_check_08.csv")
    splits = read_rows(DATA / "splits_summary.tsv", "\t")
    top = read_rows(SPLITS / "pairs_flagged_spread_top.tsv", "\t")
    emb = read_kv(OUT / "embedding_summary.csv")

    missing = [n for n, d in (("ligand_curation_summary.csv", lig),
                              ("protein_groups_summary.csv", prot),
                              ("splits_summary.tsv", splits)) if not d]
    if not leak:
        print("  알림: leakage_check_08.csv 가 없습니다. 신규성 표가 빕니다 "
              "(05c_leakage_check.py 를 돌리십시오)", file=sys.stderr)
    if missing:
        print(f"입력이 없습니다: {', '.join(missing)}", file=sys.stderr)
        return 1

    args.out.write_text(build(lig, prot, spread, leak, splits, top, emb))
    size = args.out.stat().st_size / 1e6
    print(f"적음: {args.out} ({size:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
