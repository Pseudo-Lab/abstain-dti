# benchmark: BindingDB Kd·Ki 추출

raw BindingDB 202610 에서 Kd 와 Ki 측정만 뽑아 한 행 = 한 측정인 표를 만듭니다.
DTI 벤치마크의 출발 데이터이고, 병합(같은 쌍 합치기)은 아직 하지 않았습니다.

작업 기록은 `.scratch/benchmark-dataset/` 의 맵과 티켓에 있습니다.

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
| 고유 쌍 | 136,733 | **412,973** |
| 양성 비율 | 80.6 % | **69.2 %** |
| 고유 리간드 | 84,705 | **230,525** |
| 고유 단백질 | 2,417 | **6,217** |

전체를 쓰면 단백질이 2.6 배, 쌍이 3 배가 됩니다. 양성 편중도 80.6 % 에서 69.2 % 로
완화됩니다. ChEMBL 쪽에 음성이 상대적으로 많습니다.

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
   붙습니다. 지금은 `(InChIKey, 서열 해시)` 에서 id 를 만들므로 어느 파일에서 뽑아도
   같은 쌍은 같은 id 입니다.

07 과 08 을 두 번 돌려 산출물이 바이트 단위로 같은 것을 확인했습니다 (2026-11-27).

받는 법은 둘입니다.

```bash
# 1. 직접 만듭니다 (compute node, 약 20 분)
python3 06_split_license.py && python3 07_make_queries.py && python3 08_make_splits.py

# 2. 이미 돌린 사람에게서 받습니다
rsync -a <호스트>:<경로>/track_curation/benchmark/data/all/ data/all/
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
| 8 | `08_make_splits.py` | train/cal/test 분할 5 종 배정 | `data/all/splits_assignment.tsv`, `data/all/splits_summary.tsv` |
| 3 | `03_standardize_ligands.py` | 고유 SMILES 표준화, 큐레이션 InChIKey, 리간드 클러스터 | `data/all/ligands_curated.tsv`, `data/all/ligand_clusters.tsv` |
| 4 | `04_group_proteins.py` | 고유 서열 묶기, 플래그, MMseqs2 클러스터 30·50 % | `data/all/proteins_grouped.tsv`, `data/all/proteins.fasta` |
| 5 | `05_build_split_tables.py` | 쌍 병합 (정확값 중앙값), 퍼짐, 분할 8 종, 공유용 표 | `data/all/splits/` |
| 5b | `05b_spread_digest.py` | 퍼짐 큰 쌍을 한 줄로 접고 의심 유형을 붙임 | `data/all/splits/pairs_flagged_spread_top.tsv` |
| 5c | `05c_leakage_check.py` | 분할이 실제로 신규성을 만드는지 측정 | `out/leakage_check.csv`, `figures/split_novelty.png` |
| 5d | `05d_embed_clusters.py` | 클러스터와 분할을 PCA·t-SNE·UMAP 2 차원 지도로 그림 | `figures/{ligand,protein}_embedding.png`, `data/all/splits/embedding_*.tsv` |
| 11 | `11_curation_report.py` | 탭 세 개짜리 큐레이션 리포트 | `curation_report.html` |
| 9 | `09_make_demo.py` | 데모용 10 쌍 | `data/bindingdb_kdki_10.jsonl`, `..._meta.tsv` |
| 10 | `10_file_guide.py` | 이 폴더 안내서를 만듦. 숫자는 전부 디스크에서 셉니다 | `file_guide.html`, `out/license_split.csv`, `out/queries_summary.csv` |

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
하나로 정합니다. 키는 InChIKey 와 서열 해시입니다.

| 걸러낸 것 | 측정·쌍 수 |
| --- | --- |
| 읽은 측정 (Kd 38,516 / Ki 204,515) | 243,031 |
| 회색 구간 316.2 - 3,162.3 nM 이라 제외 | -36,363 |
| 부등호가 경계를 가르지 못해 제외 | -9,545 |
| 값이 0 이하 | -12 |
| 라벨이 갈려 버린 쌍 | -1,261 |
| **라벨이 정해진 고유 쌍** | **136,733** |

| 파일 | 행 | 크기 | 열 |
| --- | --- | --- | --- |
| `data/all/bindingdb_nochembl_queries.jsonl` | 136,733 | 100 MB | `query_id`, `smiles`, `sequence`, `truth` |
| `data/all/bindingdb_nochembl_queries_meta.tsv` | 136,733 | 19 MB | `query_id` + 메타데이터 13 열 |

열이 네 개뿐인 이유는 `common/schema.py` 의 `Query` 가 그 네 개만 받기 때문입니다. 열을 더 넣으면
`Query(**json.loads(line))` 이 터집니다. 메타데이터는 반드시 별 파일로 갑니다.

| 항목 | 값 |
| --- | --- |
| 쌍 | 136,733 |
| 고유 리간드 (묶기 그룹) | 84,705 |
| 고유 단백질 (서열) | 2,417 |
| **양성** | **110,257 (80.6 %)** |
| 음성 | 26,476 |
| Kd 로 라벨한 쌍 | 20,824 |
| Ki 로 라벨한 쌍 | 115,909 |

> **경고: 양성이 80.6 % 입니다.**
> 항상 "binds" 라고 답하는 baseline 이 risk 0.19 를 얻습니다. risk-coverage 와 AURC 를 읽을 때
> 이 선을 같이 그어야 합니다. 결과표에 balanced accuracy 와 양성 비율을 함께 적으십시오.
> 2026-11-27 현재 이 분포를 손대지 않기로 했습니다. BindingDB 의 자연스러운 분포이기 때문입니다.

## 분할 배정 (단계 8)

분할 5 종을 **파일 한 장**에 적습니다. 분할마다 train·cal·test 파일을 따로 쓰면 15 개 파일이
되고 같은 서열이 15 번 중복됩니다.

| 파일 | 행 | 크기 | 열 |
| --- | --- | --- | --- |
| `data/splits_assignment.tsv` | 136,733 | 4.8 MB | `query_id` + `random`, `cold_drug`, `cold_target`, `cold_both`, `temporal` |
| `data/splits_summary.tsv` | 5 | 1 KB | 분할별 크기와 양성 비율 |

값은 `train`, `cal`, `test`, `drop` 넷입니다. `drop` 은 그 분할에서 쓸 수 없는 쌍입니다.

| 분할 | train | cal | test | drop | test 양성 |
| --- | --- | --- | --- | --- | --- |
| `random` | 82,039 | 27,347 | 27,347 | 0 | 80.6 % |
| `cold_drug` | 82,040 | 27,346 | 27,347 | 0 | 81.4 % |
| `cold_target` | 82,080 | 27,326 | 27,327 | 0 | 80.7 % |
| `cold_both` | 82,874 | 3,404 | 3,404 | **47,051** | 86.3 % |
| `temporal` | 124,148 | 6,282 | 6,283 | 20 | 78.7 % |

`cold_both` 가 47,051 쌍을 버리는 것은 리간드와 단백질 중 한쪽만 train 쪽인 쌍을 어느 편에도
둘 수 없기 때문입니다. `temporal` 의 drop 20 은 `date_publication` 에서 연도를 읽지 못한 쌍입니다.

스크립트가 **누수 점검을 직접 합니다.** cold 분할의 train 과 test 가 키를 공유하면 종료 코드가
0 이 아닙니다. 현재 네 검사 모두 공유 0 입니다. ML 트랙의 `src/splits.py` 가 같은 점검을
독립적으로 한 번 더 합니다.

리간드는 **InChIKey 와 SMILES 를 둘 다** 보고 묶습니다. BindingDB 에 같은 SMILES 가 InChIKey
두 개를 들고 있는 행이 2 건 있어서, InChIKey 만으로 묶으면 같은 분자가 train 과 test 에 함께
들어갑니다. 2026-11-27 에 ML 트랙 점검이 이것을 잡았습니다. 연결 요소로 묶으면 그룹이
84,716 에서 84,705 로 줄고 누수가 사라집니다.

읽는 법입니다.

```python
import json, pandas as pd

q = pd.DataFrame(json.loads(l) for l in open("data/all/bindingdb_nochembl_queries.jsonl"))
a = pd.read_csv("data/splits_assignment.tsv", sep="\t")
df = q.merge(a, on="query_id", validate="one_to_one")

train = df[df.cold_target == "train"]
cal   = df[df.cold_target == "cal"]
test  = df[df.cold_target == "test"]
```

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
