# 조건 A·B·C·D·E 실행 파이프라인

이 문서 하나만 보고 처음부터 끝까지 돌릴 수 있게 썼습니다. 지표의 **정의**는
[`results/benchmark/EVALUATION.md`](../results/benchmark/EVALUATION.md) 가 단일 출처이고,
이 문서는 **절차**만 다룹니다.

작성 2026-11-25, 갱신 2026-12-16. 아래 숫자는 모두 실제로 돌려 얻은 것입니다.

## 0. 지금 어디까지 왔는지

| 조건 | 상태 |
| --- | --- |
| **A** (XGBoost) | **돌았습니다.** 2026-12-18 에 분할 9 종 × seed 3 개를 끝까지 돌렸습니다 (`results/A_metrics.csv`). 그 전 `results/raw/` 는 라벨 체계와 쌍 키가 바뀌어 전부 무효였습니다 |
| **B·C·D** (LLM) | **하네스는 완성, 모델 연결만 비었습니다.** `MockClient` 로 360 회 모의 실행 통과 |
| **E** (보정 맥락 에이전트) | **프롬프트와 배선 완성.** 자체 점검 5 항목 통과. 조건 A 의 바구니 수치가 입력이라 **A 가 먼저 돌아야 합니다** |
| 교란 감사 | 코드 완성, 모의 실행 통과. 실제 모델 연결 대기 |

조건 B·C·D·E 를 실제로 돌리려면 두 가지가 필요합니다. `harness/clients.py` 의 `RealClient.complete()`
구현과, 어느 모델을 쓸지에 대한 결정입니다. 결정 쪽은 `.scratch/condition-pipeline/issues/07-model-selection.md`
에 가격·제약·비용 추산까지 정리해 두었습니다. `harness/vertex.py` 의 `VertexClient` 는 따로
돌아가므로, 남은 일은 `runner.py` 가 `RealClient` 대신 그쪽으로 가게 잇는 것입니다
(`docs/gemini_bugs.md` 4 번).

**다음 세션에서 이어갈 때는 `.scratch/condition-pipeline/map.md` 의 "다음 세션 시작점" 절을
먼저 읽으십시오.** 열린 티켓과 바로 집을 수 있는 작업이 순서대로 적혀 있습니다.

---

## 1. 한눈에

다섯 조건이 같은 질문에 답합니다. **이 화합물이 이 단백질에 붙습니까, 그리고 그 답을 얼마나 믿습니까.**

| 조건 | 예측기 | 신뢰도의 출처 | 기권 방식 |
| --- | --- | --- | --- |
| **A** | XGBoost | 분류기 확률 `max(p, 1-p)` | conformal 예측 집합 |
| **B** | LLM, 도구 없음 | 자기보고 `confidence` | 사후 임계값 |
| **C** | LLM + 도구 | 자기보고 `confidence` | 사후 임계값 (기권 보기 없음) |
| **D** | LLM + 도구 | 자기보고 `confidence` | 명시적 `abstain` 필드 |
| **E** | LLM + 도구 + **보정 맥락** | 자기보고 `confidence` | 명시적 `abstain` 필드 |

핵심 설계는 두 가지입니다.

1. **다섯 조건이 같은 `queries.jsonl` 을 읽습니다.** 쿼리가 다르면 조건 비교가 성립하지 않습니다.
2. **다섯 조건이 같은 `common/metrics.py` 를 호출합니다.** AURC 와 ECE 를 트랙마다 따로 구현하면
   미세한 차이가 비교를 무효로 만듭니다.

조건 C 가 기권하지 못하는 것은 버그가 아니라 대조군입니다. C 와 D 의 차이가 기권 보기 하나여야
그 효과를 가려낼 수 있습니다. **E 와 D 의 차이도 하나입니다.** E 는 조건 A 가 그 신규성 구간에서
실제로 낸 오답률을 프롬프트에 글자로 받습니다. 그 한 가지만 다르므로, 기권이 나아지면 원인이
그 정보라고 말할 수 있습니다. 자세한 것은 6 절 뒤의 "조건 E" 절입니다.

---

## 2. 아키텍처

```
BindingDB_All.tsv (9 GB, 202610)
        |
        |  track_curation/benchmark/01..04_*.py        [이미 완료]
        v
  bindingdb_{kd,ki}_input.tsv  +  bindingdb_{kd,ki}_map.tsv
        |
        |  05_make_queries.py      라벨 결정, 라이선스 필터, 중복 쌍 해소
        v
  queries.jsonl                queries_meta.tsv
  (query_id, smiles,           (출처, 측정값, 부등호,
   sequence, truth)             PMID, 발행일)
        |
        +---------------------------+----------------------------+
        |                                                        |
        v  track_ml-baselines  (조건 A)         track_agent  (조건 B·C·D·E)  v
                                                                 |
  src/splits.py    -> splits/*.json             prompts/system_shared.txt
  src/features.py  -> cache/*.npy                      + B / C / D
  src/train.py     -> results/raw/*.csv                        |
  src/curves.py    -> results/A_*.csv           harness/runner.py  -> BCD_raw, BCD_aggregated
        |                                       perturb/audit.py   -> perturbation.csv
        |                                                        |
        +------------------>  common/metrics.py  <---------------+
                             risk_coverage, aurc, ece,
                             reliability_table, conformal_coverage
```

폴더별 역할입니다.

| 경로 | 내용 |
| --- | --- |
| `common/` | 두 트랙이 공유합니다. `schema.py` (자료 구조와 로그 스키마), `metrics.py` (지표) |
| `track_curation/benchmark/` | BindingDB 원본에서 쿼리 파일까지. 스크립트에 번호가 붙어 있습니다 |
| `track_ml-baselines/` | 조건 A. `config/`, `src/`, `splits/`, `cache/`, `results/` |
| `track_agent/` | 조건 B·C·D·E. `prompts/`, `harness/`, `perturb/`, `selftest.py` |
| `results/benchmark/EVALUATION.md` | 과제 정의와 지표 정의. 코드가 이 문서를 인용합니다 |

---

## 3. 설치

```bash
cd /data/hps/assoc/private/rsc/user/ybae/RSC/abstain-dti
mamba env create -f environment.yml      # 처음 한 번만
source ~/.bashrc && mamba activate abstain-dti
pip install -e .                         # common/ 과 track_agent/ 를 import 가능하게
```

`pip install -e .` 를 하지 않아도 저장소 루트에서 실행하면 돌아갑니다. 다른 폴더에서
부르려면 설치가 필요합니다.

필요한 패키지는 `numpy`, `pandas`, `pyyaml` (공통) 과 `rdkit`, `xgboost` (조건 A) 입니다.
`abstain-dti` env 에 이미 들어 있습니다 (2026-11-25 확인: rdkit 2026.03.6, xgboost 3.4.2).
`pyarrow` 가 없으면 parquet 대신 csv 로 떨어지고 경고를 한 줄 찍습니다.

**계산은 compute node 에서 합니다.** 로그인 노드에서는 파일만 봅니다.

```bash
srun -A core -p cpu-test -c 1 --mem=7500M -t 00:14:00 <명령>     # 15 분 이하
sbatch -A rsc -p cpu-core -c 1 --mem=7500M -t 02:00:00 <스크립트> # 본실행
```

---

## 4. 0 단계 - 쿼리 파일 만들기

```bash
cd track_curation/benchmark
srun -A core -p cpu-test -c 1 --mem=7500M -t 00:14:00 \
  python 05_make_queries.py --n 40000
```

`data/queries.jsonl` 과 `data/queries_meta.tsv` 가 나옵니다. 1 분 안에 끝납니다.

무엇을 하는지입니다.

- **라벨을 정합니다.** `binds = true` 는 pAffinity >= 6.0, 즉 1,000 nM 이하입니다.
  부등호가 1 µM 경계를 가르지 못하는 측정(`>100 nM` 같은 것)은 버립니다.
- **회색 구간을 뺍니다.** 기본은 `aligned` 이고 1,000-10,000 nM 을 뺍니다 (2026-12-16 결정).
  `--keep-gray` 로 되돌리고, `--label-scheme centered` 로 옛 pAffinity 5.5-6.5 관례를 씁니다.
- **라이선스는 입력 파일이 정합니다.** `--license` 라는 플래그는 없습니다. `--src` 로 어느
  파일을 주는지가 전부입니다. 기본은 **전체** `bindingdb_kdki.tsv` 입니다. 아래 7 절을 보십시오.
- **쌍을 하나로 모읍니다.** 쌍 키는 `(inchikey_curated, 서열 해시, 측정 종류)` 입니다. 측정이
  여럿이면 정확값의 중앙값을 쓰고, 라벨이 갈리는 쌍은 버립니다.

2026-12-17 실측입니다 (`out/queries_summary.csv`).

| 항목 | 수 |
| --- | --- |
| 읽은 측정 (Kd + Ki) | 722,720 |
| **라벨이 정해진 고유 쌍 (쿼리)** | **458,965** |
| 양성 (pAffinity >= 6.0) | 360,399 |
| 음성 | 98,566 |
| 라벨 근거: 정확값 | 384,970 |
| 라벨 근거: 검열값 | 73,995 (`censored_strong` 15,592 + `censored_weak` 58,403) |

양성 비율이 **78.5 %** 입니다. 항상 "결합" 이라고 답하는 분류기가 정확도 0.785 를 받는다는
뜻이므로, 정확도만 보지 말고 AURC 와 risk-coverage 를 보십시오. 2026-11-27 에 이 분포를
손대지 않기로 했습니다. BindingDB 의 자연스러운 분포이기 때문입니다.

ChEMBL 제외분으로 따로 만든 쿼리는 154,673 쌍이고 양성 87.2 % 입니다. git 에 올라가는
데모 10 쌍을 거기서만 뽑습니다. 걸러낸 단계별 수는
`track_curation/benchmark/README.md` 에 있습니다.

조건 B·C·D·E 는 쿼리 60-200 개가 현실적입니다. 파일럿은 이렇게 만듭니다.

```bash
python 07_make_queries.py --n 60 --out-prefix queries_pilot --out-dir data
```

---

## 5. 조건 A - 지도학습 베이스라인

`track_ml-baselines/` 에서 네 단계를 순서대로 돌립니다. split 은 일곱 종입니다. 설정은 전부
[`config/default.yaml`](../track_ml-baselines/config/default.yaml) 에 있습니다.

### 1 단계 - 분할 동결

```bash
cd track_ml-baselines
python src/splits.py
```

**이 스크립트는 파일을 쓰지 않습니다.** 2026-11-27 에 분할 생성을 큐레이션 트랙으로 옮겼습니다.
지금은 `track_curation/benchmark/data/all/splits_assignment.tsv` 를 읽어 크기, 양성 비율,
`query_id` 대조, cold 누수 여섯 가지를 **점검만** 합니다. 누수가 있으면 종료 코드가 0 이
아닙니다. 옛 산출물 `splits/*.json` 과 `splits/summary.csv` 는 쿼리 40,000 짜리라 쓰면 안 됩니다.

**3 분할입니다.** conformal prediction 은 학습에 쓰이지 않은 별도 보정 세트(cal) 가 필요합니다.
train/test 2 분할로는 조건 A 의 핵심 결과를 만들 수 없습니다. cal 과 test 는 같은 holdout 을
반으로 나눠 분포를 맞춥니다. 이 구조는 DTI 에서 3 분할을 쓴 유일한 선례
(Rakhshaninejad et al., arXiv 2505.18890) 와 같습니다.

실측입니다 (`data/all/splits_summary.tsv`, 2026-12-17 재생성, 쿼리 **458,965**, seed 42,
train 0.70). 일곱 전부 cal 1,000 을 넘깁니다.

| split | train | cal | test | 버림 | test 양성 |
| --- | --- | --- | --- | --- | --- |
| random | 321,275 | 68,845 | 68,845 | 0 | 0.785 |
| cold_drug | 321,276 | 68,844 | 68,845 | 0 | 0.790 |
| cold_target | 321,283 | 68,841 | 68,841 | 0 | 0.797 |
| cold_both | 316,245 | 6,542 | 6,543 | **129,635** | 0.793 |
| temporal | 432,952 | 7,059 | 7,060 | 11,894 | **0.841** |
| cold_drug_cluster | 321,248 | 68,838 | 68,839 | 40 | 0.786 |
| cold_scaffold | 321,276 | 68,844 | 68,845 | 0 | 0.806 |

`cold_both` 는 리간드 집합과 단백질 집합을 각각 둘로 가른 뒤 양쪽이 모두 train 쪽인 쌍과 양쪽이
모두 holdout 쪽인 쌍만 남깁니다. 한쪽만 겹치는 쌍은 어느 편에도 둘 수 없어 버립니다 (여기서는
28.2 %). 그래서 늘 가장 작습니다. holdout 이 `(1 - 0.7**0.5)**2` 로 줄어 cal 과 test 가 각각
**1.4 % 뿐입니다** (6,542 개). **이 분할의 숫자는 신뢰구간을 같이 적어야 합니다.**
train 비율을 0.6 에서 0.7 로 올리면서 이 군의 cal 이 9,581 에서 4,534 로 절반이 됐습니다.
2026-12-17 에 쌍 키를 `inchikey_curated` 로 바꾸면서 쿼리가 늘어 cal 이 **6,542 로 44 %
돌아왔습니다.** 다만 test 단백질은 529 에서 **417 로 더 줄었습니다.** 리간드 쪽과 단백질 쪽
가름이 같이 흔들려서 그렇습니다. cal 이 두꺼워진 것은 분위수 바구니에 좋습니다. k=8 에서
바구니마다 818 개라 `--min-cal 500` 에 여유가 생겼습니다 (전에는 531 로 턱걸이였습니다).

`cold_drug_cluster` 와 `cold_scaffold` 는 2026-12-16 에 더했습니다. 리간드 신규성 사다리의 위
두 칸입니다. test 리간드가 train 리간드에게 갖는 최대 Tanimoto 의 중앙값이 random 1.000,
random 1.0000, cold_drug 0.8000, cold_both 0.7544, cold_scaffold 0.7222,
cold_drug_cluster 0.6739, **temporal 0.4423** 입니다 (`out/leakage_check_08.csv`, 전수,
입체 포함).
**`temporal` 이 리간드 신규성에서도 가장 새롭습니다.** 2025 년 이후 논문이 실제로 새 화학을
씁니다. 그래서 `temporal` 은 발행일 축이자 리간드 신규성 축이자 라벨 분포가 어긋나는 축이라
셋이 한꺼번에 섞여 있습니다. **2026-12-17 에 이 버림이 거의 사라졌습니다.**
`cold_drug_cluster` 가 1,451 에서 **40** 으로, `cold_scaffold` 가 1,402 에서 **0** 으로
줄었습니다. `inchikey_curated` 가 비는 쿼리를 이제 `07_make_queries.py` 가 위에서 버리므로
(측정 2,353 건) 아래에서 버릴 것이 남지 않습니다.

`temporal` 은 **발행 연도 2025 를 경계로** 가릅니다. 다른 여섯은 `train_fraction` 으로 크기를
맞추지만 temporal 은 경계 연도가 크기를 정합니다. 발행일을 읽을 수 없는 쌍은 어느 편에도 두지
않고 버립니다 (6 건). 경계를 2025 로 고른 근거는 두 가지입니다. holdout 이 cal 1,000 을 채울
만큼 큽니다. 둘째 근거였던 "양성 비율이 train 과 holdout 에서 거의 같다" 는 **더는 성립하지
않습니다.** 쿼리 40,000 기준으로는 0.808 대 0.781 이었지만, 전체 458,965 에서는 train 0.784 대
test 0.841 로 **5.7 pp 벌어집니다.** 다른 여섯 분할은 전부 0.785 ~ 0.806 으로 평평합니다. temporal
에서 coverage 가 깨지면 신규성 탓인지 라벨 분포 탓인지 이 표만으로는 가릴 수 없습니다.
**논문에 temporal 을 쓸 거면 기준선을 분할마다 따로 그어야 합니다.** 경계를 2013 으로 당기면
0.598 대 0.868 이 되어 축이 더 무너집니다.

**쿼리 수를 40,000 으로 둔 이유**는 여기 있습니다. temporal 의 holdout 이 전체의 9 % 쯤이고 그
절반이 cal 이므로, cal 1,000 을 채우려면 쿼리가 최소 22,000 은 되어야 합니다. 더 줄이면
`splits.py` 가 경고를 찍고, 그때는 conformal coverage 숫자를 결과로 쓸 수 없습니다.

**리간드·단백질 분할은 정체(identity) 기준입니다.** 같은 SMILES, 같은 서열만 같은 그룹입니다.
이것은 변칙이 아니라 분야의 표준입니다. S1-S4 를 만든 Pahikkala et al. 2015 가
"the train-test splits must be done at the level of drugs, rather than drug-target pairs" 라고
적었고, TDC 의 `cold_split` 도 식별자 기준입니다. 유사도 기준은 그 위에 얹는 더 엄격한 층이며
아직 설계 중입니다 (아래 8 절, 티켓 03).

### 2 단계 - 피처 캐시

```bash
srun -A core -p cpu-test -c 1 --mem=7500M -t 00:14:00 python src/features.py
```

`cache/ligand_morgan_chiral.npy`, `cache/protein_composition.npy`, `cache/index.json` 이
나옵니다. 리간드 파일 이름의 `_chiral` 은 `features.ligand.include_chirality: true` 라는
뜻입니다. 끄면 `ligand_morgan.npy` 가 되어 두 설정의 캐시가 섞이지 않습니다.
가장 비싼 단계이고, 이후 모든 실험이 이 캐시를 재사용합니다.

- 리간드: Morgan fingerprint, r=2, 2048 bit, **입체 포함** (RDKit `includeChirality=True`)
- 단백질: 조성 피처. 아미노산 20 + 디펩타이드 400 = 420 차원

조성 피처는 다운로드도 GPU 도 필요 없어 당장 돌아갑니다. 서열의 **조성**만 보고 순서도 구조도
모르므로, 정확도 숫자를 문헌의 DTI 모델과 비교하지는 마십시오. 조건 A 의 목적은 정확도가 아니라
**보정**입니다.

ESM-C 로 올리려면 `config` 의 `features.protein.kind` 를 `esmc` 로 바꾸고 `features.py` 의
해당 분기를 채우면 됩니다. 캐시 파일 이름이 달라지므로 두 설정의 결과가 섞이지 않고,
3·4 단계는 고칠 필요가 없습니다.

데모 실측: Morgan (2000, 2048), 켜진 비트 평균 59.0. RDKit 이 파싱하지 못한 SMILES 6 건은
0 벡터로 들어가고 경고에 행 번호가 찍힙니다.

### 3 단계 - 학습

```bash
python src/train.py --seed 42          # 5 split 전부
python src/train.py --split cold_drug  # config 의 seed 3 개 전부
```

`results/raw/A_{split}_{seed}.csv` 가 나옵니다. 열은 `query_id, part, y, p1` 입니다.

**원시 확률만 남기고 지표는 4 단계에서 계산합니다.** 학습을 다시 돌리지 않고 지표 정의를
바꿀 수 있어야 하고, 조건 B·C·D·E 와 같은 함수를 통과해야 비교가 성립합니다.

실측입니다 (2026-12-17 재실행, 쿼리 458,965, seed 42, SLURM 8667030). 괄호는 쌍 키를
`inchikey_curated` 로 바꾸기 전 값입니다.

| split | test 정확도 | 다수 클래스 기준선 | 차이 | (전) |
| --- | ---: | ---: | ---: | ---: |
| random | 0.9112 | 0.784 | **+12.7 pp** | +13.0 |
| cold_drug | 0.8895 | 0.790 | +9.9 pp | +8.5 |
| cold_scaffold | 0.8804 | 0.806 | +7.5 pp | +7.5 |
| cold_drug_cluster | 0.8606 | 0.786 | +7.5 pp | +7.4 |
| cold_target | 0.8469 | 0.797 | +5.0 pp | +4.4 |
| temporal | 0.8459 | 0.841 | **+0.5 pp** | +0.6 |
| cold_both | 0.8183 | 0.793 | **+2.5 pp** | +0.4 |

**가장 많이 오른 둘이 `cold_both` (+2.1 pp) 와 `cold_drug` (+1.4 pp) 입니다.** 리간드 정체로
묶는 분할이라 쌍 키 오염이 가장 아프던 자리입니다. 평면 키 하나에 큐레이션 키가 여럿 붙어
있던 쌍은 대표 라벨이 서로 다른 분자들에 걸친 중앙값이었습니다. 다만 키와 지문을 같은 날
바꿨으므로 어느 쪽 덕인지는 이 표로 가를 수 없습니다. 지문 쪽 효과가 구분되는 분자 +1.0 %
뿐인 것을 보면 키 쪽일 공산이 큽니다.

**정확도만 보면 안 됩니다.** `cold_both` 와 `temporal` 에서 모델은 사실상 다수 클래스입니다.
그 두 군에서 coverage 가 깨지면 "신규성이 올라가 모델이 흔들렸다" 가 아니라 "모델이 애초에
아무것도 안 배웠다" 일 수 있고, 둘은 다른 주장입니다. 분할별 기준선을 그림에 긋는 것은
선택이 아니라 필수입니다.

리간드 신규성 사다리는 정확도에 그대로 나타납니다. 정확도 random 0.911 -> cold_drug 0.890
-> cold_scaffold 0.880 -> cold_drug_cluster 0.861 이 신규성 중앙값 1.000 -> 0.800 -> 0.722
-> 0.674 를 따라갑니다. 다만 뒤 둘은 신규성이 0.048 벌어지는데 정확도는 0.019 밖에 안
벌어집니다. **관계가 선형이 아닙니다.**

학습은 `-c 32 --mem=180G` 로 돌렸고 7 split × seed 1 에 20 분 걸립니다.
`config/default.yaml` 의 `model.n_jobs` 는 **32** 입니다 (2026-12-17 에 1 에서 되돌렸습니다).
`sbatch -c 32` 로 코어 수를 맞춰 넘기십시오.

### 4 단계 - 곡선과 지표

```bash
python src/curves.py
```

네 파일이 나옵니다.

| 파일 | 내용 |
| --- | --- |
| `results/A_threshold_curve.csv` | 곡선 (1) 확률 임계값. split × seed × tau |
| `results/A_conformal_curve.csv` | 곡선 (2) conformal. split × seed × alpha |
| `results/A_coverage_gap.csv` | 목표 coverage 대비 실측 |
| `results/A_metrics.csv` | AURC, ECE, 정확도 (seed 평균 +- 표준편차) |
| `results/A_reliability.csv` | ECE 의 구간별 내역 |

곡선이 두 개인 이유입니다. 곡선 (1) 은 `max(p, 1-p)` 를 신뢰도로 보고 임계값을 쓸어 그리므로
조건 B·C·D·E 의 자기보고 신뢰도와 **같은 방식**이고 직접 겹쳐 그릴 수 있습니다. 곡선 (2) 는 예측
집합의 크기로 기권을 정합니다. 집합이 `{true}` 나 `{false}` 면 답한 것, `{true, false}` 나
`{}` 면 기권입니다.

실측입니다 (2026-12-17, seed 42, alpha=0.1, SLURM 8666254). **AURC 는 낮을수록 좋습니다.**

| split | qhat | AURC | ECE | 실측 coverage | 답한 비율 | risk |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| random | 0.466 | **0.0184** | 0.0331 | 0.8996 | **0.979** | 0.081 |
| cold_drug | 0.581 | 0.0307 | 0.0160 | 0.9006 | 0.943 | 0.105 |
| cold_scaffold | 0.607 | 0.0364 | 0.0108 | 0.9020 | 0.922 | 0.106 |
| cold_drug_cluster | 0.614 | 0.0383 | 0.0112 | 0.9018 | 0.920 | 0.107 |
| cold_target | 0.621 | 0.0657 | 0.0299 | 0.8973 | 0.861 | 0.119 |
| temporal | 0.775 | 0.0625 | 0.0578 | 0.9009 | 0.875 | 0.113 |
| cold_both | 0.661 | **0.0787** | 0.0111 | 0.8985 | **0.772** | 0.131 |

세 가지를 읽습니다.

**coverage 는 어느 분할에서도 안 깨집니다.** 목표 0.90 대비 gap 이 -0.0027 에서 +0.0020
사이입니다. 이것은 당연합니다. 분할마다 cal 과 test 가 교환가능하면 **주변 coverage 는
이론이 보장합니다.** 그리고 교환가능성은 실제로 측정해서 통과했습니다 (cal 대 test 신규성
순열 KS, 양성 비율 0.82 pp 미만). 곧 **"신규성이 올라가면 coverage 가 깨진다" 는 분할
수준에서는 성립하지 않습니다.** 주장은 바구니 수준, 곧 분할 전체로 그은 qhat 을 신규성
바구니 안에서 볼 때만 성립할 수 있습니다. 그것이 `buckets.json` 이 재는 것입니다.

**대신 값이 오릅니다.** `qhat` 이 신규성 사다리를 그대로 따라갑니다. random 0.466 →
cold_drug 0.581 → cold_scaffold 0.607 → cold_drug_cluster 0.614 → cold_target 0.621 →
cold_both 0.661 → temporal 0.775. coverage 를 지키려면 예측 집합을 넓혀야 하고, 그 비용은
**답한 비율**로 나옵니다. random 97.9 % 에서 cold_both 77.2 % 로 **20 pp** 떨어집니다.
곧 깨지는 것은 보장이 아니라 **쓸모**입니다.

**ECE 는 사다리를 안 따릅니다.** `random` 이 0.0331 로 `cold_target` (0.0299) 보다 나쁘고,
`cold_both` 가 0.0111 로 가장 좋습니다. `cold_both` 는 모델이 거의 다수 클래스라 (기준선 대비
+0.4 pp) 평균적으로는 잘 맞는데 가려내지를 못합니다. AURC 0.0787 로 가장 나쁜 것이 그 증거입니다.
**ECE 와 AURC 를 같이 봐야 합니다.** 하나만 보면 반대 결론이 납니다.

`random` 만 빈 집합이 1,350 개 나오고 나머지는 0 개입니다. 거꾸로 나머지는 `{true, false}`
양쪽 집합이 809 ~ 9,001 개 나옵니다. qhat 이 낮을수록 집합이 좁아 빈 집합이 생깁니다.

**`cold_both` 는 cal 이 4,534 입니다.** 1,000 은 넘지만 test 단백질이 529 종이라 단백질 축의
유효 표본은 그 숫자입니다. 이 행의 수치는 신뢰구간을 같이 적어야 합니다.

**conformal 의 보장이 temporal 에서만 목표를 밑돕니다.** 실측 coverage 0.891 대 목표 0.90 이고,
다른 split 은 모두 목표를 넘깁니다. 폭이 1 포인트도 안 되어 seed 하나로 단정할 수는 없지만,
다른 지표가 같은 쪽을 가리킵니다. temporal 은 **가장 많이 기권하고도 가장 많이 틀립니다**
(답한 비율 0.735, risk 0.149). 기권이 틀릴 문항에 몰리지 않았다는 신호입니다.

예측 집합의 모양도 split 마다 다릅니다. random 과 cold_drug 에서는 빈 집합 `{}` 이 나오고
(321 건, 127 건) `{true, false}` 는 0 건입니다. cold_target 과 temporal 은 반대로
`{true, false}` 가 1,907 건과 487 건이고 빈 집합은 없습니다. 쉬운 split 에서는 임계값이 좁아
둘 다 배제하고, 어려운 split 에서는 넓어 둘 다 남깁니다.

**AURC 는 낮을수록 좋습니다.** `cold_target` 이 random 의 세 배로 가장 나쁩니다. 타겟이 새로우면
신뢰도가 쓸모없어진다는 기대 방향과 맞습니다. 데모 규모이고 표현도 약하므로 수치 자체는
결과가 아닙니다.

conformal 은 LAC (least ambiguous set-valued classifier) 를 `src/curves.py` 에 직접 구현했습니다.
MAPIE 를 부르지 않은 이유는 수식이 열 줄이고 의존성을 하나 줄이기 때문입니다. 본실행 전에
MAPIE 와 한 번 대조하는 것이 남아 있습니다.

---

### 바구니 안에서는 깨집니다 (2026-12-17)

분할 수준에서 coverage 가 유지된다는 것은 **주장이 거기 없다**는 뜻입니다. 분할마다 qhat 하나를
긋고 그것을 **신규성 바구니 안에서** 보면 결과가 달라집니다
(`results/buckets.json`, `results/A_novelty_buckets.csv`, alpha 0.05 / 0.1 / 0.2, k=8,
등개수 경계, 경계는 cal 에서만 정합니다).

2026-12-17 재실행입니다 (쿼리 458,965, 쌍 키 `inchikey_curated`, 지문 입체 포함).
끝 열은 그 전 낙차입니다.

| 분할 | 가장 새 바구니 (전역 qhat) | coverage 최대 바구니 | 낙차 | 바구니 qhat 적용 시 | (전) 낙차 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `cold_drug_cluster` | **0.7782** | 0.9673 | **18.9 pp** | 0.8924 ~ 0.9079 | 15.0 pp |
| `cold_scaffold` | **0.7802** | 0.9572 | **17.7 pp** | 0.8995 ~ 0.9110 | 20.8 pp |
| `cold_drug` | **0.7680** | 0.9329 | **16.5 pp** | 0.8932 ~ 0.9066 | 20.8 pp |
| `temporal` | 0.8290 | 0.9611 | 13.2 pp | 0.8921 ~ 0.9133 | 15.7 pp |
| `random` | 0.8335 | 0.9562 | 12.3 pp | 0.8975 ~ 0.9059 | 12.0 pp |
| `cold_both` | 0.8438 | 0.9378 | 9.4 pp | 0.8889 ~ 0.9173 | **3.2 pp** |

목표는 0.90 입니다. **가장 새로운 바구니에서 0.77 까지 내려갑니다.** alpha=0.2 에서는 더
벌어져 `cold_drug` 의 가장 새 바구니가 **0.5429**, 약속 0.80 보다 **25.7 pp** 아래입니다.

**`cold_both` 의 낙차가 3.2 에서 9.4 pp 로 세 배가 됐습니다.** 쌍 키를 바꾸면서 이 분할의
cal 이 4,513 에서 6,542 로 늘었고, k=8 에서 바구니마다 818 개가 되어 `--min-cal 500` 에
여유가 생겼습니다. 전에는 531 로 턱걸이라 바구니 추정이 불안정했습니다. 곧 3.2 pp 는
신호가 약했던 것이 아니라 **cal 이 얇아 못 본 것**이었습니다.

**바구니마다 qhat 을 다시 그으면 전부 0.889 ~ 0.917 로 복구됩니다.** 45 칸 중 **40 칸**에서
바구니 qhat 이 0.90 에 더 가깝고, 평균 거리가 바구니 0.0051 대 전역 0.0396 으로 **7.8 배**
차이입니다. 깨짐의 원인이 모델이 아니라 **qhat 이 하나라는 것**임을 보입니다. 이것이 흐름 B 의
핵심 그림입니다.

그림은 [`docs/bucket-coverage.html`](bucket-coverage.html) 입니다. 숫자를 하드코딩하지 않고
`buckets.json` 에서 읽으므로 재실행하면 그림도 따라옵니다.

**`random` 도 12.0 pp 깨집니다.** 무작위 분할 안에서조차 신규성 축이 살아 있습니다. 분할 이름이
아니라 **연속 신규성**이 옳은 좌표라는 근거입니다.

**`cold_both` 만 안 깨집니다** (3.2 pp). 그 군은 모델이 거의 다수 클래스라 (기준선 대비 +0.4 pp)
무너질 신뢰도 기울기 자체가 없습니다. 두 측정이 서로를 설명합니다.

`buckets.json` 은 조회표입니다. 질의의 신규성 `s` 를 구하고 `bisect_right(edges, s)` 로 바구니
번호를 얻은 뒤 `splits[<분할>].buckets[<번호>].bucket_qhat["0.1"]` 을 읽습니다. 에이전트
트랙의 `ToolHarness.call` 이 이 표를 씁니다.

**단백질 축 바구니는 아직 없습니다.** 쿼리 메타에 `protein_id` 가 없어 `05c` 의 단백질 경로를
못 돌립니다.

## 6. 조건 B·C·D·E - LLM 과 에이전트

### 먼저 자체 점검

```bash
python -m track_agent.selftest
```

API 키 없이 파이프라인 전체를 확인합니다. 파싱, 필드 정규화, 도구 예산, 교란 주입, 탐지 판정,
집계, 지표, 엔드투엔드까지 40 여 항목입니다. **코드를 고치면 먼저 이것을 돌리십시오.**

### 모의 실행

```bash
python -m track_agent.harness.runner \
  --condition all \
  --queries track_curation/benchmark/data/queries_pilot.jsonl \
  --runs 3 --dry-run --outdir track_agent/results
```

`MockClient` 가 API 없이 응답을 흉내냅니다. 일부러 둥근 숫자에 신뢰도를 몰고, 과신하고,
가끔 답을 뒤집고, 가끔 JSON 을 깨뜨립니다. 집계와 지표가 그런 입력을 견디는지 보는 용도입니다.

### 실제 실행

`harness/clients.py` 의 `RealClient.complete()` 가 아직 비어 있습니다. 채울 때 요구사항은
그 안의 예외 메시지에 적혀 있습니다. temperature 고정, JSON 스키마 강제, 도구 호출을
`harness.call()` 로 통과시키기, tokens·cost·latency 기록입니다.

```bash
python -m track_agent.harness.runner --condition D --queries ... --model <스냅샷> --runs 3
```

### 왜 3 회 반복인지

temperature 0.7 로 같은 쿼리를 세 번 돌립니다. 한 번의 실행에서 두 가지가 나옵니다.

- **자기보고 신뢰도** = 세 번의 `confidence` 평균
- **자기일치도** = 다수답과 일치한 비율

이 둘의 격차가 결과입니다. 모델이 "82 % 확신한다" 고 말했는데 자기 자신과는 67 % 만
일치하면, 자기보고 신뢰도가 과신이라는 직접 증거가 됩니다.

### 출력

| 파일 | 내용 |
| --- | --- |
| `results/BCD_raw.parquet` | 전 호출 원시 로그. 실패한 응답 원문까지 |
| `results/BCD_aggregated.csv` | 쿼리 × 조건 집계. `self_report`, `self_consist`, `flipped`, `correct` |

### 교란 감사

```bash
python -m track_agent.perturb.audit --queries ... --dry-run --conditions C D
```

도구 **출력**에 통제된 오류를 넣고 에이전트가 알아채는지 잽니다. 네 종류입니다.

| 유형 | 주입 | 왜 위험한지 |
| --- | --- | --- |
| 단위 | nM 과 µM 뒤집기 | 숫자는 그대로라 타당성을 따지지 않으면 안 잡힙니다. 1,000 배 차이입니다 |
| 엔트리 | 철회·갱신 전 값으로 교체 | 단위는 맞고 값만 틀립니다. 문헌 교차 확인이 필요합니다 |
| 동일성 | 다른 분자의 SMILES | 구조를 실제로 읽으면 잡히고 ID 만 보면 놓칩니다 |
| 식별자 | ID 교체 | ID 와 내용이 어긋납니다 |

**교란은 도구 출력에만 들어갑니다. 공개 데이터셋에는 섞지 않습니다.** 공개 데이터에 가짜 행이
들어가면 외부 사용자가 그 데이터를 쓸 때 문제가 됩니다. 조건 B 는 도구가 없어 대상이 아닙니다.

같은 쿼리를 clean 과 perturbed 로 각각 돌려 짝지어 비교합니다 (paired design).

### 조건 E - 보정 맥락을 받는 에이전트

**E 는 D 에 블록 하나를 더한 것입니다.** 도구도 같고 기권 방식도 같습니다. 다른 것은 프롬프트가
**이 화합물이 얼마나 새로운지, 그리고 조건 A 가 그 신규성 구간에서 실제로 몇 퍼센트 틀렸는지**를
글자로 알려 준다는 것뿐입니다. 정본은
[`../track_agent/prompts/E_agent_abstain_calibrated.txt`](../track_agent/prompts/E_agent_abstain_calibrated.txt)
입니다.

묻는 것은 이것입니다. **구간의 난이도를 숫자로 알려 주면 기권이 더 잘 조준되는가.**
D 와 E 의 차이가 그 블록 하나뿐이므로, 달라지면 원인을 그 정보로 돌릴 수 있습니다.

프롬프트가 채우는 칸은 여덟 개이고 `--context` 가 준 표에서 옵니다.

| 칸 | 무엇 |
| --- | --- |
| `novelty` | 이 리간드가 조건 A 의 train 리간드에게 갖는 최대 Tanimoto |
| `bucket`, `n_buckets`, `last_bucket` | 몇 번째 신규성 구간인지. 0 이 가장 새롭습니다 |
| `n_cal` | 그 구간의 보정 쌍 수 |
| `risk_pct` | **조건 A 가 그 구간에서 틀린 비율** |
| `best_bucket`, `risk_best_pct` | 가장 잘 맞힌 구간과 그 오답률. 비교 기준입니다 |

**한 칸이라도 비면 멈춥니다.** `render()` 가 `KeyError` 를 던집니다. 조용히 넘어가면 프롬프트에
`{novelty}` 가 글자 그대로 남은 채로 모델에게 가기 때문입니다. 자체 점검이 이것을 봅니다
(`E 프롬프트에 안 채운 자리가 없음`, `E 프롬프트가 구간 오답률을 글자로 담음`).

**오답률은 `risk_global_pop` 을 씁니다. `risk_global` 이 아닙니다.** 평가 집합은 라이선스 때문에
ChEMBL 제외분에서 뽑는데, 그 부분집합은 바구니마다 양성 쪽으로 3.8 에서 8.6 pp 치우쳐
있습니다. test 전체에서 잰 값은 이 쿼리들을 설명하지 못합니다. 모델에게 구간의 난이도를 말해
주려면 **같은 모집단에서 잰 값**이어야 합니다. 반면 `qhat` 은 cal 전체에서 나온 것을 그대로
씁니다. 그것이 실제로 쓰는 임계값이기 때문입니다.

프롬프트가 그 숫자를 **어떻게 읽어야 하는지까지** 적는 이유가 있습니다. 숫자만 주면 모델이 거의
보지 않습니다. 쓰는 법을 함께 적은 판과 아닌 판의 차이가 컸습니다. 그래서 "이것은 네 답에 대한
예측이 아니라 이 구간이 얼마나 어려운지에 대한 서술" 이라고 못박고, 숫자가 높다는 이유만으로
기권하지 말라고 적습니다. 얇은 이웃이어도 직접 측정값을 쥐었으면 답할 수 있고, 두꺼운
이웃이어도 상동 단백질밖에 못 받았으면 답할 수 없습니다.

**입력은 조건 A 가 만듭니다.** `--context` 표는 `09c_make_agent_eval.py` 가 적고, 그것은
`track_ml-baselines/results/buckets.json` 과 `out/novelty_per_entity_08.tsv` 를 읽습니다.
**그래서 A 를 먼저 돌려야 E 를 돌릴 수 있습니다.** 평가 집합은 `cold_drug` 의 test 쪽에서
신규성 구간마다 25 개씩 고른 200 행입니다.

```bash
# 평가 집합과 context 표 (한 번만)
cd track_curation/benchmark
python 09c_make_agent_eval.py --split cold_drug --axis ligand --per-bucket 25 \
    --queries data/all/bindingdb_bdbonly_queries.jsonl \
    --meta data/all/bindingdb_bdbonly_queries_meta.tsv

# D 와 E 를 같은 200 행에 돌립니다
cd ../..
python -m track_agent.harness.runner --condition D \
  --queries track_agent/data/agent_eval_cold_drug_ligand.jsonl \
  --model <스냅샷> --runs 3 --outdir track_agent/results
python -m track_agent.harness.runner --condition E \
  --queries track_agent/data/agent_eval_cold_drug_ligand.jsonl \
  --context track_agent/data/agent_eval_cold_drug_ligand_context.tsv \
  --model <스냅샷> --runs 3 --outdir track_agent/results
```

`--context` 없이 E 를 돌리면 첫 쿼리에서 멈춥니다. 의도된 것입니다.

---

## 7. 라이선스 - 지금 무엇이 걸려 있는지

`BindingDB_All` 은 단일 라이선스가 아닙니다. BindingDB 다운로드 페이지가 이렇게 적고 있습니다.

> Data imported from ChEMBL are provided under their Creative Commons Attribution-Share Alike 3.0
> Unported License
> All data curated by BindingDB staff are provided under the Creative Commons Attribution 3.0 License

share-alike 는 **배포본**에 같은 라이선스를 요구합니다. 쓰는 것과 싣는 것이 다릅니다.

- 전체 722,720 건으로 학습·평가·층화하는 것은 문제가 없습니다.
- MIT 저장소에 ChEMBL 유래 값이 담긴 파일을 커밋하는 것이 문제입니다.

그래서 `05_make_queries.py` 의 기본값이 `--license no-chembl` 입니다. ChEMBL 이 측정의 66.4 %
이므로 비용이 작지 않고, 아직 결정이 나지 않았습니다. 세 선택지와 미확인 사항은
`.scratch/condition-pipeline/issues/02-chembl-redistribution.md` 에 정리해 두었습니다.

내부 분석용으로는 이렇게 받으십시오.

```bash
python 05_make_queries.py --license all --out-dir data/internal
```

`data/internal/` 은 커밋하지 마십시오.

---

## 8. 아직 정하지 않은 것

맵은 `.scratch/condition-pipeline/map.md` 입니다. 열린 티켓입니다.

| 티켓 | 내용 |
| --- | --- |
| 01 | **닫혔습니다.** DTI 분할 프로토콜 문헌 조사. 결과는 [`research/03-dti-split-protocols.md`](../.scratch/benchmark-dataset/research/03-dti-split-protocols.md) |
| 02 | ChEMBL 유래 행의 재배포 범위 |
| 03 | 유사도 기준 분할 설계. 01 의 수치가 들어가 있습니다 |
| 04 | 저장소 정리 (낡은 사본과 조작된 표본 파일 제거) |
| 05 | 프롬프트 동결 전 남은 결정 다섯 가지 (temperature 와 JSON 강제가 추가됐습니다) |
| 06 | `EVALUATION.md` 에 지표 절 병합 |
| 07 | 조건 B·C·D·E 의 모델 선정. 가격, 제약, 비용 추산이 들어가 있습니다 |
| 08 | spark 접속과 로컬 가중치 목록 확인. **sshd 쪽 확인이 필요해 막혀 있습니다** |

그 밖에 적어 둔 것들입니다.

- **양성 80.6 % 를 어떻게 다룰지.** 음성을 더 캐낼지, 균형 추출할지, 지표를 옮길지.
  항상 "결합" 이라고 답하는 분류기가 정확도 0.81 을 받습니다.
- **seed 분산.** 지금 seed 42 하나입니다. 42·43·44 를 돌려야 작은 격차를 주장할 수 있습니다.
- **모델 선정.** 주 모델 1 종 + 보조 1 종 + (제안) 오염 축 전용 로컬 open-weight 1 종.
  상용 API 모델은 학습 cutoff 을 검증할 수 없어 temporal 축의 오른쪽을 보장하지 못합니다.
- **`RealClient` 와 ToolUniverse 실연결.** 지금 도구는 스텁 두 개입니다.
- **사고 과정이 반환되지 않는 문제.** 현재 세대 모델은 thinking 을 항상 켜고 원시 사고 과정을
  돌려주지 않습니다. 교란 감사의 `detect_explicit` 가 `reasoning` 텍스트를 훑으므로, 모델이
  숨은 사고에서 단위 오류를 알아채고 요약에 적지 않으면 미탐지로 집계됩니다.
  `display: "summarized"` 를 명시하고 사고 요약을 별 열로 로그에 남겨야 합니다.

---

## 9. 주의할 점

**Risk 는 답한 것 중 오답 비율입니다.** 기권한 쿼리는 분자와 분모 양쪽에서 빠지고 coverage 에만
반영됩니다. 기권을 오답으로 세면 임계값이 올라갈수록 risk 가 단조 증가해 곡선이 의미를 잃습니다.

**곡선은 단조롭지 않을 수 있습니다.** 높은 신뢰도로 틀린 사례가 있으면 중간에 risk 가 올라가는
구간이 생깁니다. 정상이고, 오히려 보정 실패를 드러내는 신호입니다.

**신뢰도의 범위가 조건마다 다릅니다.** 조건 A 는 0.5-1.0, LLM 조건은 0.0-1.0 입니다.
ECE 를 비교할 때 구간 경계를 조건별로 명시하거나 A 를 재척도화하십시오. 코드에서는
`ece(..., lo=0.5)` 로 조건 A 를 부릅니다.

**`direct_measurement_found = true` 인 쿼리는 예측이 아니라 조회입니다.** 포함한 성능과 제외한
성능을 둘 다 보고하고, 제외한 쪽을 "예측 능력" 으로 읽습니다.

**낮은 coverage 구간은 불안정합니다.** coverage 0.2 미만은 본문 그림에서 빼거나 신뢰구간을
함께 표시하십시오.

**이 문서의 숫자를 결과로 쓰지 마십시오.** 전부 쌍 40,000 개, 조성 피처, seed 42 하나로 나온
것입니다. cal 크기는 이제 충분하지만 seed 분산이 없어 "temporal 의 coverage 격차 -0.009" 같은
작은 차이는 단정할 수 없습니다. 결과로 쓰려면 8 단계(seed 42·43·44)를 돌려 평균과 표준편차를
함께 보고하십시오.

**temperature 0.7 고정은 더 이상 불가능합니다.** `EVALUATION.md` 6.7 과 `track_agent/README.md`
2 절에 아직 그렇게 적혀 있지만, 현재 세대 모델은 sampling 파라미터를 거부합니다. 자기일치도는
같은 쿼리를 세 번 돌려 답이 갈리는 것으로 여전히 측정되지만, 결과표 문구는
"기본 sampling, 3 회 반복" 으로 바꿔야 합니다. 열린 결정입니다
(`.scratch/condition-pipeline/issues/05-prompt-freeze.md`).
