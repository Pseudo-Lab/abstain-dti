# 벤치마크 생성 → 분할 → conformal: 검토용 한 장

이 문서는 **데이터 벤치마크를 만들고 가르고 보정하는 쪽**만 다룹니다. 조건 A·B·C·D·E 를
실제로 돌리는 절차는 [`PIPELINE.md`](PIPELINE.md) 가 맡습니다.

작성 2026-12-11. 아래 숫자는 모두 실제로 돌려 얻은 것이고, 낸 스크립트를 함께 적었습니다.

**검토를 시작할 곳**은 아래 7 절 "검토할 때 볼 곳" 입니다. 알려진 어긋남과 아직 정하지 않은
것이 거기 모여 있습니다.

---

## 1. 다음 세션 시작점

| 순서 | 할 일 | 막고 있는 것 |
| --- | --- | --- |
| 1 | ~~`07` 의 쌍 키를 `inchikey_curated` 로~~ | **2026-12-17 에 바꿨습니다.** `query_id` 의 39.0 % 재발급 |
| 2 | **D3 을 정합니다** (구조 큐레이션 범위) | 재실행 전체 |
| 3 | **숙청 임계값을 정합니다** | 분할 설계 |
| 4 | **`*_fewshot_cal` 열을 넣을지 정합니다** | 조건부 conformal |
| 5 | ~~`03` 에서 `08` 까지 재실행~~ | **2026-12-17 에 돌렸습니다.** D3 을 정하면 한 번 더 |
| 6 | ~~`features.py` → `train.py`~~ | **2026-12-18 에 9 분할 전부 돌렸습니다** |
| 7 | MACG 를 `common/metrics.py` 에 넣습니다 | 조건부 CP 비교 |
| 8 | `measurement_type` 표기를 맞춥니다 (`Kd` 대 `kd`) | 큐레이션 표와 쿼리 메타의 join |

2 번 재실행에 들어갈 변경은 5 절에 모아 두었습니다. 8 번은 2026-12-20 에 계보 검사가
잡았습니다. `05` 는 BindingDB 표기 (`Kd`), `07` 과 `09b` 는 소문자 (`kd`) 를 적어서 두 표를
그 열로 join 하면 **조용히 0 행이 나옵니다.** 고치면 `05` 의 산출물 두 개를 다시 써야 하므로
오늘 동결에서는 비교할 때 소문자로 내리는 쪽을 택했습니다.

---

## 2. 파이프라인 한눈에

번호가 실행 순서입니다. `05f` 부터 `05l` 까지는 **조사용**이고 벤치마크를 만들지 않습니다.

| 스크립트 | 하는 일 | 주 산출물 |
| --- | --- | --- |
| `01_bindingdb_columns.py` | 원본 열 목록, 채움율, qualifier 형식을 셉니다 | `out/bindingdb_summary.csv` |
| `01b_common_columns.py` | 공통 열을 고릅니다 | - |
| `02_build_kdki.py` | Kd·Ki 측정만 뽑습니다 | `data/all/bindingdb_kdki.tsv` |
| `03_standardize_ligands.py` | SMILES 를 9 단계로 표준화하고 리간드를 묶습니다 | `ligands_curated.tsv`, `ligand_clusters.tsv` |
| `04_group_proteins.py` | MMseqs2 로 단백질을 묶습니다 | `proteins_grouped.tsv` |
| `05_build_split_tables.py` | 쌍을 만들고 **큐레이션 측정 표**를 적습니다. 분할은 만들지 않습니다 | `splits/measurements.tsv`, `splits/pairs.tsv` |
| `05b_spread_digest.py` | 값이 퍼진 쌍을 요약합니다 | `out/spread_digest_summary.csv` |
| `05c_leakage_check.py` | 분할마다 남은 누출을 잽니다 | `out/leakage_check.csv` |
| `05d_embed_clusters.py` | UMAP·t-SNE·PCA 좌표와 표본을 만듭니다 | `splits/embedding_ligand.tsv` |
| `06_split_license.py` | 라이선스로 세 파일로 갈라 적습니다 | `bindingdb_kdki_{chembl,nochembl,bdbonly}.tsv` |
| `07_make_queries.py` | 조건 A·B·C·D·E 가 공유하는 쿼리를 만듭니다 | `queries.jsonl` |
| `08_make_splits.py` | 조건용 **분할 9 종**을 만듭니다. 정의가 있는 유일한 곳입니다 | `splits_assignment.tsv` |
| `09_make_demo.py` | 데모 10 쌍 | - |
| `10_file_guide.py`, `11_curation_report.py` | HTML 보고서 | - |

### 조사용 (2026-12-08 ~ 12-11 에 추가)

| 스크립트 | 묻는 것 | 결과 파일 |
| --- | --- | --- |
| `05e_build_browser_data.py` | 브라우저가 읽을 JSON | `docs/literature/data/browser_*.json` |
| `05f_cluster_isolation.py` | 클러스터가 서로 얼마나 떨어져 있나 | `cluster_isolation.tsv` |
| `05g_method_comparison.py` | 다른 논문의 묶는 방법을 우리 데이터에 돌리면 | `method_comparison.tsv` |
| `05h_merge_browser_methods.py` | 그 결과를 브라우저 JSON 에 붓습니다 | - |
| `05i_covmode_compare.py` | `--cov-mode 1` 과 등록번호 union 중 어느 쪽이 나은가 | `covmode_compare.tsv` |
| `05j_embedding_agreement.py` | 2 차원 지도가 클러스터와 맞나 | `embedding_agreement.tsv` |
| `05k_scaling_check.py` | 표본을 키워도 방법 격차가 유지되나 | `scaling_check.tsv` |
| `05l_purge_cost.py` | train 을 깎으면 얼마를 잃나 | `purge_cost_{ligand,protein}.tsv` |

---

## 3. 수

| 단계 | 수 | 낸 곳 |
| --- | --- | --- |
| BindingDB 원본 | **3,243,660 행**, 열 640 개 | `out/bindingdb_summary.csv` |
| Kd 또는 Ki 가 있는 행 | 755,162 | 같은 곳 |
| 사슬이 하나인 행 | 722,650 (다중 사슬 32,512 버림) | `out/kdki_build_summary.csv` |
| **측정 기록** | **722,720** (검열 125,938, 17.4 %) | 같은 곳 |
| 고유 SMILES | 280,017 | `out/ligand_curation_summary.csv` |
| 파싱 실패 | 862 (CXSMILES 꼬리) | 같은 곳 |
| **큐레이션 리간드 키** | **277,696** | 같은 곳 |
| sphere 클러스터 (0.60) | 61,062 (홑 20,338, 최대 317) | 같은 곳 |
| scaffold 그룹 | 104,661 (빈 뼈대 2,932) | 같은 곳 |
| **단백질 서열** | **6,628** (길이 중앙 444) | `out/protein_groups_summary.csv` |
| 30 % 클러스터 | 3,502 (홑 2,544, 최대 87) | 같은 곳 |
| 50 % 클러스터 | 4,190 (홑 3,209) | 같은 곳 |
| 등록번호 | 5,583 (없음 490 = 7.39 %) | 같은 곳 |
| **그룹** (`protein_group`) | **3,405** | `splits/pairs.tsv` |
| **리간드-단백질 쌍** | **557,177** | 같은 곳 |
| 쿼리 | **458,965** (양성 360,399 = 78.5 %) | `out/queries_summary.csv` |

### 개체 밀도 (조건부 CP 가능성을 가르는 수)

| | 개체 | 쌍/개체 평균 | 중앙 | 쌍 1 개뿐 |
| --- | --- | --- | --- | --- |
| 리간드 | 277,696 | **2.0** | **1** | **57.5 %** |
| 단백질 | 6,625 | 84.1 | 4 | 25.1 % |

비교: KIBA (CP 논문) 는 약물 2,068 종에 쌍 118,036 개로 **약물 평균 57.1 쌍**입니다.
우리 리간드 축이 **28 배 듬성듬성합니다.**

---

## 4. 정한 것

| 무엇 | 고른 것 | 숫자 | 정한 날 |
| --- | --- | --- | --- |
| **입체 이성질체** | **유지합니다.** 식별은 입체 포함 전체 `inchikey_curated` | 입체 표기 있는 리간드 130,331 | 2026-12-08 |
| **금속 착물** | **버립니다.** `metal_complex` 깃발을 달고 지웁니다 | 구조 75, 측정 364 (0.050 %) | 2026-12-09 |
| **리간드 묶는 방법** | **Taylor-Butina, Tanimoto 0.60.** sphere exclusion 에서 바꿉니다 | 누출 32.0 % → 20.2 % (표본 4 만) | 2026-12-09 |
| **단백질 묶는 방법** | MMseqs2 `--min-seq-id 0.3 -c 0.8 --cov-mode 0` + 등록번호 union | 클러스터 3,502 → 그룹 3,405 | 유지 |
| **가르는 순서** | **묶고 나서 가릅니다.** 그룹을 통째로 한 칸에 | 클러스터가 칸을 걸치는 일 0 건 | 유지 |
| **sphere 0.60 보존** | 별도 분할로 남깁니다 | Chung et al. 2026 과 직접 비교용 | 2026-12-09 |
| **분할 비율** | **70 / 15 / 15 유지.** val 칸은 만들지 않고 고르는 일은 train 안에서 그룹 단위 k-fold CV 로 합니다 | test 쌍 83,576 (한 축) / 14,629 (`cold_both`) | 2026-12-11 |
| **라벨 경계** | **`aligned`.** bind 는 pAffinity >= 6.0, unbind 는 <= 5.0, 사이는 회색이라 버립니다 | 쿼리 458,965, 양성 360,399 (78.5 %) | 2026-12-16 |
| **ML 평면 분할 수** | **9 종.** `08` 에 리간드 유사도 둘과 단백질 유사도 둘을 더합니다 | 리간드 최대 Tanimoto 중앙 0.674 / 0.722 (쿼리 평면, 2026-12-17) | 2026-12-16, 2026-12-17 |
| **데이터셋의 기준** | **큐레이션 측정 표** (`splits/measurements.tsv`). 원본 `bindingdb_kdki.tsv` 는 큐레이션 키가 없어 기준이 아닙니다 | 계보 검사 L1-L4 통과, 쿼리 458,965 / 458,965 | 2026-12-20 |
| **팀 공유 묶음** | **재현 가능한 한 벌.** 원본 + 03·04 의 표 + 큐레이션 표 + 쿼리·메타 + 배정표 | 파일 11 개, 1,846 MB. `08` 재실행이 바이트 단위로 같음 | 2026-12-20 |

### 리간드 묶는 방법을 바꾼 근거

표본 크기를 8 배 범위로 늘리고 씨앗을 세 개 썼습니다 (`05k`).

| 표본 | sphere 0.60 | Butina 0.60 | 배수 |
| --- | --- | --- | --- |
| 5,000 | 4.35 % (폭 1.20) | **2.09 %** (폭 1.60) | 2.09 |
| 10,000 | 9.87 % (폭 1.27) | **4.89 %** (폭 2.39) | 2.02 |
| 20,000 | 18.16 % (폭 1.37) | **11.67 %** (폭 1.41) | 1.56 |
| 40,000 | 32.00 % (폭 0.13) | **20.15 %** (폭 2.09) | 1.59 |

숫자는 test 리간드가 train 에 Tanimoto 0.60 넘는 짝을 갖는 비율입니다. **한 번도 지지
않습니다.** 격차가 씨앗 폭보다 큽니다.

두 가지를 덤으로 알게 됐습니다.

- **누출은 표본이 커질수록 올라갑니다.** 작은 표본으로 잰 누출은 실제보다 낙관적입니다.
- **표본 4 만이 이미 전수를 근사합니다.** 4 만에서 32.00 % 이고, 전수에서 실제
  `cold_drug_cluster` 로 잰 값이 31.03 % 입니다 (`05c`).

### 단백질 묶는 방법을 유지한 근거

ESM3 는 `--cov-mode 1` 을 씁니다. 우리는 `--cov-mode 0` + 등록번호 union 입니다. 둘을
우리 데이터에 다 돌렸습니다 (`05i`). 서열 6,625 개, 쌍 557,177 개입니다.

| 설계 | 그룹 | 최대 서열 | **갈린 등록번호** | **갈린 cov0 클러스터** |
| --- | --- | --- | --- | --- |
| cov0 만 | 3,500 | 87 | **93** | 0 |
| 등록번호 만 | 6,063 | 27 | 0 | **927** |
| **cov0 + 등록번호 (우리)** | **3,405** | 121 | **0** | **0** |
| cov1 만 (ESM3) | 3,136 | 94 | **8** | **92** |
| cov1 + 등록번호 | 3,128 | 94 | 0 | 92 |
| cov0 + cov1 + 등록번호 | 3,007 | **227** | 0 | 0 |

**우리 설계만 두 축이 다 0 입니다.**

**다만 위 6 행 가운데 파일로 되짚을 수 있는 것은 넷뿐입니다.** `05i` 가 실제로 돌리는 설계는
`cov0`, `cov0 + 등록번호 (우리)`, `cov1`, `cov1 + cluster-mode 2` 넷입니다
(`05i_covmode_compare.py:174-178`).

- 위 표의 **`등록번호 만`, `cov1 + 등록번호`, `cov0 + cov1 + 등록번호` 세 행은 그 파일에
  없습니다.** 논문이나 보고서에 쓰려면 `05i` 를 그 설정으로 다시 돌려야 합니다.
- 거꾸로 파일에 있는 **`cov1 + cluster-mode 2`** (그룹 3,137 · 최대 98 · 홑 2,136 · 갈린
  등록번호 15 · 쌍 15,121) 는 위 표에 없습니다. ESM3 가 실제로 쓰는 깃발 조합이라 비교에
  필요합니다.
- **`갈린 cov0 클러스터` 열은 `stats()` 가 내지 않는 값입니다** (`05i:144-152` 는
  `groups_mixing_accessions`, `accessions_in_mixed_groups`, `accessions_still_split`,
  `pairs_on_split_accessions` 만 냅니다). 아래 "알아 둘 것" 의 최대 등록번호 56 과 59 도
  같습니다.
- 파일은 `track_curation/benchmark/data/all/covmode_compare.tsv` 에 있고
  `track_curation/benchmark/.gitignore:10` 이 `data/all/` 을 막고 있어 **커밋돼 있지
  않습니다.** 받은 사람이 되짚으려면 zip 4 를 같이 줘야 합니다.

알아 둘 것 둘.

- 한 그룹 최대 등록번호 56 은 **union 탓이 아닙니다.** cov0 만 돌려도 56 입니다. 30 %
  동일성에서 타이로신 키나아제끼리 닮아서 생깁니다. ESM3 는 이 수가 59 입니다.
- 우리 방법은 **등록번호 없는 서열 490 개 (7.39 %, 쌍 11,142 개 = 2.00 %) 에는 아무것도
  못 합니다.** 그 구멍을 `cov1` 로 메우는 안을 재봤는데 한 그룹 최대 등록번호가 56 에서
  108 로 뛰어 버렸습니다. 2 % 때문에 유전자 52 개를 더 섞을 수 없어 **버렸습니다.**

### 분할 비율을 70 / 15 / 15 로 둔 근거

val 을 네 번째 칸으로 만들면 test 와 cal 이 깎입니다. train 안에서 접으면 비용이 0 입니다.

두 축 분할 (`cold_both*`) 에서 쌍은 리간드 그룹과 단백질 그룹이 **같은 칸**에 떨어질 때만
살아남습니다. 그래서 각 칸이 **자기 비율의 제곱**을 받습니다. test 비율 0.15 는 쌍의
2.63 %, 0.125 는 1.75 %, 0.10 은 1.14 % 입니다. 네 칸으로 나누면 train 만 주는 것이 아니라
**test 가 제곱으로 깎입니다.**

| 비율 (train / val / cal / test) | 한 축 test | `cold_both` test | `cold_both` train | 메모 |
| --- | --- | --- | --- | --- |
| **70 / 15 / 15 (고름)** | **83,576** | **14,629** (2.63 %) | **278,796** (50.04 %) | 지금 그대로입니다. val 은 train 안에서 접습니다 |
| 60 / 10 / 10 / 10 | 69,647 | 9,752 (1.75 %) | 225,309 (40.44 %) | **합이 90 입니다.** 남은 10 % 가 퍼져 실제로는 62.5 / 12.5 / 12.5 / 12.5 로 돕니다. test 를 한 축에서 17 %, `cold_both` 에서 33 % 잃습니다 |
| 60 / 10 / 15 / 15 | 83,576 | 12,669 (2.27 %) | 207,023 (37.16 %) | val 을 칸으로 두면서 test 를 지키는 안입니다. 값은 train 이 냅니다 |
| 50 / 10 / 20 / 20 | 111,435 | 22,594 (4.06 %) | 143,054 (25.67 %) | `cold_both` test 를 키우는 유일한 길이지만 train 이 절반으로 줍니다 |

배정 규칙을 그대로 재현해 비율만 바꿔 본 것입니다. **`05` 재실행이 아니라 시뮬레이션**이고,
커밋된 70 / 15 / 15 을 한 축에서 0.2 %, `cold_both` 에서 5 % 안쪽으로 맞춥니다
(`sim_ratios2.py`, SLURM 8611907 · 8611918, cpu-core, `data/all/splits/pairs.tsv` 의
`ligand_cluster` 와 `protein_group` 열).

지킬 것이 하나 있습니다. **cal 로 early stopping 을 하거나 하이퍼파라미터를 고르면 coverage
보장이 조용히 깨집니다.** cal 과 test 의 교환가능성이 "모델이 cal 을 본 적 없다" 에 걸려
있는데, 고르는 것은 보는 것입니다. 에러 없이 통과하므로 알아채기 어렵습니다.

받아들이는 비용도 있습니다. train 안에서 접은 fold 는 train 과 같은 그룹이라 **warm** 입니다.
cold test 에 맞는 하이퍼파라미터를 warm fold 로 고르는 셈입니다. 숫자를 보고하는 것이 아니라
설정 하나를 고르는 일이므로 감수합니다. **접는 단위는 분할이 쓰는 그룹과 같아야 합니다**
(리간드 축이면 `ligand_cluster`, 단백질 축이면 `protein_group`).

지금은 고르는 코드가 아예 없습니다. `track_ml-baselines/src/train.py:84` 가
`model.fit(X[train], y[train])` 한 줄이고 `eval_set` 도 early stopping 도 없습니다.
하이퍼파라미터는 `config/default.yaml` 에 고정입니다 (`n_estimators 500`, `max_depth 6`,
`learning_rate 0.1`). k-fold 가 필요해지는 때는 FLAML 같은 탐색을 돌릴 때, early stopping 을
켤 때, `features.protein.kind` 를 `composition` 과 `esmc` 중 고를 때입니다.

### 리간드 유사도 분할 둘을 ML 평면에 더한 근거

논문의 주장은 "신규성이 올라가면 coverage 가 깨진다" 입니다. 그러려면 **한 축 위에 여러 칸**이
있어야 합니다. 2026-12-16 전까지 `08` 의 리간드 축에는 `cold_drug` 한 칸뿐이었고, 그것은
같은 InChIKey 만 같은 그룹으로 보는 **가장 느슨한 cold** 입니다.

test 리간드가 train 리간드에게 갖는 최대 Tanimoto 의 중앙값입니다 (`out/leakage_check.csv`).

| 분할 | 중앙 | 0.9 초과 비율 | 그룹 수 |
| --- | ---: | ---: | ---: |
| `random` | 1.0000 | 66.3 % | - |
| `cold_drug` | 0.7761 | 13.9 % | 277,696 |
| `cold_scaffold` | 0.7255 | 10.8 % | 104,661 |
| `cold_drug_cluster` | 0.6136 | **0.5 %** | 61,062 |

위는 **05 의 쌍 평면**입니다 (`out/leakage_check.csv`). 두 트랙이 평가하는 쿼리 평면에서
2026-12-17 에 전수로 다시 쟀습니다 (`out/leakage_check_08.csv`). train 집합이 달라 숫자가
다릅니다. 괄호는 쌍 키 교체와 `--include-chirality` 적용 전 값입니다.

| 분할 | 중앙 | 0.6 초과 | 0.9 초과 | n (test 리간드) | (전) 중앙 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `random` | 1.0000 | 96.0 % | 57.8 % | 56,889 | 1.0000 |
| `cold_drug` | 0.8000 | 91.9 % | 13.5 % | 47,362 | 0.7952 |
| `cold_both` | 0.7544 | 73.2 % | 9.8 % | 5,916 | 0.7372 |
| `cold_scaffold` | 0.7222 | 79.1 % | 8.2 % | 47,827 | 0.7222 |
| `cold_drug_cluster` | 0.6739 | 71.5 % | **1.1 %** | 45,678 | 0.6742 |
| **`temporal`** | **0.4423** | **21.2 %** | **2.8 %** | 5,332 | 0.4456 |

**입체를 켜도 이 축은 거의 안 움직입니다.** 중앙값 차이가 최대 0.017 (`cold_both`) 이고
나머지는 0.005 이내입니다. 같은 날 쿼리 세트도 24,885 개 늘었으므로 이 작은 차이를 입체
탓으로 돌릴 수 없습니다. `features.py` 와 `05c` 의 입체 설정을 맞추는 이유는 측정값을
바꾸려는 것이 아니라 **신규성 축이 모델이 실제로 보는 시야를 서술하게 하려는 것**입니다.
거울상 한 쌍의 Tanimoto 는 1.0000 에서 0.7143 으로 떨어지지만, 그런 쌍이 train 과 test 로
갈라 앉는 test 쿼리는 `cold_drug` 0.86 %, `cold_drug_cluster` 0.01 % 뿐입니다.

**`temporal` 이 리간드 신규성에서도 가장 새롭습니다.** 05 평면에서는 `temporal` 을 아예 재지
않아 몰랐던 사실입니다. 2025 년 이후 논문이 실제로 새 화학을 씁니다. 그래서 `temporal` 은
발행일 축이자 리간드 신규성 축이자 라벨 분포가 어긋나는 축 (train 대 test 5.5 pp) 이라
**셋이 한꺼번에 섞여 있습니다.** 그 군의 결과를 "발행일 때문" 으로 읽으면 안 됩니다.

`cold_drug` 의 test 리간드 13.9 % 는 train 에 0.9 넘게 닮은 짝이 있습니다. **그 칸만으로는
신규성 축이라고 부를 수 없습니다.** 네 칸을 같이 적어야 사다리가 섭니다.

`cold_scaffold` 를 `cold_drug_cluster` 와 함께 두는 이유는 둘이 **다른 것을 측정하기**
때문입니다. scaffold 는 고리 뼈대만 보므로 곁사슬이 아무리 달라도 같은 그룹이고, 비고리
분자 2,932 개가 빈 scaffold 하나로 뭉칩니다 (최대 그룹 5,320 대 sphere 최대 317). 선례는
`03_standardize_ligands.py:42` 가 인용하는 TDC scaffold split 과 Bai et al. 2021 입니다
(MolTrans AUROC random 0.946 / scaffold 0.893 / single-linkage 0.768).

**join 은 SMILES 2 단으로 합니다.** 쿼리 메타의 `ligand_inchikey` 로 `ligand_clusters.tsv` 를
바로 때리면 434,080 중 268,965 (61.96 %) 만 맞았습니다. BindingDB 의 키가 `inchikey_curated` 와
다르기 때문입니다 (아래 7 절). `queries.jsonl` 의 SMILES 로 `ligands_curated.tsv` 를 거쳐
가면 432,629 (99.67 %) 가 풀렸습니다. 남는 1,451 건은 CXSMILES 확장이라 표준화가 안 된
리간드였습니다.

**이 두 숫자는 2026-12-17 쌍 키 교체 전의 측정입니다.** 지금은 쿼리 메타가 `inchikey_curated`
를 직접 들고 있고 (그 열이 쌍 키 그 자체입니다) 키가 비는 쿼리는 `07_make_queries.py` 가
아예 만들지 않으므로, 쿼리 458,965 개 전부가 한 번에 풀립니다. 아래에서 버리는 쿼리도
`cold_drug_cluster` 40 건, `cold_scaffold` 0 건으로 줄었습니다. SMILES 2 단 join 은 여전히
`08_make_splits.py` 가 쓰는 경로이지만, 이제는 우회가 아니라 SMILES 에서 클러스터로 가는
직항입니다.

**묶음에 클러스터 id 만 쓰면 샙니다.** 같은 InChIKey 가 SMILES 두 개를 들고 있고 그 둘이
표준화 뒤 다른 `inchikey_curated` 가 되면 scaffold 도 sphere 도 갈라집니다. 이 쿼리 세트에서
scaffold 는 리간드 그룹 1,802 개 (쿼리 8,340 건), sphere 는 43 개 (쿼리 189 건) 가 그렇습니다.
묶지 않으면 `cold_scaffold` 가 `cold_drug` 보다 **더 느슨해집니다.** 그래서 `ligand_groups()`
의 연결 요소에 InChIKey·SMILES·클러스터 id 세 노드를 모두 넣습니다.

재생성은 48 초 걸렸습니다 (SLURM 8664722, cpu-core 1 코어 60G). 기존 5 열은 **바이트 단위로
같습니다** (`diff <(cut -f1-6 backup) <(cut -f1-6 new)`). 분할마다 `random.Random(args.seed)`
를 새로 쓰기 때문입니다. 누수 점검 열 가지 전부 공유 0 입니다.

---

## 5. 아직 안 정한 것

### D3. 구조 큐레이션 범위 (재실행을 막고 있습니다)

| 항목 | 하는 일 | 값 | 분할이 바뀌나 |
| --- | --- | --- | --- |
| 짝이온 3 종 | lactate·besylate·tosylate 를 제거 목록에 더합니다 | 같은 약이 합쳐집니다 | **예.** 키가 바뀝니다 |
| 검토 큐 14 종 | `flags` 를 `status` 로 넓혀 사유 14 가지를 적습니다 | 열 하나 늠 | 아니오 |
| CXSMILES 862 | `\|...\|` 꼬리를 벗기고 깃발을 답니다 | **측정 2,771 건 회수**, 가교 입체 16 행 손실 | **예.** 리간드 855 개 늠 |

추천: **셋 다.** 벗긴 392 행 중 391 행의 키가 BindingDB 자기 `ligand_inchikey` 와 같아서
위험이 작습니다. 고칠 곳은 `03_standardize_ligands.py` 의 166-176, 196-212 줄과 파싱 앞단입니다.

### 숙청 임계값 (ESM3 방식)

train 에서 test 와 닮은 것을 지우는 방식입니다. `05l` 로 비용을 쟀습니다.

**리간드** (train 쌍 389,265 개 기준)

| Tanimoto | train 리간드 지움 | train 쌍 지움 | 전체 쌍의 |
| --- | --- | --- | --- |
| > 0.50 | 71.1 % | 63.3 % | 44.21 % |
| > 0.60 | 42.5 % | **34.8 %** | 24.29 % |
| **> 0.70** | 15.9 % | **12.2 %** | 8.53 % |
| > 0.80 | 3.2 % | 2.4 % | 1.71 % |

**단백질** (train 쌍 390,395 개 기준)

| 동일성 | train 서열 지움 | train 쌍 지움 | 전체 쌍의 |
| --- | --- | --- | --- |
| > 0.30 | 77 (2.8 %) | 6,734 (1.7 %) | 1.21 % |
| **> 0.70 (ESM3 값)** | **1** | **339 (0.1 %)** | **0.06 %** |
| > 0.80 | 0 | 0 | 0.00 % |

추천: **단백질 0.70, 리간드 0.70.** 리간드 0.60 은 train 의 3 분의 1 을 버립니다.

**이 곡선 자체가 논문 결과입니다.** 서열 공간은 표준 임계값에서 깨끗이 갈리고 **화학 공간은
안 갈립니다.** 그러니 리간드 축은 분할만으로 신규성을 통제할 수 없고, 모델이 자기가 경계
근처인지 알아야 합니다. 기권의 동기를 숫자로 세웁니다.

### 분할 전략 전체 (D2)

네 가지를 재어 보고 **D + C** 를 추천합니다.

| 안 | 하는 일 | 왜 고르거나 버리나 |
| --- | --- | --- |
| A | 무작위로 뿌립니다 (지금) | **버립니다.** train·cal·test 의 고립도 중앙이 0.562 / 0.552 / 0.552 로 **같습니다.** test 가 train 보다 새롭지 않습니다 |
| B | 동떨어진 클러스터를 test 로 | **버립니다.** 고립도 0.30 밑이 클러스터 419 개, 쌍 2,095 개 (0.38 %) 뿐입니다. 0.50 밑으로 넓히면 쌍 12.10 % 로 test 를 채우지만 **동떨어진 클러스터를 다 써서** cal 과 대비를 잃습니다 |
| **C** | 무작위로 뿌리고 **고립도 단계별로 보고** | **고릅니다.** 비용 0. `05c` 가 이미 test 점마다 train 최근접 유사도를 냅니다 (`cold_drug_cluster` 중앙 0.5273). 지금은 평균 내고 버리는데 점마다 남기면 됩니다 |
| **D** | **train 에서 test 와 닮은 것을 지웁니다** (ESM3) | **고릅니다.** 보장이 단단하고 cal 을 같은 방식으로 뽑으니 교환성이 섭니다. 잃는 쪽이 train 입니다 |

C 의 선례는 ESM-1b 의 family → superfamily → fold 단계별 보고입니다 (10 절).

고립도는 `05f` 로 쟀습니다. 클러스터 61,062 개의 **가장 가까운 다른 리더까지의 Tanimoto**
입니다. 최소 0.048, 25 % 0.508, 중앙 0.556, 75 % 0.582, 최대 **0.599**. **0.60 을 넘는 것이
0 개**라서 sphere exclusion 의 약속이 리더 수준에서는 지켜집니다. 누출은 리더가 아니라
**구성원**에서 옵니다.

### 누가 CCP 를 구현하나

CP 는 **시은님의 ML 트랙 항목**입니다 (Notion W07, 담당자 김시은, 진행 중). 겹치지 않게
나누는 안입니다.

| 안 | 나눔 |
| --- | --- |
| A | 이 세션 쪽이 MACG + CCP-FC + CCP-NN 을 다 넣습니다 |
| B | 측정 표만 넘기고 구현은 시은님이 합니다 |
| **C** | **분할 쪽 사실과 지표 (MACG, 적용 가능성 표) 는 이 세션 쪽, CCP 구현은 시은님** |

추천은 **C** 입니다. 지표는 양쪽이 같이 쓰므로 `common/metrics.py` 에 두는 것이 맞습니다.

### `*_fewshot_cal` 열을 넣을지

6 절을 보십시오.

### 그 밖

| 무엇 | 선택지 |
| --- | --- |
| 분할 가지 수 | 8 개를 다 돌릴지. 4 개가 다른 논문과 겹칩니다 |
| `cold_both` 둘 | test 가 2.5 % 로 작습니다. 쓸지 |
| 열 이름 | `cluster_30` → `cluster_id30` (갯수로 읽힙니다). `inchikey_original` → `inchikey_prestd` |

---

## 6. Conformal 쪽

### 지금 있는 것

| | 어디 |
| --- | --- |
| `risk_coverage`, `aurc`, `ece`, `reliability_table`, `conformal_coverage` | `common/metrics.py` |
| `conformal_rows` (보통 split conformal) | `track_ml-baselines/src/curves.py` |
| **MACG** | **없습니다.** 넣어야 합니다 |
| 조건부 CP (GCP, CCP-*) | 없습니다 |

### 조건부 CP 가 우리 분할에서 되는가

참고: [Conformal Prediction for Uncertainty Estimation in DTI Prediction](https://arxiv.org/html/2505.18890v1),
그리고 시은님 Notion 노트 (W07, ML 트랙).

네 방법 중 둘은 test 개체의 **라벨**이 필요하고 둘은 필요 없습니다.

| 방법 | test 개체 라벨 | 우리 분할에서 |
| --- | --- | --- |
| **GCP** (같은 약물/단백질) | 필요 | 붙잡힌 축에서 불가 |
| **CCP-NC** (오차 분포 군집) | **필요** | 아래 표 |
| **CCP-FC** (입력 특징 k-means) | 불필요 | **8 개 분할 전부 가능** |
| **CCP-NN** (Tanimoto 이웃 20) | 불필요 | **8 개 분할 전부 가능** |

test 쌍이 cal 에 오차 이력을 갖는 비율입니다. OR 조건이라 한쪽만 있어도 됩니다.

| 분할 | test 쌍 | 약물 쪽 | 단백질 쪽 | **둘 다 없음** |
| --- | --- | --- | --- | --- |
| `random` | 83,576 | 29.2 % | 98.5 % | 0.7 % |
| `cold_drug` | 83,948 | 0.0 % | 99.3 % | 0.7 % |
| `cold_drug_cluster` | 83,948 | 0.0 % | 98.0 % | 2.0 % |
| `cold_scaffold` | 83,948 | 0.0 % | 98.6 % | 1.4 % |
| `cold_target` | 83,948 | 34.8 % | 0.0 % | **65.2 %** |
| `cold_target_cluster` | 82,834 | 24.7 % | 0.0 % | **75.3 %** |
| `cold_both` | 14,164 | 0.0 % | 0.0 % | **100.0 %** |
| `cold_both_cluster` | 13,679 | 0.0 % | 0.0 % | **100.0 %** |

단백질 쪽이 받치는 까닭은 단백질이 6,625 개뿐이고 하나가 평균 84 쌍에 나오기 때문입니다.
리간드는 중앙값이 쌍 1 개입니다.

### cal 과 test 를 겹치게 하면

보류 풀 (cal + test) 을 train 에서 먼저 떼고, **그 풀의 쌍을 cal 과 test 로 다시 반반**
나누면 이렇게 바뀝니다.

| 분할 | 보류 풀 쌍 | 둘 다 없음: 지금 → 겹치게 |
| --- | --- | --- |
| `cold_drug_cluster` | 167,896 | 2.0 % → 0.5 % |
| `cold_target` | 166,782 | **65.2 % → 0.3 %** |
| `cold_target_cluster` | 166,782 | **75.3 % → 0.3 %** |
| `cold_both` | 28,034 | **100.0 % → 2.8 %** |
| `cold_both_cluster` | 27,848 | **100.0 % → 2.3 %** |

**겹쳐도 됩니다.** "cold" 는 train 기준입니다. cal 은 모델 학습에 쓰지 않으니 개체가 cal 과
test 에 같이 있어도 모델은 둘 다 본 적이 없습니다. 안 되는 것은 **같은 쌍**이 겹치는 것입니다.

다만 **묻는 질문이 바뀝니다.**

| 설계 | 질문 | 교환가능성 단위 |
| --- | --- | --- |
| 지금 (그룹이 한 칸) | 측정값이 **하나도 없는** 표적 | 그룹 |
| 겹치게 | 측정값이 **몇 개 있는** 표적 | 쌍. 개체별로 뭉쳐서 독립이 아닙니다 |

추천: **둘 다 만들고 이름을 붙입니다.** `*_zeroshot_cal` (지금) 과 `*_fewshot_cal` (겹치게).
클러스터링은 그대로이고 cal/test 배정만 한 번 더 하는 것이라 비용이 거의 없습니다.

논문에 쓸 문장은 이것입니다.

> 조건부 conformal 방법 중 어느 것이 사는지는 보정 세트가 그 개체를 본 적이 있는지에
> 달렸습니다. 보정이 개체를 못 봤으면 라벨이 필요한 GCP 와 CCP-NC 는 `cold_both` 에서
> test 의 100 % 가 전체 보정으로 되돌아갑니다. 특징 군집과 유사도 이웃만 남습니다.

### 교환가능성 진단

시은님 노트에 적힌 것입니다. Ridge 2,500 쌍과 FLAML 실험에서 순열 검정·마팅게일 진단 16 개를
수행하고 다중검정 보정 후 기각된 경우가 없었습니다. **반대 증거를 못 찾았다는 뜻이고 증명은
아닙니다.**

---

## 7. 검토할 때 볼 곳

### 알려진 어긋남

| 어디 | 무엇 | 상태 |
| --- | --- | --- |
| `03_standardize_ligands.py:477` | `is_leader = int(s >= 1.0)` 이라 리더와 지문이 같은 입체이성질체도 1 이 됩니다. 클러스터 61,063 개에 `is_leader = 1` 이 **65,925 행**입니다 (중복 4,862) | **고쳐야 합니다** |
| `03_standardize_ligands.py:48-50` | sphere exclusion 이 "서로 0.60 이상 닮은 분자는 같은 그룹" 이라고 적혀 있는데 **틀렸습니다.** 보장되는 것은 리더끼리 0.60 밑이라는 것뿐이고, `cold_drug_cluster` test 리간드의 31.03 % 가 train 에 0.60 넘는 짝을 갖습니다 | **고쳐야 합니다** |
| 뼈대 빈 분자 | 2,932 개가 전부 `SCAF0000037` 한 그룹입니다. 그중 **2,692 개는 아무 깃발이 없습니다** | **깃발을 달아야 합니다** |
| `04_group_proteins.py:45` | CD-HIT 0.4 하한 주장에 출처가 없습니다. MMseqs2 위키에 그런 문장이 없습니다 | 위키의 global 대 local 문장으로 바꿉니다 |
| `05_build_split_tables.py:247` | docstring 이 12.9 % 라고 적었는데 커밋된 csv 는 10.10 % 입니다 | 어느 쪽인지 확인 |
| `05c_leakage_check.py:19` | "Ru et al. (PLoS Comput Biol, 2026-11-10)" 인용을 찾지 못했습니다 | 찾거나 지웁니다 |
| 리더 입력 순서 | 순서가 바뀌면 리더 수가 1.4 % 흔들립니다 (5,000 개에서 2,318 ~ 2,350) | InChIKey 로 정렬합니다 |
| `05i_covmode_compare.py` | 4 절 커버리지 모드 표가 6 행인데 파일은 4 행입니다. 세 행은 돌린 적이 없고, 파일에 있는 `cov1 + cluster-mode 2` 한 행은 표에서 빠졌습니다 | **재실행하거나 표를 줄입니다.** 4 절 주석 참조 |

### BindingDB 가 저장한 InChIKey 를 구조 식별에 쓰면 안 됩니다

우리 Kd·Ki 부분집합의 고유 SMILES 280,017 개 중 **121,085 개 (43.2 %)** 에서 BindingDB 의
`Ligand InChI Key` 가 그 SMILES 로 RDKit 이 다시 계산한 키와 다릅니다
(`03_standardize_ligands.py` 의 `key_matches_bindingdb`). 쿼리로 세면 169,088 건 (39 %) 입니다.

**입체 정보가 키보다 한 단계 앞에서 사라집니다.** 원본 `BindingDB_All.tsv` (9.0 GB) 의 고유
SMILES 1,438,679 개를 전수로 교차표 낸 결과입니다 (SLURM 8665951, awk, 26 초).

| SMILES 입체 | InChI `/t` | InChI `/b` | 키 평평 | 건수 | 비율 |
| --- | --- | --- | --- | ---: | ---: |
| 없음 | 없음 | 없음 | 예 | 836,205 | 58.1 % |
| **있음** | **없음** | **없음** | **예** | **535,340** | **37.2 %** |
| 있음 | 있음 | 없음 | 아니오 | 57,618 | 4.0 % |
| 있음 | 없음 | 있음 | 아니오 | 5,959 | 0.4 % |
| 있음 | 있음 | 있음 | 아니오 | 1,479 | 0.1 % |
| 그 밖 | | | | 2,078 | 0.1 % |

**키는 BindingDB 자기 `Ligand InChI` 에 충실합니다.** InChI 에 `/t` 나 `/b` 가 있으면 키가
평평하지 않고, 없으면 평평합니다. 어긋나는 행은 1,956 개 (0.14 %) 뿐입니다. 문제는 그 InChI
문자열 자체가 입체 층을 안 들고 있다는 것입니다. 입체 표기가 있는 SMILES 538,543 개 중
479,446 개 (89.0 %) 가 평평한 InChI 를 답니다.

입체를 빼고 맞춰 보면 확인됩니다 (SLURM 8665934, RDKit 2026.03.6 `Chem.RemoveStereochemistry`).

| | 건수 | 비율 |
| --- | ---: | ---: |
| 원래 입체가 없어 양쪽 일치 | 150,419 | 53.7 % |
| **입체를 빼면 일치** | **119,708** | **42.8 %** |
| 입체를 살려야 일치 | 8,513 | 3.0 % |
| SMILES 파싱 실패 | 862 | 0.3 % |
| 어느 쪽도 불일치 | 511 | 0.2 % |

일치율이 **56.8 % → 96.5 %** 로 올라갑니다.

**왜 BindingDB 의 InChI 생성이 입체를 버리는지는 출처를 못 찾았습니다.** 세 가설을 쳤습니다.
출처별 (`curation_source`) 평평 비율은 ChEMBL 39.3 %, US Patent 43.2 %, PubChem 28.1 % 로
**출처 특정이 아닙니다.** InChI 판본도 아닙니다 (입체 SMILES 538,543 개 전부 표준 `InChI=1S/`).
등록 시기는 뭉텅이로 갈립니다 (`BindingDB MonomerID` 600,000 이상 구간은 100 % 평평, 200,000
구간은 62.2 %) 지만 MonomerID 가 시간순이라는 것은 **확인하지 않은 가정**입니다. 웹 검색으로도
BindingDB 특정 설명은 못 찾았습니다. 남은 "왜" 는 BindingDB 문서나 담당자에게 물어야 합니다.

**따라서 `Ligand InChI` 와 `Ligand InChI Key` 두 열은 구조 식별에 쓰지 않습니다.** 온전한
구조 필드는 `Ligand SMILES` 뿐이고, `03_standardize_ligands.py` 가 거기서 만든
`inchikey_curated` 가 우리 식별자입니다.

**InChIKey 라는 형식은 멀쩡합니다.** 블록 셋 중 둘째가 입체층입니다. L-alanine 이
`QNAYBMKLOCPYGJ-UWTATZPHSA-N`, D-alanine 이 `QNAYBMKLOCPYGJ-REOHCLBHSA-N`, 평면이
`QNAYBMKLOCPYGJ-UHFFFAOYSA-N` 입니다. 골격 블록이 같고 입체 블록만 다릅니다. 우리
`inchikey_curated` 236,294 종 중 **102,655 종 (43.4 %) 이 입체 블록을 들고** 있고
(서로 다른 둘째 블록 29,262 종), 표본 6,000 종을 RDKit 이 센 실제 입체중심과 대조했을 때
**진짜 손실은 0 건**입니다 (2026-12-17). 겉보기 손실 13 건은 전부 `|w:14.13|` CXSMILES
물결결합, 곧 원본이 "입체 모름" 이라 적은 분자라 평면 키가 맞습니다. 평면 키 55.7 % 는
애초에 키랄이 아닌 분자입니다. **손실은 BindingDB 의 InChI 생성 단계에서만 일어납니다.**

**쌍 키를 2026-12-17 에 바꿨습니다.** `07_make_queries.py` 의 쌍은 이제
`(inchikey_curated, 서열 해시, 측정 종류)` 이고 `query_id` 도 거기서 나옵니다. 바꾸기 전에
잰 파급은 이렇습니다.

| | 옛 (BindingDB 키) | 새 (큐레이션 키) |
| --- | ---: | ---: |
| 쿼리 | 434,080 | **458,965** (+24,885, +5.7 %) |
| Kd | 72,310 | 75,677 |
| Ki | 361,770 | 383,288 |
| `query_id` 유지 | - | 264,988 (61.0 %) |
| `query_id` 사라짐 | - | **169,092 (39.0 %)** |
| `query_id` 새로 생김 | - | 193,977 |

**쌍이 줄 줄 알았는데 늘었습니다.** 바꾸기 전에는 합쳐지는 쪽만 쟀습니다 (옛 쿼리 둘이 새
쿼리 하나로, 343 그룹). 실제로 지배적인 것은 **갈라지는 쪽**입니다. BindingDB 의 평면 키
하나에 `inchikey_curated` 가 여럿 붙으면 그 쌍이 갈라집니다. 새 파일에서 **BindingDB 키
12,933 종이 큐레이션 키를 2 개 이상** 들고 있고, 가장 심한 하나는 **28 개**를 들고
있었습니다. 곧 서로 다른 분자 28 종의 측정이 한 단백질에 대해 한 쌍으로 뭉쳐 있었고, 그
쌍의 대표값은 28 종에 걸친 중앙값이었습니다. 바꾸기 전 원본 기준 (원본 키, 서열, 측정 종류)
그룹 527,164 개 중 **25,123 개 (4.77 %)** 가 `inchikey_curated` 두 개 이상을 섞고 있었고,
그중 6,147 개는 묶인 리간드들의 pAffinity 가 1.0 p 이상 벌어졌습니다. 그 오염이 이제
풀렸습니다.

합쳐진 쪽 사례도 같은 결함입니다. `FFNTVLAPANJYKY-NNBQYGFHSA-N` 하나에
`FFNTVLAPANJYKY-UHFFFAOYSA-N` 가 붙은 쿼리와 제대로 된 키가 붙은 쿼리가 따로 있었습니다.
같은 분자인데 BindingDB 가 한쪽만 평면 키를 줘서 두 쌍이 된 것입니다.

`inchikey_curated` 가 없어 버린 측정은 2,353 건입니다 (kd 96, ki 2,257). CXSMILES 확장이라
03 이 표준화하지 못한 리간드입니다.

**키 변경은 지문 변경과 한 묶음입니다.** BindingDB 의 평면 키는 거울상 둘을 한 그룹으로
합쳐 두어 라벨에는 나빴지만 분할에는 우연히 안전했습니다. 한 덩어리라 train 과 test 를
가로지를 수 없었기 때문입니다. `inchikey_curated` 는 거울상을 제대로 갈라놓으므로, 입체맹
모델에게는 갈라진 거울상이 여전히 Tanimoto 1.0 입니다. 그래서 같은 날
`features.ligand.include_chirality` 를 켰습니다. 켜면 L-/D-alanine 의 Tanimoto 가
1.0000 에서 **0.7143** 이 됩니다. 실측 규모는 작습니다. 거울상 가족이 train 과 test 로
갈라 앉은 test 쿼리가 `random` 1.53 %, `cold_target` 1.10 %, `temporal` 1.13 %,
`cold_drug` 0.86 %, `cold_both` 0.62 %, `cold_scaffold` 0.32 %,
**`cold_drug_cluster` 0.01 %** 입니다. 클러스터 분할이 이 축도 거의 막습니다.

**남은 것 둘.** 첫째, 골격 수준 불일치 498 건은 이 설명으로 안 덮입니다 (입체를 빼도 1 블록이
다릅니다). 원인 미조사입니다. 둘째, **`scaffold_smiles` 가 입체를 들고 있습니다.** 리간드
277,696 종 중 77,623 종 (28.0 %) 의 Murcko scaffold 에 입체 표기가 있어서, 거울상 한 쌍이
`SCAF0000040` 과 `SCAF0000041` 처럼 서로 다른 scaffold id 를 받습니다. 입체 가족의
45.7 % 가 scaffold id 가 갈립니다. Bemis-Murcko scaffold 는 고리 골격 추상화인데 입체를
들고 있으면 추상화가 아닙니다. 다만 `cold_scaffold` test 에서 실제로 새는 비율은 0.32 %
뿐이라 급하지 않습니다. 고치려면 `03_standardize_ligands.py` 에서 scaffold 의 입체를 벗겨야
하고, 그러면 클러스터 표와 분할이 전부 다시 나옵니다.

### 분할 체계는 이제 하나입니다 (2026-12-17 에 합쳤습니다)

한동안 둘이었습니다. `05_build_split_tables.py` 가 쌍 단위 8 종을, `08_make_splits.py` 가
조건용 7 종을 따로 그었습니다. **정의가 두 벌이던 동안 둘은 조용히 어긋났습니다.** 두 평면에
다 있는 리간드 249,967 개 가운데 `cold_drug` 의 칸이 같은 것은 **43.5 % 뿐이었습니다**
(`data/all/splits/README.md`).

2026-12-17 에 분할을 `08` 한 곳으로 모았습니다.

| | 지금 |
| --- | --- |
| `05_build_split_tables.py` | 쌍 수준 **사실만** 적습니다. 대표값, 퍼짐, 개수, 깃발, 클러스터 id. **분할 열이 없습니다** |
| `08_make_splits.py` | **분할 9 종. 정의가 있는 유일한 곳입니다** |

08 이 막혀 있던 두 칸 (`cold_target_cluster`, `cold_both_cluster`) 도 같은 날 열렸습니다.
쿼리 메타에 `protein_group` 열이 없는 것은 그대로인데 그 열이 필요 없었습니다.
`proteins.fasta` 의 헤더가 `protein_id` 이고 본문이 그 서열이므로, 서열을 정규화해 해시하면
04 의 표로 바로 건너갑니다 (`load_protein_groups`). 그래서 **05 에만 있던 분할이 하나도
남지 않았습니다.**

단위는 여전히 다릅니다. 05 의 쌍 표는 557,177 행 (리간드 × 단백질 × 측정 종류), 08 의 배정표는
458,965 행 (리간드 × 단백질, Kd·Ki 합침) 입니다. 둘을 잇는 것은 `09b_view_08_for_05c.py` 가
만드는 `splits/pairs_08.tsv` 이고, 05c 가 그 view 를 읽어 누출을 잽니다.

**두 트랙이 쓰는 것은 08 뿐입니다.** 씨앗 불일치도 사라졌습니다. 05 가 분할을 만들지 않으므로
씨앗은 `08` 의 42 하나입니다.

### 2 차원 그림을 클러스터로 읽지 마십시오

`05j` 로 쟀습니다. 점마다 가까운 이웃 10 개 중 같은 클러스터인 비율입니다.

| 방법 | 클러스터 | UMAP | t-SNE | PCA |
| --- | --- | --- | --- | --- |
| 우리 (sphere 0.60) | 6,795 | **0.221** | 0.237 | 0.172 |
| Taylor-Butina 0.60 | 6,023 | 0.252 | 0.281 | 0.180 |
| 연결 성분 0.40 | 2,741 | 0.467 | 0.582 | 0.264 |
| 연결 성분 0.95 | 9,207 | 0.033 | 0.040 | 0.037 |
| Bemis-Murcko scaffold | 7,099 | 0.092 | 0.119 | 0.062 |
| UMAP 좌표의 HDBSCAN | 3,174 | 0.609 | 0.414 | 0.129 |

**우리 방법은 0.221 입니다.** 이웃 10 개 중 둘만 같은 클러스터입니다.

이 표를 방법 고르는 데 쓰면 안 됩니다. `log(클러스터 수)` 하나로 회귀하면 **R² = 0.831,
상관 -0.911** 입니다. 83 % 가 클러스터 수입니다. 잔차에서 튀는 것은 UMAP 에서 만든
HDBSCAN (+0.150) 뿐이고 그건 순환입니다.

### 다른 논문과의 비교

`05g` 로 다른 논문의 묶는 방법을 우리 데이터에 돌렸습니다. 리간드 20,000 개 (균일 무작위, 씨앗 0).

| 방법 | 쓴 곳 | 클러스터 | 가장 큼 | test | 0.60 초과 누출 |
| --- | --- | --- | --- | --- | --- |
| sphere 0.60 | 우리, Chung et al. 2026 | 12,788 | 27 | 2,999 | 18.9 % |
| **Butina 0.60** | RUBY 2026 | 12,058 | 67 | 2,998 | **11.8 %** |
| sphere 0.40 | - | 6,679 | 73 | 2,997 | 9.0 % |
| Butina 0.40 | BioXArena 2026 | 5,952 | 228 | 3,000 | 10.0 % |
| 연결 성분 0.40 | Lo-Hi 의 전제 | 3,369 | **10,934** | **210** | 0.0 % |
| 연결 성분 0.95 | PepBenchmark 2026 | 19,778 | 5 | 3,000 | 51.0 % |
| scaffold | CurvFlow-DTA 2026 | 14,304 | 396 | 3,000 | 31.7 % |
| UMAP+HDBSCAN | Guo et al. 2025 | 5,158 | 223 | 2,979 | 15.5 % |

**연결 성분 0.40 이 누출 0 인데 test 가 210 개입니다.** 가장 큰 클러스터가 표본의 절반을
넘어 통째로 train 에 들어갑니다. **Lo-Hi 가 ILP 를 쓰고 분자를 버리는 이유**가 우리
데이터에서 실제로 일어납니다.

단백질 축에서 Chung et al. 의 3-mer Jaccard 0.40 과 우리 MMseqs2 30 % 를 같은 서열
6,625 개에 돌렸습니다. 클러스터가 **4,837 대 3,500** 이고, 3-mer 가 우리 클러스터 695 개를
쪼개고 3-mer 클러스터 76 개가 우리 것 여러 개를 합칩니다. **양쪽 다 있습니다.**

### Butina 구현 검증

`05g` 는 Butina 를 numpy 로 직접 씁니다. RDKit `Butina.ClusterData` 와 맞춰 보았습니다.

| 표본 | 내 클러스터 | RDKit | 같은-클러스터 관계 일치 |
| --- | --- | --- | --- |
| 1,500 | 1,406 | 1,406 | **100.0000 %** |
| 2,000 | 1,808 | 1,807 | 99.9980 % |

한 클러스터 차이는 이웃 수가 같은 분자의 순서를 가르는 방식 차이입니다.

---

## 8. 산출물

| 무엇 | 어디 |
| --- | --- |
| **클러스터 브라우저** (대화형) | https://claude.ai/artifact/BX7MygTakeLVXetx86ArcS · `docs/literature/cluster-browser.html` |
| **클러스터링과 분할 설명** | https://claude.ai/artifact/SLNgF3Fw1qZ2wamWpAsjiB · `docs/literature/clustering-and-splits-explainer.html` |
| **SMILES 큐레이션 + 요약** (공개) | https://claude.ai/artifact/9atruHfJ8FShESWeyV3a8h · `track_curation/benchmark/smiles_curation_explainer.html` |
| 금속 착물 설명 | `track_curation/benchmark/metal_complex_explainer.html` |
| **묶음 안내서** (받는 사람용) | `track_curation/benchmark/file_guide_shared.html` · 묶음 안에도 같이 넣습니다 |
| 폴더 안내서 (작업자용) | `track_curation/benchmark/file_guide.html` |

브라우저에는 리간드 탭의 **클러스터 방법** 선택 상자가 있습니다. 방법을 바꾸면 같은 분자가
같은 자리에 있고 색만 바뀝니다. `볼 분할` 의 `05g 70/15/15` 항목으로 "Butina 로 묶었다면
어느 분자가 test 였을까" 를 볼 수 있습니다.

### 검사기

| 파일 | 하는 일 |
| --- | --- |
| `.scratch/benchmark-curation/check_cluster_browser.py` | 브라우저 페이지의 플랫폼 요건 66 개 |
| `.scratch/benchmark-curation/run_browser_logic.js` | 브라우저 논리 160 개. **페이지에서 스크립트를 직접 읽습니다** |
| `.scratch/benchmark-curation/check_prose.py` | 합쇼체, em-dash, 용어 일관성 |
| `.scratch/benchmark-curation/check_page.py` | **경로를 받는 범용 검사기.** 아무 페이지에나 씁니다 |

하네스가 한때 페이지 대신 따로 뽑아 둔 스크립트 사본을 읽어서 **거짓 통과**가 한 번 났습니다.
지금은 페이지에서 바로 읽습니다. 테스트를 늘릴 때 이 점을 지키십시오.

---

## 9. 커밋되지 않은 것

이 작업은 브랜치 `w09/curation-splits` 에서 **추적되지 않은 상태**로 있습니다.

```bash
git add track_curation/benchmark/05f_cluster_isolation.py \
        track_curation/benchmark/05g_method_comparison.py \
        track_curation/benchmark/05h_merge_browser_methods.py \
        track_curation/benchmark/05i_covmode_compare.py \
        track_curation/benchmark/05j_embedding_agreement.py \
        track_curation/benchmark/05k_scaling_check.py \
        track_curation/benchmark/05l_purge_cost.py \
        track_curation/benchmark/05e_build_browser_data.py \
        docs/BENCHMARK_PIPELINE.md \
        docs/literature/cluster-browser.html \
        track_curation/benchmark/smiles_curation_explainer.html
git commit -m "Compare our clustering and splits against the field, measured on our data"
```

`docs/literature/data/browser_*.json` 은 합쳐서 6.7 MB 입니다. 커밋할지 따로 정하십시오.

---

## 10. 읽은 출처

세션에서 실제로 열어 본 것만 적습니다.

| 출처 | 무엇을 가져왔나 |
| --- | --- |
| [UniProt UniRef 문서](https://rest.uniprot.org/help/uniref) | UniRef50 = MMseqs2, 50 % 동일성, **80 % 겹침, 가장 긴 서열 기준.** 우리 `cluster_50` 과 네 칸이 같습니다 |
| MMseqs2 위키 | `-c 0.8` 의 근거 ("multi domain structure ... preserved"), cov-mode 0 은 full length, 1 은 fragment |
| [Rost 1999, PEDS 12(2):85](https://academic.oup.com/peds/article/12/2/85/1550637) | twilight zone 20-35 %. 30 % 위에서 90 % 가 상동, 25 % 아래에서 10 % 미만 |
| [Rives et al. 2021, PNAS 118:e2016239118](https://doi.org/10.1073/pnas.2016239118) | ESM-1b 는 UniRef50 **클러스터 10 %** 를 빼고 그 클러스터의 서열을 전부 제거. family → superfamily → fold **단계별 보고** 선례 |
| ESM3 프리프린트 부록 A.2.1.2, A.2.1.7 | 묶기 깃발 `--cov-mode 1 -c 0.8`. 분할은 **클러스터가 아니라** 서열 25,000 개 무작위 + 학습 쪽 70 % 숙청 |
| [NVIDIA BioNeMo UniProt 문서](https://docs.nvidia.com/bionemo-recipes/2.0/datasets/uniprot/) | ESM2 의 원본 분할 파일은 공개되지 않았고, 재구현은 "저자가 설명한 방식" 으로 UniRef50 클러스터 0.5 % 를 보류 |
| [Lo-Hi, arXiv:2310.06399](https://arxiv.org/pdf/2310.06399) | Hi-Splitter 는 유사도 그래프를 ILP 로 자르고 분자를 버립니다 (DRD2 1.5 %, HIV 3.8 %) |
| [Guo et al. 2025, J Cheminform](https://link.springer.com/article/10.1186/s13321-025-01039-8) | UMAP 분할이 분포 이동이 가장 큽니다. 그다음 Butina, scaffold, 무작위 |
| [CP for DTI, arXiv:2505.18890](https://arxiv.org/html/2505.18890v1) | GCP, CCP-NC, CCP-FC, CCP-NN 과 MACG. 시은님 Notion 노트 경유 |
| Chung et al. 2026, arXiv:2610.03456 | 리간드 축이 우리와 같음 (ECFP4 2048, sphere exclusion, 0.60). 단백질 축은 3-mer Jaccard 0.40. **NeurIPS 2026 AI4DD 채택** |

### 열지 못한 것

| 출처 | 왜 |
| --- | --- |
| Lin et al. 2023, Science 379:1123 (ESM2) | Cloudflare 403. Europe PMC 비공개 |
| Hayes et al. 2025, Science 387:850 (ESM3) | 같음. 위 인용은 **제 3 자 사이트의 프리프린트 사본**입니다. 논문에 싣기 전 기관 접속으로 맞춰야 합니다 |
| "Train-test splits matter more for evaluation than for performance", J Cheminform 2026 | Springer 로그인. MaxDiss·MinDiss 의 지문과 임계값을 확인하지 못했습니다 |
