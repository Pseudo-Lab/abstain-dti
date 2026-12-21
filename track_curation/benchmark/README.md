# benchmark: BindingDB Kd·Ki 추출

raw BindingDB 202610 에서 Kd 와 Ki 측정만 뽑아 한 행 = 한 측정인 표를 만듭니다.
DTI 벤치마크의 출발 데이터이고, 병합(같은 쌍 합치기)은 아직 하지 않았습니다.

작업 기록은 `.scratch/benchmark-dataset/` 의 맵과 티켓에 있습니다.

## 데이터셋의 기준은 큐레이션 측정 표입니다

`data/all/splits/measurements.tsv` 입니다. 한 행이 측정 하나이고, 분할을 가르는 키를 전부
들고 있습니다.

| 열 | 무엇 |
| --- | --- |
| `inchikey_curated` | 리간드 동일성. 03 이 SMILES 에서 다시 계산한 키 |
| `ligand_cluster`, `scaffold_id` | 리간드 유사도 묶음 (sphere 0.60, Bemis-Murcko) |
| `protein_id`, `protein_group` | 단백질 동일성과 유사도 묶음 (MMseqs2 30 % + UniProt union) |
| `measurement_type`, `value_nm`, `qualifier`, `p_value` | 측정값. 부등호를 따로 둡니다 |
| `date_publication` | `temporal` 분할의 축 |

**원본 `bindingdb_kdki.tsv` 는 기준이 아닙니다.** 큐레이션 키가 없기 때문입니다. BindingDB 가
저장한 `Ligand InChI Key` 는 분자의 37.2 % 에서 입체층이 비어 있어서, 그 키로 묶으면 서로 다른
분자의 측정이 한 쌍에 뭉칩니다. 2026-12-17 에 쌍 키를 `inchikey_curated` 로 바꾸면서
`query_id` 의 39.0 % 가 다시 발급되었습니다. 근거는 `docs/BENCHMARK_PIPELINE.md` 7 절입니다.

**쿼리와 분할이 정말 이 표 위에 서 있는지 확인합니다.** `13_verify_bundle.py` 가 검사 넷을
돕니다. 2026-12-20 실행에서 전부 통과했습니다.

| 검사 | 묻는 것 | 결과 |
| --- | --- | --- |
| L1 | 배정표의 `query_id` 집합이 쿼리 파일과 같은가 | 같습니다 (458,965) |
| L2 | 쿼리의 `inchikey_curated` 가 모두 큐레이션 표에 있는가 | 458,965 / 458,965 |
| L3 | (키, 측정 종류) 쌍이 모두 큐레이션 표에 있는가 | 458,965 / 458,965 |
| L4 | 분할 열이 코드가 아는 9 종인가 | 같습니다 |

> **주의: `measurement_type` 의 표기가 두 벌입니다.**
> `05_build_split_tables.py` 는 BindingDB 표기를 그대로 받아 `Kd` 와 `Ki` 로 적고,
> `07_make_queries.py` 와 `09b_view_08_for_05c.py` 는 `kd` 와 `ki` 로 적습니다. 큐레이션 표와
> 쿼리 메타를 **이 열로 join 하면 조용히 0 행이 나옵니다.** 맞출 때까지는 양쪽을 소문자로
> 내려서 비교하십시오. 2026-12-20 에 L3 검사가 이 어긋남을 처음 잡았습니다.

## 라이선스로 나눈 두 폴더

`BindingDB_All` 은 단일 라이선스가 아닙니다. BindingDB 는 집계 데이터베이스이고, 행마다 출처가
`curation_source` 열에 적혀 있습니다. BindingDB 가 직접 큐레이션한 행은 CC BY 3.0 이지만
**ChEMBL 에서 가져온 행은 CC BY-SA 3.0** 이고, SA 는 배포본에 같은 라이선스를 요구합니다.
이 저장소는 MIT 이므로 ChEMBL 행이 담긴 파일을 커밋하면 충돌합니다. **쓰는 것은 문제가 없고
싣는 것만 문제입니다.** 학습·평가·층화에는 722,720 건 전부를 씁니다.

그래서 `data/` 를 라이선스로 둘로 갈랐습니다.

| 폴더 | 들어가는 것 | ChEMBL 행 | git |
| --- | --- | --- | --- |
| `data/` | 데모 10 쌍 (`bindingdb_kdki_10*`) | **0** | 올립니다 |
| `data/all/` | `bindingdb_kdki*.tsv`, 본 쿼리 파일, **분할 배정표** | 파일마다 다름 | `.gitignore` |

`06_split_license.py` 가 `bindingdb_kdki.tsv` 를 세 갈래로 가릅니다. 숫자는 2026-11-27 에
직접 센 것입니다.

| 파일 | 측정 | 비중 | 라이선스 |
| --- | --- | --- | --- |
| `bindingdb_kdki_chembl.tsv` | 479,689 | 66.4 % | **CC BY-SA 3.0**. 공개 저장소에 올리지 않습니다 |
| `bindingdb_kdki_nochembl.tsv` | 243,031 | 33.6 % | CC BY 로 추정. 일부 미확인 (아래) |
| `bindingdb_kdki_bdbonly.tsv` | 208,626 | 28.9 % | CC BY 3.0 **확인됨**. 가장 안전합니다 |

`nochembl` 과 `chembl` 을 합치면 입력과 같고, `bdbonly` 는 `nochembl` 의 부분집합입니다.

### 평가 쿼리는 전체에서 만듭니다 (2026-11-27 변경)

처음에는 `nochembl` 에서만 만들었습니다. 그러면 올릴 수는 있지만 데이터의 26 % 만 쓰는
것입니다. **쓰는 것은 라이선스상 문제가 없고 싣는 것만 문제이므로**, 쿼리와 분할은
전체 `bindingdb_kdki.tsv` 에서 만들고 그 산출물을 `data/all/` 에 둡니다.

| | ChEMBL 제외 | **전체** |
| --- | --- | --- |
| 고유 쿼리 | 154,673 | **458,965** |
| 양성 비율 | 87.2 % | **78.5 %** |
| 고유 리간드 | 95,550 | **249,967** |
| 고유 단백질 | 2,421 | **6,181** |

리간드는 `inchikey_curated` 로 셉니다. 고유 SMILES 로 세면 95,652 와 250,465 입니다.
`out/queries_summary.csv` 와 `file_guide.html` 은 SMILES 쪽을 셉니다. 전체에서 498 개가
차이 나고, 그것은 서로 다른 SMILES 가 표준화 뒤 같은 키가 되는 경우입니다.

전체를 쓰면 단백질이 2.6 배, 쿼리가 3.0 배가 됩니다. 양성 편중도 87.2 % 에서 78.5 % 로
완화됩니다. ChEMBL 쪽에 음성이 상대적으로 많습니다.

2026-12-16 에 라벨 경계를 `aligned` 로 바꾸면서 다시 쟀습니다. 그 전 값은 쌍 136,733 / 양성
80.6 % 와 쌍 412,973 / 양성 69.2 % 였습니다. 두 열이 같은 방향으로 올랐으므로 ChEMBL 을
넣는 근거는 그대로입니다.

`nochembl` 쿼리 파일도 계속 만듭니다. **데모 10 쌍은 git 에 올라가므로 거기서만
뽑아야 합니다.**

### 분할 배정표가 git 에 없습니다

`data/all/splits_assignment.tsv` 는 전체 쌍에 대한 배정이라 ChEMBL 유래 `query_id` 를
담습니다. 그래서 `.gitignore` 입니다. clone 만으로는 받을 수 없습니다.

대신 **누가 돌려도 같은 표가 나옵니다.** 두 가지가 그것을 보장합니다.

1. `seed 42` 와 결정적인 union-find 묶기
2. `query_id` 가 **내용 해시**입니다 (`07_make_queries.py` 의 `query_id_of`).
   2026-11-27 까지는 소스 파일 안의 행 번호였습니다. 그러면 소스가 바뀔 때 같은 id 가
   다른 쌍을 가리켜, 전체본 배정표와 제외본 데모를 join 하면 조용히 엉뚱한 행이
   붙습니다. 지금은 `(inchikey_curated, 서열 해시)` 에서 id 를 만들므로 어느 파일에서
   뽑아도 같은 쌍은 같은 id 입니다. 2026-12-17 까지는 BindingDB 의 `ligand_inchikey` 를
   썼습니다. 그 키는 분자 37.2 % 에서 입체층이 없어 같은 분자를 두 쌍으로 갈라 놓았고,
   큐레이션 키로 바꾸면서 `query_id` 의 39.0 % 가 다시 발급되었습니다.

07 과 08 을 두 번 돌려 산출물이 바이트 단위로 같은 것을 확인했습니다 (2026-11-27).

받는 법은 셋입니다.

```bash
# 1. 직접 만듭니다 (compute node, 약 20 분)
python3 06_split_license.py && python3 07_make_queries.py && python3 08_make_splits.py

# 2. 이미 돌린 사람에게서 받습니다
rsync -a <호스트>:<경로>/track_curation/benchmark/data/all/ data/all/

# 3. Drive 묶음을 받습니다 (아래 "팀에 넘기는 묶음")
rsync -a <내려받은 폴더>/data/ data/
```

**남은 위험 두 가지.**

1. `nochembl` 243,031 건 중 CC BY 문구가 분명한 것은 208,626 건입니다
   (`US Patent` 181,282 + `Curated from the literature by BindingDB` 27,344). 나머지 34,405 건
   (`PDSP Ki`, `PubChem`, `WIPO`, `D3R`, `CSAR`, `Taylor Research Group`) 이 BindingDB 의
   "curated by BindingDB staff" 에 들어가는지 **확인하지 못했습니다.** 완전히 안전하게 가려면
   `07_make_queries.py --src data/all/bindingdb_kdki_bdbonly.tsv` 로 다시 만듭니다.
2. `track_agent/data/` 의 옛 데모 4 파일은 이미 커밋되어 있고 10 행 중 6 행이 ChEMBL 입니다.
   `data/bindingdb_kdki_10.*` 로 **교체하고 지워야 합니다.**

선택지 (a) 제외 / (b) 전체 수록 + CC BY-SA 표기 / (c) 포인터 데이터셋 비교는
`.scratch/condition-pipeline/issues/02-chembl-redistribution.md` 에 있고 아직 열린 티켓입니다.
`data/all/` 을 지우지 않고 무시만 하므로, 나중에 (b) 로 가려면 `.gitignore` 한 줄과 `LICENSE`
파일만 더하면 됩니다. 다만 567 MB 파일은 Git LFS 없이는 올라가지 않습니다.

## 단계

| 단계 | 스크립트 | 하는 일 | 출력 |
| --- | --- | --- | --- |
| 0 | (수동) | BindingDB 202610 내려받기 | `../../notebooks/yeji/TDC/data/bindingdb_202610/` |
| 1 | `01_bindingdb_columns.py` | 640 열의 채움율, qualifier 형식, 사슬 수 집계 | `out/bindingdb_colfill.csv` 등 |
| 1b | `01b_common_columns.py` | 열 1-52 의 이름과 예시 값 | `out/bindingdb_columns_1_52.csv` |
| 2 | `02_build_kdki.py` | Kd·Ki 측정만 뽑아 19 열 표로 | `data/all/bindingdb_kdki.tsv` |
| 6 | `06_split_license.py` | 라이선스로 세 갈래로 가름 | `data/all/bindingdb_kdki_{chembl,nochembl,bdbonly}.tsv` |
| 7 | `07_make_queries.py` | 쌍으로 묶고 라벨을 정해 평가 쿼리로 | `data/all/bindingdb_all_queries{,_meta}.*` |
| 7b | `07_make_queries.py --src ...nochembl.tsv --out-prefix bindingdb_nochembl_queries` | 데모 전용 ChEMBL 제외 쿼리 | `data/all/bindingdb_nochembl_queries{,_meta}.*` |
| 8 | `08_make_splits.py` | train/cal/test 분할 **9 종** 배정. 분할 정의는 여기 하나뿐입니다 | `data/all/splits_assignment.tsv`, `data/all/splits_summary.tsv` |
| 3 | `03_standardize_ligands.py` | 고유 SMILES 표준화, 큐레이션 InChIKey, 리간드 클러스터 | `data/all/ligands_curated.tsv`, `data/all/ligand_clusters.tsv` |
| 4 | `04_group_proteins.py` | 고유 서열 묶기, 플래그, MMseqs2 클러스터 30·50 % | `data/all/proteins_grouped.tsv`, `data/all/proteins.fasta` |
| 5 | `05_build_split_tables.py` | 쌍 병합 (정확값 중앙값), 퍼짐, 깃발, 클러스터 열. **분할은 만들지 않습니다** (2026-12-17) | `data/all/splits/` |
| 5b | `05b_spread_digest.py` | 퍼짐 큰 쌍을 한 줄로 접고 의심 유형을 붙임 | `data/all/splits/pairs_flagged_spread_top.tsv` |
| 5c | `05c_leakage_check.py` | 분할이 실제로 신규성을 만드는지 측정 | `out/leakage_check.csv`, `figures/split_novelty.png` |
| 5c-08 | `05c_leakage_check.py --pairs data/all/splits/pairs_08.tsv` | 같은 측정을 **08 쿼리 평면**에. 바구니가 읽는 것은 이쪽입니다 | `out/leakage_check_08.csv`, `out/novelty_per_entity_08.tsv` |
| 5d | `05d_embed_clusters.py` | 클러스터와 분할을 PCA·t-SNE·UMAP 2 차원 지도로 그림 | `figures/{ligand,protein}_embedding.png`, `data/all/splits/embedding_*.tsv` |
| 11 | `11_curation_report.py` | 탭 세 개짜리 큐레이션 리포트 | `curation_report.html` |
| 9 | `09_make_demo.py` | 데모용 10 쌍 | `data/bindingdb_kdki_10.jsonl`, `..._meta.tsv` |
| 9b | `09b_view_08_for_05c.py` | 배정표를 05c 가 읽는 쌍 표 모양으로 폄 | `data/all/splits/pairs_08.tsv` |
| 9c | `09c_make_agent_eval.py` | 에이전트 트랙이 쓸 평가 부분집합 | `data/agent_eval_*.jsonl` |
| 10 | `10_file_guide.py` | 이 폴더 안내서를 만듦. 숫자는 전부 디스크에서 셉니다 | `file_guide.html`, `out/license_split.csv`, `out/queries_summary.csv` |
| 12 | `12_make_bundle.py` | 팀에 넘길 묶음을 모으고 sha256 을 적음 | `data/all/bundle/` |
| 13 | `13_verify_bundle.py` | 묶음 해시 대조 + 계보 검사 L1-L4 | (화면 출력, 종료 코드) |
| 14 | `14_file_guide_shared.py` | 받는 사람용 안내서. 구조 → 파일 → 재현 | `file_guide_shared.html` (저장소와 묶음 양쪽) |

### 5c 를 08 평면에 돌리는 법

`05c_leakage_check.py` 는 `data/all/splits/pairs.tsv`, 곧 **05 의 쌍 평면**을 기본 입력으로
받습니다. 그런데 두 트랙이 평가하는 곳은 **08 의 쿼리 평면**이고, `track_ml-baselines` 의
분위수 바구니가 읽는 파일도 `out/novelty_per_entity_08.tsv` 입니다. 그래서 08 평면을
`pairs.tsv` 모양으로 바꾸는 단계가 하나 더 있습니다.

```bash
# 1. 08 평면을 pairs.tsv 모양으로. 열은 inchikey_curated, ligand_smiles, 분할 7 개입니다
python 09b_view_08_for_05c.py     --out data/all/splits/pairs_08.tsv

# 2. 그 view 를 재니다. 단백질 축은 건너뜁니다 (아래 참조)
python 05c_leakage_check.py --include-chirality     --pairs data/all/splits/pairs_08.tsv     --out out/leakage_check_08.csv     --per-entity out/novelty_per_entity_08.tsv     --ligand-splits random,cold_drug,cold_both,temporal,cold_drug_cluster,cold_scaffold     --protein-splits '' --sample 0 --train-sample 0 --procs 16
```

세 가지를 기억해야 합니다.

1. **`--include-chirality` 를 `features.py` 와 맞추십시오.** 이 축은 모델이 보는 시야를
   서술하는 것입니다. 한쪽만 입체를 보면 서술이 다른 모델 이야기가 됩니다.
   `track_ml-baselines/config/default.yaml` 의 `features.ligand.include_chirality` 가
   기준입니다.
2. **`--sample 0 --train-sample 0` 이어야 합니다.** 바구니 경계는 전수에서 나와야 하고,
   보정 때와 에이전트 때가 같은 기준 집합을 써야 합니다.
3. **단백질 축은 못 돕니다.** 쿼리 메타가 `uniprot_swissprot` 는 들고 있는데 `protein_id` 는
   없고, 05c 가 그것으로 `proteins.fasta` 헤더를 찾습니다. 그래서 `--protein-splits ''`
   입니다. 열린 티켓입니다.

**그 join 은 2026-12-20 에 저장소로 옮겼습니다.** `09b_view_08_for_05c.py` 입니다. 그 전까지
`.scratch/split-protocol/scripts/` 에 있어서 clone 한 사람에게는 이 단계가 비어 있었습니다.
위 명령의 경로도 그에 맞춰 고쳤습니다.

번호 3, 4, 5 는 2026-12-03 에 다시 채웠습니다. 옛 `03_make_inputs.py` (Kd·Ki 별 input·map 4 파일) 와
`04_make_demo_subset.py` 는 2026-11-27 에 지웠습니다. 라이선스 분리를 넣으면서 경로가
`kdki.tsv → 06 → 07` 로 짧아져 중간 4 파일 (578 MB) 이 필요 없어졌습니다. 옛 `05_make_queries.py`
는 입력을 바꿔 `07_make_queries.py` 가 되었습니다.

실행은 compute node 에서 합니다. 로그인 노드는 인터넷이 안 되고 9 GB 파일을 읽기에도 적절하지 않습니다.

```bash
cd track_curation/benchmark

# 2 와 6 은 무겁습니다 (9 GB 읽기, 567 MB 읽고 790 MB 쓰기)
srun -A rsc -p cpu-core -c 1 --mem=7500M -t 01:00:00 python3 02_build_kdki.py
srun -A rsc -p cpu-core -c 1 --mem=7500M -t 00:30:00 python3 06_split_license.py
srun -A rsc -p cpu-core -c 1 --mem=15000M -t 00:30:00 python3 07_make_queries.py

# 8 과 9 는 가볍습니다
python3 08_make_splits.py
python3 09_make_demo.py

# 3, 4, 5 는 큐레이션 경로입니다. env `abstain-dti` (RDKit 2026.03.6) 를 씁니다
sbatch -A rsc -p cpu-core -c 32 --mem=120G -t 06:00:00 --wrap \
  "conda run -n abstain-dti python 03_standardize_ligands.py --procs 32"   # 약 8 분
sbatch -A rsc -p cpu-core -c 16 --mem=64G -t 02:00:00 --wrap \
  "conda run -n abstain-dti python 04_group_proteins.py --threads 16"      # 약 3 분
sbatch -A rsc -p cpu-core -c 8 --mem=96G -t 03:00:00 --wrap \
  "conda run -n abstain-dti python 05_build_split_tables.py --figures"     # 약 8 분
sbatch -A rsc -p cpu-core -c 16 --mem=120G -t 03:00:00 --wrap \
  "conda run -n abstain-dti python 05d_embed_clusters.py"                  # 약 3 분
```

MMseqs2 는 공용 트리에 없어 따로 깔았습니다 (`mmseqs2` env, 20.ae60e, 2026-12-03).
UMAP 도 없어 `abstain-dti` env 에 더했습니다 (umap-learn 0.6.0, numba 0.68.1, pynndescent 0.8.0, 2026-12-05).
numpy 와 scikit-learn 은 그대로입니다.

```bash
mamba create -y -n mmseqs2 -c conda-forge -c bioconda mmseqs2
```

원본 내려받기는 `../../notebooks/yeji/TDC/README.md` 의 블록을 씁니다. zip SHA256 이 거기 적혀 있습니다.
팀 공유 폴더는 여기입니다.
https://drive.google.com/drive/folders/1kp38b-HcRTRytpTDcTtZ1FGaNokrXdni

## 원본

| 항목 | 값 |
| --- | --- |
| 파일 | `BindingDB_All.tsv` 9.0 GB, 640 열, 3,243,660 행 |
| 판본 | 202610 (2026-10-01 갱신) |
| 사양 | "Tab-Separated Value (TSV) Files from BindingDB", 2025-07-07 |
| 열 구성 | 공통 40 열 + 타겟 사슬 50 블록 x 12 열 |

## 고른 열 19 개

`col` 은 원본 `BindingDB_All.tsv` 의 열 번호입니다. `채움율` 은 Kd·Ki 측정 722,720 건 기준입니다.

### 핵심 (모델 입력과 라벨)

| col | 원본 이름 | 우리 이름 | 채움율 | 왜 |
| --- | --- | --- | --- | --- |
| 2 | Ligand SMILES | `ligand_smiles` | 100 % | 약물 입력 |
| 4 | Ligand InChI Key | `ligand_inchikey` | 100 % | 약물 동일성 키 |
| 41 | BindingDB Target Chain Sequence 1 | `target_sequence` | 100 % | 단백질 입력 |
| 9, 11 | Ki (nM), Kd (nM) | `measurement_type`, `value_nm`, `qualifier` | 100 % | 라벨. 아래 "세 가지 변환" 참고 |
| 1 | BindingDB Reactant_set_id | `reactant_set_id` | 100 % | 원본 행 추적용 |

### 묶기와 거르기

| col | 원본 이름 | 우리 이름 | 채움율 | 왜 |
| --- | --- | --- | --- | --- |
| 45 | UniProt (SwissProt) Primary ID of Target Chain 1 | `uniprot_swissprot` | 98.04 % | cold-target 분할용 단백질 묶기 |
| 8 | Target Source Organism | `organism` | 99.10 % | 사람만 남길지 고를 때 |
| 17 | Curation/DataSource | `curation_source` | 100 % | **라이선스 구분**. 아래 경고 참고 |
| 7 | Target Name | `target_name` | 100 % | `[1-298]` 같은 construct 표기가 여기 있습니다 |

### 출처와 시간

| col | 원본 이름 | 우리 이름 | 채움율 | 왜 |
| --- | --- | --- | --- | --- |
| 20 | PMID | `pmid` | 72.86 % | 같은 논문에서 온 측정 묶기 |
| 18 | Article DOI | `article_doi` | 67.39 % | PMID 가 없을 때 |
| 24 | Date of publication | `date_publication` | 100 % | 시간 분할. 논문·특허 날짜 |
| 25 | Date in BindingDB | `date_in_bindingdb` | 100 % | 큐레이션 날짜. 보조 |

### 측정 조건과 교차 참조

| col | 원본 이름 | 우리 이름 | 채움율 | 왜 |
| --- | --- | --- | --- | --- |
| 15, 16 | pH, Temp (C) | `ph`, `temp_c` | 5.61 %, 4.82 % | 같은 쌍의 값이 다를 때 설명 |
| 32 | PubChem CID | `pubchem_cid` | 98.50 % | TDC 3종의 `ID1` 과 잇는 길 |
| 35 | ChEMBL ID of Ligand | `chembl_id` | 50.63 % | ChEMBL, Papyrus 와 잇는 길 |

## 세 가지 변환

원본을 그대로 베끼지 않고 세 가지를 바꿨습니다.

**1. 한 행 = 한 측정.** 원본은 한 행에 Kd 와 Ki 가 같이 있을 수 있습니다 (70 행). 그런 행은 측정 두 개로
나누고 나머지 열은 똑같이 복사합니다. `reactant_set_id` 가 같으므로 원래 한 행이었다는 것은 되찾을 수 있습니다.

```
원본 1 행:  reactant_set_id 25136   Ki = 14000   Kd = 13000
우리 2 행:  25136  Kd  13000
            25136  Ki  14000
```

**2. 부등호를 따로 뗐습니다.** 원본 `">1000"` 은 `qualifier=">"` 와 `value_nm=1000` 이 됩니다.
측정의 **17.43 %** 가 부등호 값이고, 이것은 TDC 3종에는 아예 없는 정보입니다 (TDC 는 그런 행을 지웠습니다).
검열값(right-censored)을 다루려면 raw 가 필요한 이유입니다.

| | 값만 | `>` | `<` |
| --- | --- | --- | --- |
| Kd | 80,303 | 40,029 | 8,049 |
| Ki | 516,479 | 59,814 | 18,046 |

`>=` 와 `<=` 는 0 건입니다. 사양 PDF 는 `">X"` 만 문서화하지만 `<` 도 26,095 건 실재합니다.

**3. 다중 사슬 행을 뺐습니다.** 사슬이 2개 이상인 타겟은 복합체인데, 리간드가 어느 사슬에 붙는지 파일에
적혀 있지 않습니다. 한 측정에 서열 하나를 짝지을 수 없어 제외했습니다.

## 결과

| 항목 | 값 |
| --- | --- |
| Kd 또는 Ki 가 있는 원본 행 | 755,162 |
| 다중 사슬이라 뺀 행 | -32,512 (4.3 %) |
| 남은 단일 사슬 행 | 722,650 |
| **기록한 측정** | **722,720** (Kd 128,381 / Ki 594,339) |
| 부등호 값 | 125,938 (17.43 %) |
| 고유 약물 (InChIKey) | 259,570 |
| 고유 단백질 (서열) | 6,628 |
| 고유 쌍 | 523,790 |
| 파일 | `data/all/bindingdb_kdki.tsv` 567 MB |

측정 722,720 건이 고유 쌍 523,790 개에 들어 있으므로, 같은 쌍에 값이 여럿인 경우가 있습니다.
합치는 규칙은 아직 정하지 않았습니다.

## 평가 쿼리 파일 (단계 7)

`bindingdb_kdki_nochembl.tsv` 의 측정 243,031 건을 **(리간드, 서열) 쌍**으로 묶고 쌍마다 라벨을
하나로 정합니다. 키는 `inchikey_curated` 와 서열 해시입니다.

2026-12-17 실측입니다. 두 가지가 바뀌어서 이 표가 전과 다릅니다. 라벨 경계가 `centered`
(316.2 - 3,162.3 nM) 에서 `aligned` (1,000 - 10,000 nM) 로 바뀌었고, 쌍 키가 BindingDB 의
`ligand_inchikey` 에서 `inchikey_curated` 로 바뀌었습니다.

| 걸러낸 것 | 측정·쌍 수 |
| --- | --- |
| 읽은 측정 (Kd 38,516 / Ki 204,515) | 243,031 |
| 회색 구간 1,000 - 10,000 nM 이라 제외 | -23,681 |
| 부등호가 경계를 가르지 못해 제외 | -9,545 |
| `inchikey_curated` 가 비어 제외 | -828 |
| 값이 0 이하 | -12 |
| 라벨이 갈려 버린 쌍 | -1,040 |
| **라벨이 정해진 고유 쌍** | **154,673** (양성 134,946 / 음성 19,727) |

`inchikey_curated` 가 비는 측정은 SMILES 가 CXSMILES 확장이라 03 이 표준화하지 못한
리간드입니다. **BindingDB 의 키로 되돌아가지 않고 버립니다.** 한 id 공간에 두 키가 섞이면
고치려던 결함이 그대로 돌아옵니다.

| 파일 | 행 | 크기 | 열 |
| --- | --- | --- | --- |
| `data/all/bindingdb_nochembl_queries.jsonl` | 154,673 | 111 MB | `query_id`, `smiles`, `sequence`, `truth` |
| `data/all/bindingdb_nochembl_queries_meta.tsv` | 154,673 | 25 MB | `query_id` + 메타데이터 14 열 |

열이 네 개뿐인 이유는 `common/schema.py` 의 `Query` 가 그 네 개만 받기 때문입니다. 열을 더 넣으면
`Query(**json.loads(line))` 이 터집니다. 메타데이터는 반드시 별 파일로 갑니다.

아래는 2026-12-20 에 파일에서 직접 센 값입니다.

| 항목 | 값 |
| --- | --- |
| 쌍 | 154,673 |
| 고유 리간드 (SMILES) | 95,652 |
| 고유 단백질 (서열) | 2,421 |
| **양성** | **134,946 (87.2 %)** |
| 음성 | 19,727 |

> **경고: 양성이 87.2 % 입니다.**
> 항상 "binds" 라고 답하는 baseline 이 risk 0.13 을 얻습니다. risk-coverage 와 AURC 를 읽을 때
> 이 선을 같이 그어야 합니다. 결과표에 balanced accuracy 와 양성 비율을 함께 적으십시오.
> 2026-11-27 현재 이 분포를 손대지 않기로 했습니다. BindingDB 의 자연스러운 분포이기 때문입니다.
> **이것은 ChEMBL 제외분 수치입니다.** 두 트랙이 쓰는 전체본은 양성 78.5 % 이고 baseline risk
> 가 0.21 입니다. 제외분 쪽에 음성이 상대적으로 적습니다.

## 분할 배정 (단계 8)

분할 **9 종**을 **파일 한 장**에 적습니다. 분할마다 train·cal·test 파일을 따로 쓰면 27 개 파일이
되고 같은 서열이 27 번 중복됩니다.

| 파일 | 행 | 크기 | 열 |
| --- | --- | --- | --- |
| `data/all/splits_assignment.tsv` | 458,965 | 28 MB | `query_id` + `random`, `cold_drug`, `cold_target`, `cold_both`, `temporal`, `cold_drug_cluster`, `cold_scaffold`, `cold_target_cluster`, `cold_both_cluster` |
| `data/all/splits_summary.tsv` | 9 | 1.3 KB | 분할별 크기, 양성 비율, Kd 비율, 검열 비율 |

**열 순서에 기대지 마십시오.** 새 분할은 뒤에 붙입니다. ML 트랙의 `common_io.py` 는 `query_id`
가 아닌 열을 전부 분할로 읽으므로 열이 늘어도 고칠 것이 없습니다.

값은 `train`, `cal`, `test`, `drop` 넷입니다. `drop` 은 그 분할에서 쓸 수 없는 쌍입니다.

비율은 train 0.70 / cal 0.15 / test 0.15 입니다 (2026-12-17 재생성). 아래 수는 2026-12-20 에
`splits_summary.tsv` 에서 그대로 옮긴 것입니다.

| 분할 | train | cal | test | drop | test 양성 | test 단백질 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `random` | 321,275 | 68,845 | 68,845 | 0 | 78.5 % | 3,396 |
| `cold_drug` | 321,276 | 68,844 | 68,845 | 0 | 79.0 % | 3,120 |
| `cold_target` | 321,283 | 68,841 | 68,841 | 0 | 79.7 % | 1,499 |
| `cold_both` | 316,245 | 6,542 | 6,543 | **129,635** | 79.3 % | **417** |
| `temporal` | 432,952 | 7,059 | 7,060 | 11,894 | **84.1 %** | **196** |
| `cold_drug_cluster` | 321,248 | 68,838 | 68,839 | 40 | 78.6 % | 3,278 |
| `cold_scaffold` | 321,276 | 68,844 | 68,845 | 0 | 80.6 % | 2,925 |
| `cold_target_cluster` | 338,017 | 60,474 | 60,474 | 0 | 81.6 % | 975 |
| `cold_both_cluster` | 329,913 | 5,159 | 5,160 | **118,733** | 76.3 % | 456 |

`cold_both` 와 `cold_both_cluster` 가 쌍을 크게 버리는 것은 리간드와 단백질 중 한쪽만 train
쪽인 쌍을 어느 편에도 둘 수 없기 때문입니다. `temporal` 의 drop 11,894 는
`date_publication` 에서 연도를 읽지 못한 쿼리입니다. `cold_drug_cluster` 의 40 건은 SMILES 가
CXSMILES 확장이라 `inchikey_curated` 가 비어 03 의 클러스터 표에서 찾을 수 없는 쿼리입니다.
**2026-12-17 쌍 키 교체 전에는 이 수가 1,451 이었습니다.** 큐레이션 키로 바꾸면서 클러스터
표와 쿼리가 같은 키 공간에 들어와 거의 사라졌습니다.

**`cold_both` 의 cal 과 test 는 각각 전체의 1.4 % 뿐입니다.** 두 축을 모두 가르므로 holdout 이
`(1 - 0.7**0.5)**2` 로 줄어듭니다. test 단백질이 417 종이라 단백질 축의 유효 표본은 그 숫자이지
쌍 6,543 개가 아닙니다. **이 분할의 수치는 신뢰구간을 같이 적어야 합니다.** `temporal` 은 더
얇아서 196 종입니다.

**temporal 의 양성 비율만 5.7 pp 어긋납니다** (train 78.4 % 대 test 84.1 %). 나머지 여덟은
76 ~ 82 % 입니다. temporal 에서 coverage 가 깨지면 신규성 탓인지 라벨 분포 탓인지 이
표만으로는 가릴 수 없습니다. 분할마다 기준선을 따로 그어야 합니다.

스크립트가 **누수 점검을 직접 합니다.** cold 분할의 train 과 test 가 키를 공유하면 종료 코드가
0 이 아닙니다. 검사는 17 개이고 (`cold_drug`, `cold_target` 각 1, `cold_both` 2,
`cold_drug_cluster`, `cold_scaffold`, `cold_target_cluster` 각 3, `cold_both_cluster` 4)
2026-12-20 재실행에서 **전부 공유 0** 입니다. ML 트랙의 `src/splits.py` 가 독립적으로 한 번
더 봅니다.

**유사도 분할의 묶음은 클러스터 id 만으로 하지 않습니다.** 같은 분자가 양쪽에 설 수 있기
때문입니다. BindingDB 의 같은 InChIKey 가 SMILES 두 개를 들고 있고 그 둘이 표준화 뒤 다른
`inchikey_curated` 가 되면 scaffold 도 sphere 도 갈라집니다. 이 쿼리 세트에서 scaffold 는
리간드 그룹 1,802 개 (쿼리 8,340 건), sphere 는 43 개 (쿼리 189 건) 가 그렇습니다. 그래서
`ligand_groups()` 의 연결 요소에 InChIKey·SMILES·클러스터 id **세 노드를 모두** 넣습니다.

리간드는 **InChIKey 와 SMILES 를 둘 다** 보고 묶습니다. BindingDB 에 같은 SMILES 가 InChIKey
두 개를 들고 있는 행이 2 건 있어서, InChIKey 만으로 묶으면 같은 분자가 train 과 test 에 함께
들어갑니다. 2026-11-27 에 ML 트랙 점검이 이것을 잡았습니다. 연결 요소로 묶으면 그룹이
84,716 에서 84,705 로 줄고 누수가 사라집니다.

읽는 법입니다.

```python
import json, pandas as pd

q = pd.DataFrame(json.loads(l) for l in open("data/all/bindingdb_all_queries.jsonl"))
a = pd.read_csv("data/all/splits_assignment.tsv", sep="\t")
df = q.merge(a, on="query_id", validate="one_to_one")

train = df[df.cold_target == "train"]
cal   = df[df.cold_target == "cal"]
test  = df[df.cold_target == "test"]
```

## 팀에 넘기는 묶음 (단계 12-13)

`12_make_bundle.py` 가 저장소의 폴더 구조를 **그대로** 흉내 낸 폴더를 만듭니다. 받은 사람이
`data/` 를 자기 `track_curation/benchmark/data/` 위에 덮으면 경로를 하나도 고치지 않고 코드가
돕니다. 복사가 아니라 하드링크라 공간을 쓰지 않습니다.

```bash
sbatch -A rsc -p cpu-core -c 1 --mem=8G -t 01:00:00 --wrap \
  'python 12_make_bundle.py && python 14_file_guide_shared.py'
```

2026-12-20 실행 결과는 파일 11 개, 합계 1,846 MB 입니다. **차례가 파이프라인 순서입니다.**

| 단계 | 파일 | 크기 | 줄 | `08` 이 읽나 |
| --- | --- | ---: | ---: | --- |
| 0 원본 | `bindingdb_kdki.tsv` | 541 MB | 722,720 | 아니오 |
| 1 동일성 | `ligands_curated.tsv` | 196 MB | 280,017 | **예** |
| 1 동일성 | `ligand_clusters.tsv` | 45 MB | 277,696 | **예** |
| 1 동일성 | `proteins_grouped.tsv` | 1 MB | 6,628 | **예** |
| 1 동일성 | `proteins.fasta` | 4 MB | 74,263 | **예** |
| 2 기준 | `splits/measurements.tsv` | 577 MB | 719,872 | 아니오 |
| 3 라벨 | `bindingdb_all_queries.jsonl` | 300 MB | 458,965 | **예** |
| 3 라벨 | `bindingdb_all_queries_meta.tsv` | 76 MB | 458,965 | **예** |
| 4 분할 | `splits_assignment.tsv` | 28 MB | 458,965 | 아니오 |
| 4 분할 | `splits_summary.tsv` | 1.3 KB | 9 | 아니오 |
| 4 분할 | `splits/pairs_08.tsv` | 78 MB | 458,965 | 아니오 |

**`08` 을 다시 돌리는 데 필요한 것은 여섯 개뿐이고 RDKit 과 MMseqs2 는 필요 없습니다.**
`--with-pairs` 로 쌍 수준 `pairs.tsv` (480 MB) 를 더 넣습니다. 그 표는 대표값이 정확값만의
중앙값이라 **이미 병합 규칙을 적용했으므로** 기본에서는 뺍니다.

**원본 `bindingdb_kdki.tsv` 는 기준이 아니지만 같이 넣습니다** (2026-12-20 에 기본으로
바꿨습니다). 큐레이션 키가 없어 식별에는 못 쓰지만, **큐레이션이 무엇을 버렸는지 볼 수 있는
유일한 파일**이고 `reactant_set_id`, `ligand_inchikey`, `pubchem_cid`, `chembl_id`,
`target_name`, `uniprot_swissprot`, `organism`, `article_doi`, `date_in_bindingdb` 아홉 열이
거기에만 있습니다. `measurements.tsv` 는 그 열들 대신 동일성과 묶음을 답니다. 둘은 겹치는
것이 아니라 **서로 보완합니다.**

### 받는 사람용 안내서

`14_file_guide_shared.py` 가 `file_guide_shared.html` 을 만듭니다. 저장소 안과 **묶음 안**
두 군데에 씁니다. 받은 사람이 clone 하기 전에 Drive 폴더만 열어도 읽을 수 있어야 하기
때문입니다. 차례는 **00 구조 → 01 파일 → 02 재현** 이고, 줄 수는 `MANIFEST.tsv` 에서 열
이름은 파일 머리글에서 그때 읽으므로 손으로 적은 숫자가 없습니다.

`10_file_guide.py` 와 구분하십시오. 그쪽은 **저장소 작업자**용이고 폴더 전체를, 이쪽은
**묶음을 받은 사람**용이고 묶음에 든 파일만 설명합니다.

받은 쪽에서 할 일입니다.

```bash
# 해시와 계보를 확인합니다
python 13_verify_bundle.py --bundle <내려받은 폴더>

# 동결한 분할을 다시 만들어 바이트 단위로 대조합니다
python 08_make_splits.py --out-dir /tmp/repro
cmp /tmp/repro/splits_assignment.tsv data/all/splits_assignment.tsv
```

2026-12-20 에 이 재현을 실제로 돌렸습니다 (SLURM 8696772, 70 초). 배정표가 **바이트 단위로
같고** 누수 검사 17 개가 전부 공유 0 입니다.

### 자기 분할 만들기

규칙은 그대로 두고 손잡이만 바꿉니다. **동결본을 덮어쓰지 않게 `--out-dir` 을 주십시오.**

```bash
python 08_make_splits.py --seed 7 --out-dir data/all/splits_seed7
python 08_make_splits.py --train-fraction 0.6 --out-dir data/all/splits_60
python 08_make_splits.py --cutoff-year 2023 --out-dir data/all/splits_cut2023
```

| 손잡이 | 기본 | 무엇을 바꾸나 |
| --- | --- | --- |
| `--seed` | 42 | 그룹을 어느 칸에 넣을지. 분할 정의는 그대로입니다 |
| `--train-fraction` | 0.7 | train 비중. 나머지가 holdout 이고 cal 과 test 로 반 갈립니다 |
| `--test-fraction-of-holdout` | 0.5 | holdout 을 cal 과 test 로 가르는 비율 |
| `--cutoff-year` | 2025 | `temporal` 의 경계. 이 연도 이상이 holdout |

**`cold_both` 와 `cold_both_cluster` 는 `--train-fraction` 을 제곱근으로 씁니다.** 두 축을 각각
가르기 때문입니다. `temporal` 은 이 값을 아예 읽지 않습니다. 경계 연도가 크기를 정합니다.

**분할을 새로 만들면 누출을 다시 재야 합니다.** 분할 이름이 cold 라고 해서 test 가 train 과
다르다는 보장이 없습니다. 재는 법은 위 "5c 를 08 평면에 돌리는 법" 절에 있습니다.

## 데모용 10 쌍 (단계 9)

조건 B, C, D 를 처음 돌려 볼 때 쓰는 파일입니다. **git 에 올라가는 데이터는 이 두 파일과
분할 배정표뿐입니다.**

| 파일 | 행 | 내용 |
| --- | --- | --- |
| `data/bindingdb_kdki_10.jsonl` | 10 | 형식이 본파일과 **똑같습니다** |
| `data/bindingdb_kdki_10_meta.tsv` | 10 | 메타데이터 13 열 + 분할 배정 5 열 |

형식을 본파일과 같게 맞춘 이유는, 지운 `04_make_demo_subset.py` 의 데모가
`id, smiles, protein_sequence, kd_nm` 이었고 본실행은 `query_id, smiles, sequence, truth` 여서
데모로 짠 코드가 본실행에서 안 돌아갔기 때문입니다.

고르는 규칙 넷입니다. 결정적이라 같은 입력이면 항상 같은 10 행이 나옵니다.

1. **라벨 반반** (양성 5, 음성 5). 전체는 양성 80.6 % 이지만 데모에서 음성을 못 보면 채점 코드를
   시험할 수 없습니다. **그러므로 데모의 라벨 비율은 벤치마크의 분포가 아닙니다.**
2. **약물도 단백질도 겹치지 않습니다.** 10 행 = 리간드 10 종 x 단백질 10 종.
3. **부등호 없는 측정만** (`label_source == "exact"`).
4. **Kd 와 Ki 를 섞고, 파일 전체에 고르게 퍼진 위치에서 뽑습니다.** `queries.jsonl` 은 Kd 가 앞
   Ki 가 뒤에 모여 있어 한 줄로 훑으면 데모가 전부 Kd 가 됩니다. 처음 만들었을 때 실제로
   10 행 모두 Kd 였습니다. 또 BindingDB 는 같은 논문의 측정이 붙어 있어 앞에서 자르면 한 논문의
   단백질 변이체만 나옵니다.

현재 10 행은 Kd 6, Ki 4 이고 타겟은 kinase, chitinase, 핵수용체, phosphatase, HIV protease,
cathepsin, guanylate cyclase, 응고인자로 갈립니다. ChEMBL 행은 0 입니다.

## 큐레이션 경로 (단계 3-5, 2026-12-03 추가)

예진님의 구조 큐레이션 워크플로 9 단계와 Esaki & Ikeda (2026) 의 체크리스트를 우리 데이터에
적용한 경로입니다. 기존 단계 (2 -> 6 -> 7 -> 8) 는 그대로 두고 옆에 붙습니다.

### 리간드 (단계 3)

고유 SMILES 280,017 개를 파싱하고 (실패 862), `Cleanup` -> `FragmentParent` -> `Uncharger` 를
거쳐 큐레이션 InChIKey 를 다시 계산합니다. **tautomer 표준형과 입체 제거는 하지 않습니다.**
논문이 그것을 over-aggressive normalization 의 예로 들었기 때문입니다.

| 항목 | 값 |
| --- | --- |
| 고유 SMILES | 280,017 |
| 파싱 성공 | 279,155 |
| 조각이 둘 이상 (염·용매) | 242 |
| 전하 중화로 바뀜 | 2,853 |
| 큐레이션 키 | 277,696 |
| 큐레이션으로 합쳐진 원본 키 | 296 |
| 입체를 가진 구조 | 130,331 |
| scaffold 그룹 | 104,661 (최대 5,320) |
| sphere exclusion 클러스터 (Tanimoto 0.60) | 61,062 (최대 317, 단독 20,338) |

**BindingDB 의 `ligand_inchikey` 는 입체 층이 비어 있습니다.** 고유 SMILES 의 42.75 % 에서
둘째 블록이 `UHFFFAOYSA` (입체·동위원소 없음) 이고, 같은 행의 SMILES 는 입체를 들고 있습니다.
0.18 % (498 건) 는 첫 블록까지 달라 SMILES 와 키가 아예 다른 구조를 가리킵니다.
그래서 단계 5 의 동일성 키는 BindingDB 키가 아니라 **큐레이션 키**입니다. 자세한 것은
`.scratch/benchmark-curation/research/03-bindingdb-key-stereo-finding.md` 에 있습니다.

### 단백질 (단계 4)

서열을 고치지 않고 묶고 플래그만 답니다.

| 항목 | 값 |
| --- | --- |
| 고유 서열 | 6,628 |
| 고유 UniProt | 5,583 |
| 서열이 둘 이상인 계정 | 199 (여분 서열 562) |
| UniProt 이 없는 서열 | 490 |
| 길이 최소 / 중앙 / 최대 | 7 / 444 / 34,350 |
| MMseqs2 30 % 클러스터 | 3,502 (단독 2,544, 최대 87) |
| MMseqs2 50 % 클러스터 | 4,190 (단독 3,209, 최대 65) |

30 % 로 묶으면 6,628 서열이 3,502 그룹이 됩니다. 즉 **서열 정체 기준 `cold_target` 은 같은
패밀리를 train 과 test 양쪽에 두고 있었습니다.**

### 쌍과 분할 (단계 5)

쌍은 (큐레이션 InChIKey, 서열, 측정종) 입니다. **Kd 와 Ki 를 섞지 않습니다.**
대표값은 **정확값만의 중앙값**이고, 부등호 행은 버리지 않고 개수를 세어 열로 남깁니다.
`data/all/splits/README.md` 에 열 설명이 있습니다.

| 항목 | 값 |
| --- | --- |
| 쌍 | 557,177 |
| 표에 들어간 측정 | 719,872 (큐레이션 키가 없는 2,784 건과 열이 빈 64 건 제외) |
| 정확값이 둘 이상인 쌍 | 71,194 |
| 퍼짐이 2 p 단위를 넘는 쌍 | 5,159 (중앙값 2.85, 최대 11.0) |
| 그 중 단위 착오 의심 (퍼짐 5.5-6.5) | 438 |
| 0.1 M 이상 값 | 측정 616 건 (부등호 없는 것 360 건) |

분할은 여덟 열이고 크기를 70 / 15 / 15 로 맞췄습니다. Kd 비율과 친화도 중앙값은 그룹 단위
분할에서 완전히 맞출 수 없어 `splits_summary.tsv` 에 그대로 보고합니다.

### 분할이 실제로 신규성을 만드는지 (단계 5c)

| 축 | 분할 | 최대 유사도 중앙값 | 0.9 초과 |
| --- | --- | --- | --- |
| 리간드 | random | 0.702 | 14.1 % |
| 리간드 | cold_drug (정체) | 0.667 | 4.1 % |
| 리간드 | cold_drug_cluster (Tanimoto 0.60) | 0.527 | 0.1 % |
| 단백질 | cold_target (정체) | 0.833 | 26.0 % |
| 단백질 | cold_target_cluster (30 % + 계정) | 0.777 | 10.1 % |

**정체 기준 cold 분할은 거의 같은 개체를 test 에 넣습니다.** 단백질 쪽은 MMseqs2 를 `-c 0.8` 로
돌리면 construct 가 커버리지 조건을 못 넘겨 다른 클러스터로 갈립니다. 그래서 30 % 클러스터를
UniProt 계정으로 한 번 더 묶어 (`protein_group`) 씁니다.

### 클러스터와 분할의 2 차원 지도 (단계 5d)

`figures/ligand_embedding.png` 과 `figures/protein_embedding.png` 입니다. 가로는 방법
(PCA, t-SNE, UMAP), 세로는 색칠 기준 (클러스터, `random`, 유사도 기준 cold) 입니다.
좌표는 `data/all/splits/embedding_{ligand,protein}.tsv` 에 있어 다시 그릴 수 있습니다.

| 축 | 개체 | `random` 에서 두 바구니에 걸친 개체 | 유사도 cold 에서 |
| --- | --- | --- | --- |
| 리간드 | 277,696 | 70,094 (25.2 %) | 8 |
| 단백질 | 6,625 | 4,102 (61.9 %) | 0 |

**`random` 분할은 단백질의 62 % 를 train 과 test 양쪽에 넣습니다.** 그림에서 보라색
(`mixed`) 점입니다. 쌍 단위로 나누니 당연한 결과이고, 그래서 `random` 수치를 일반화
성능으로 읽으면 안 됩니다. `cold_drug_cluster` 의 리간드 8 개는 SMILES 가 파싱되지 않아
클러스터가 없는 쌍 41 건에서 나옵니다. 이들은 클러스터 대신 쌍 단위로 배정됩니다.

PCA 가 설명하는 분산은 리간드 PC1 4.6 % · PC2 3.9 % (50 축을 합쳐도 46.6 %),
단백질 PC1 0.7 % · PC2 0.5 % (50 축 합쳐 9.6 %) 입니다. **지문과 조성 공간은 2 차원으로
눌리지 않습니다.** PCA 로 분할선을 긋지 않는 이유입니다. 리간드 쪽은 sphere 클러스터가
t-SNE 와 UMAP 에서 각각 뭉친 섬으로 보이고, 그 섬이 통째로 한 바구니에 들어갑니다.

2 차원 투영은 국소 이웃만 지킵니다. 덩어리 사이의 거리, 모양, 밀도는 해석하지 마십시오
(Chari & Pachter, PLOS Comput Biol 19:e1011288, 2023). 분할의 신규성에 대한 정량 근거는
위 5c 의 최근접 유사도 분포입니다. 리간드 표본 10,000 개에는 큰 sphere 클러스터 10 개를
통째로 넣었으므로 (2,120 개) 밀도를 모집단 밀도로 읽으면 안 됩니다.

## 다음 단계에서 정할 것

- **퍼짐이 큰 5,159 쌍을 어떻게 할지.** 버릴지, 플래그만 둘지, 출처 우선순위를 줄지.
- **ChEMBL 유래 행의 공개 배포 가능 여부** (`condition-pipeline` 티켓 02).
- **검열값을 회귀 손실에 넣을지.** 지금은 대표값에서만 빼고 열로 남겨 두었습니다.
- **종을 사람으로 제한할지.** `organism` 에 `Homo sapiens` 541,861 건과 `Human` 26,156 건이 **다른 문자열로**
  들어 있습니다. 거르려면 먼저 표기를 통일해야 합니다.
- **라이선스로 거를지.** 아래 경고를 보십시오.

## 주의할 점

**라이선스가 섞여 있습니다.** `curation_source` 를 보면 측정의 66 % 가 ChEMBL 에서 왔습니다.

| curation_source | 측정 수 |
| --- | --- |
| ChEMBL | 479,689 |
| US Patent | 181,282 |
| PDSP Ki | 27,694 |
| Curated from the literature by BindingDB | 27,344 |
| PubChem | 4,096 |

BindingDB 소개 페이지 기준으로 ChEMBL 유래분은 **CC BY-SA 3.0**, BindingDB 큐레이션분은 **CC BY 3.0** 입니다.
공개 저장소에 값을 실으려면 `curation_source` 로 걸러야 할 수 있습니다.

**날짜가 깨진 행이 있습니다.** `date_publication` 에서 연도를 못 읽는 측정이 17,972 건입니다
(`//0`, `12/28/0` 같은 값). 시간 분할을 할 때 이 행들을 어떻게 할지 정해야 합니다.
읽히는 연도는 1965 년부터 2026 년, 중앙값 2012 년이고, 2021 년 이후가 80,509 건입니다.

**값 0 이 62 건 있습니다.** p-scale 로 바꾸면 발산하므로 따로 다뤄야 합니다.
`value_nm` 범위는 0 부터 4.0e9 nM 입니다.

**`uniprot_swissprot` 과 서열이 다른 것을 가리킬 수 있습니다.** 예를 들어 HIV 프로테아제 행은 UniProt 이
Gag-Pol 폴리단백질 전체(P03367)를 가리키는데 서열은 잘려 나온 99 잔기 프로테아제입니다.
UniProt 으로 묶으면 서로 다른 construct 가 한 단백질로 합쳐집니다.

## 출처

- BindingDB 202610, `BindingDB_All.tsv`. https://www.bindingdb.org/rwd/bind/downloads/
  판본 고정 인용은 UCSD 아카이브 https://library.ucsd.edu/dc/collection/bb03870458
- TSV 사양 PDF (2025-07-07),
  https://www.bindingdb.org/rwd/bind/chemsearch/marvin/BindingDB-TSV-Format.pdf
- 라이선스 표기 https://www.bindingdb.org/rwd/bind/info.jsp
- 모든 수치는 2026-11-24 에 이 스크립트들로 직접 센 것입니다.
