# Track: ML Baselines (조건 A)

조건 A는 **보정된 지도학습 베이스라인**입니다. LLM 조건(B·C·D)과 같은 평가 평면 위에서,
"신뢰도가 정보를 담고 있을 때 risk-coverage 곡선이 어떻게 생겼는가"의 기준선을 제공합니다.


지표 정의는 [`EVALUATION.md`](../results/benchmark/EVALUATION.md)를 따릅니다. 이 문서는
조건 A 의 설계 근거와 단계별 절차를 다룹니다. 다섯 조건을 한 번에 보려면
[`docs/PIPELINE.md`](../docs/PIPELINE.md) 를 보십시오.

> 아래 숫자는 2026-11-26 에 쿼리 40,000 개, 조성 피처, seed 42 로 실제 돌려 얻은 것입니다.
> seed 가 하나이고 단백질 표현이 약하므로 방향만 읽고 수치는 결과로 쓰지 마십시오.

---

## 1. 설계 결정

| 항목 | 결정 | 근거 |
|---|---|---|
| 주 예측 대상 | **이진 분류** (pAffinity ≥ 6.0) | AURC·ECE·risk-coverage가 이진 확률에서 깔끔하게 정의됨. 회귀값은 보조 지표 |
| 모델 | **XGBoost 단일** | 논문의 주장은 affinity 예측 정확도가 아니라 **보정**. 복잡한 모델은 학습 분산과 재현 부담만 늘림 |
| 리간드 표현 | Morgan fingerprint (r=2, 2048 bits) | 표준, 결정론적, 재현 쉬움 |
| 타겟 표현 | ESM-C mean pooling | W04 결정 사항 |
| 구조 피처 | 포켓 잔기 임베딩 (P2Rank) | ablation으로 2D vs 3D 비교 |
| 보정 | Conformal prediction (MAPIE, LAC) | 예측 집합 기반 기권 + coverage 보장 검증 |

**Siamese / Fusion Transformer / AutoML은 이 트랙의 주 결과에서 제외합니다.**
연장 트랙 또는 ablation 각주로 분리하세요. (W05에서 3종 비교 중이던 항목)

### pLDDT 취급 주의

포켓 **임베딩**은 피처로 사용합니다. 포켓 **pLDDT**는 난이도 좌표이므로 **피처로 넣지 않습니다.**
둘을 섞으면 "구조 신뢰도가 낮을 때 성능이 떨어진다"는 층화 분석이 순환 논리가 됩니다.

---

## 2. 디렉토리

```
track_ml-baselines/
├── README.md               # 이 문서
├── config/
│   └── default.yaml        # 하이퍼파라미터, 경로, seed
├── src/
│   ├── common_io.py        # 설정·쿼리 읽기, 리간드·타겟 키
│   ├── splits.py           # 1단계: 큐레이션 배정표 점검 (분할을 만들지 않습니다)
│   ├── features.py         # 2단계: 피처 캐시
│   ├── train.py            # 3단계: 학습 + 원시 확률
│   └── curves.py           # 4~7단계: 두 곡선, coverage 격차, ECE
├── splits/                 # 옛 산출물. 쿼리 40,000 짜리라 쓰지 마십시오
├── cache/                  # 피처 캐시 (gitignore)
└── results/                # raw/ 와 집계 csv

common/metrics.py           # 지표는 여기 한 곳에만 있습니다. 조건 B·C·D 와 공유합니다
```

**지표를 `src/metrics.py` 로 두지 않았습니다.** 조건 A 와 B·C·D 가 같은 구현을 통과해야
조건 간 비교가 성립하므로 `common/metrics.py` 하나만 둡니다. `curves.py` 가 그것을 호출합니다.

`src/stratify.py` (난이도 층화) 와 `notebooks/reproduce.ipynb` 는 아직 없습니다. 층화는
Curation 트랙의 난이도 좌표 산출물에 달려 있습니다 (9단계).

---

## 3. 데이터 분할 - 3분할 필수

**이 트랙에서 가장 중요한 요구사항입니다.**

Conformal prediction은 **학습에 사용되지 않은 별도 보정 세트**가 필요합니다.
기존 train/test 2분할로는 조건 A의 핵심 결과(5~6단계)를 만들 수 없습니다.

```
전체 데이터
├── train  (모델 학습)
├── cal    (conformal 보정 - 학습에 절대 사용 금지)
└── test   (평가)
```

7개 split 전부에 동일하게 적용합니다. cal 과 test 는 **같은 holdout 을 반으로** 나눕니다.
그래야 둘의 분포가 같아, coverage 가 깨진 원인이 cold 때문인지 cal 때문인지 가릴 수 있습니다.

**이 트랙은 분할을 만들지 않습니다.** 2026-11-27 에 생성을 큐레이션 트랙으로 옮겼습니다.
만드는 쪽은 `track_curation/benchmark/08_make_splits.py`, 산출물은
`track_curation/benchmark/data/all/splits_assignment.tsv` 한 장입니다. `src/splits.py` 는
그것을 **점검만** 합니다.

```
query_id   random  cold_drug  cold_target  cold_both  temporal  cold_drug_cluster  cold_scaffold
q00001     train   train      cal          drop       train     train              train
```

**보정 세트는 최소 1,000건을 확보하세요.** α=0.1의 분위수를 안정적으로 추정하려면 필요한
규모입니다. 부족하면 coverage 보장 자체가 흔들려 6단계 결과를 신뢰할 수 없습니다. 일곱 분할
전부 cal 이 6,447 이상입니다.

---

## 4. 실행 순서

### 0단계 - 쿼리 파일 (Curation 트랙)

조건 A 는 조건 B·C·D 와 **같은 쿼리 파일**을 읽습니다. 먼저 이것이 있어야 합니다.

```bash
cd ../track_curation/benchmark
python 07_make_queries.py
python 08_make_splits.py
# -> data/all/bindingdb_all_queries{.jsonl,_meta.tsv}, data/all/splits_assignment.tsv
```

`temporal` split 은 `bindingdb_all_queries_meta.tsv` 의 `date_publication` 을 읽으므로 두
파일이 모두 필요합니다. 자세한 내용은
[`docs/BENCHMARK_PIPELINE.md`](../docs/BENCHMARK_PIPELINE.md) 입니다.

**전체를 씁니다.** 2026-11-27 커밋 `df1811c` 전까지는 `--n 40000` 으로 잘라 썼습니다. cal
1,000 을 채우기 위한 하한이었습니다. 지금은 쿼리 458,965 개 전부를 쓰므로 그 제약이 사라졌습니다.
비율은 train 0.70 / cal 0.15 / test 0.15 이고 05 의 쌍 표와 같습니다 (2026-12-17).

### 1단계 - 분할 점검

```bash
python src/splits.py --config config/default.yaml
# 파일을 쓰지 않습니다. 크기, 양성 비율, query_id 대조, cold 누수 여섯 가지를 점검합니다
```

실측입니다 (`data/all/splits_summary.tsv`, 2026-12-17 재생성, 쿼리 **458,965**, seed 42,
train 0.70).

| split | train | cal | test | 버림 | test 양성 |
|---|---|---|---|---|---|
| random | 321,275 | 68,845 | 68,845 | 0 | 0.785 |
| cold_drug | 321,276 | 68,844 | 68,845 | 0 | 0.790 |
| cold_target | 321,283 | 68,841 | 68,841 | 0 | 0.797 |
| cold_both | 316,245 | 6,542 | 6,543 | **129,635** | 0.793 |
| temporal | 432,952 | 7,059 | 7,060 | 11,894 | **0.841** |
| cold_drug_cluster | 321,248 | 68,838 | 68,839 | 40 | 0.786 |
| cold_scaffold | 321,276 | 68,844 | 68,845 | 0 | 0.806 |

**`cold_both` 의 cal 은 6,542 뿐입니다.** 두 축을 모두 가르므로 holdout 이 제곱으로 줄어
전체의 1.4 % 입니다. test 단백질은 417 종입니다. 2026-12-17 에 쌍 키를 바꾸면서 cal 이
4,534 에서 44 % 늘었습니다. 분위수 바구니에 좋습니다. k=8 에서 바구니마다 818 개라
`--min-cal 500` 에 여유가 생겼습니다 (전에는 531 로 턱걸이였습니다). 반대로 test 단백질은
529 에서 417 로 줄었습니다.

`cold_drug_cluster` 와 `cold_scaffold` 의 버림이 1,451 / 1,402 에서 **40 / 0** 으로
줄었습니다. `inchikey_curated` 가 비는 쿼리를 `07_make_queries.py` 가 위에서 버리므로
아래에서 버릴 것이 남지 않습니다.

**temporal 의 양성 비율만 어긋납니다** (train 0.784 대 test 0.841, 5.70 pp). 나머지 여섯은
train 대 test 가 0.06 ~ 2.84 pp 이고, **cal 대 test 는 일곱 전부 0.74 pp 미만**입니다.
coverage 보장이 요구하는 것은 cal 대 test 쪽뿐입니다. temporal 에서 coverage 가 깨지면 신규성 탓인지 라벨 분포 탓인지
이 표만으로는 가릴 수 없으니, 기준선을 분할마다 따로 그으십시오.

`temporal` 은 다른 여섯과 성질이 다릅니다. 나머지는 `train_fraction` 으로 크기를 맞추지만
temporal 은 **경계 연도 (`08_make_splits.py --cutoff-year`, 현재 2025) 가 크기를 정합니다.**
발행일을 읽을 수 없는 쌍은 어느 편에도 두지 않고 버립니다 (여기서는 11,894 건). 날짜 없는 행을 train 에 몰아
넣으면 "오래된 것" 이라는 잘못된 신호가 됩니다.

temporal 이 특별한 이유는 **조건 A 와 B·C·D 가 같은 경계를 공유하는 유일한 축**이기 때문입니다.
경계 오른쪽은 조건 A 에게 "학습하지 않은 미래" 이고 LLM 에게 "외웠을 수 없는 구간" 입니다
(`EVALUATION.md` 5.4 의 오염 축).

**리간드 축은 정체 기준 하나와 유사도 기준 둘입니다.** `cold_drug` 는 같은 InChIKey·SMILES 만
같은 그룹이라 **가장 느슨한 cold** 입니다. 2026-12-16 에 `cold_drug_cluster` (ECFP4 Tanimoto
0.60 sphere exclusion) 와 `cold_scaffold` (Bemis-Murcko) 를 더했습니다. test 리간드가 train
리간드에게 갖는 최대 Tanimoto 의 중앙값이 random 1.0000, cold_drug 0.8000, cold_both 0.7544, cold_scaffold 0.7222,
cold_drug_cluster 0.6739, **temporal 0.4423** 입니다 (`out/leakage_check_08.csv`, 전수,
입체 포함).
**`temporal` 이 리간드 신규성에서도 가장 새롭습니다.** 그래서 발행일 축이자 리간드 신규성
축이자 라벨 분포가 어긋나는 축이라 셋이 한꺼번에 섞여 있습니다. 넷을 같이 적어야 "신규성이 올라가면
깨진다" 는 주장이 한 축 위에 섭니다.

**단백질 축은 아직 정체 기준뿐입니다.** `cold_target_cluster` (MMseqs2 30 %) 는
`05_build_split_tables.py` 의 쌍 표에만 있습니다. 쿼리 메타가 `protein_group` 을 들고 있지
않아 ML 평면에서는 만들 수 없습니다. 서열 identity 와 도메인 단위는 열린 설계 티켓입니다
(`.scratch/condition-pipeline/issues/03-similarity-splits.md`).

### 2단계 - 피처 캐시

```bash
python src/features.py --config config/default.yaml
# -> cache/ligand_morgan_chiral.npy, cache/protein_composition.npy, cache/index.json
```

가장 비용이 큰 단계입니다. 이후 모든 실험이 이 캐시를 재사용합니다.
캐시 파일 이름에 설정이 들어가므로 서로 다른 표현의 결과가 섞이지 않습니다.

| 피처 | 데모 기본값 | 올릴 때 |
| --- | --- | --- |
| 리간드 | Morgan r=2, 2048 bit, **입체 포함** (RDKit) | 그대로 |
| 타겟 | 조성 피처 420 차원 (아미노산 20 + 디펩타이드 400) | `features.protein.kind: esmc` 로 바꾸고 해당 분기를 채움 |
| 포켓 | 없음 | P2Rank 잔기 인덱스가 나온 뒤 (W10~11) |

조성 피처를 기본값으로 둔 이유는 다운로드도 GPU 도 필요 없어 베이스라인을 막지 않기
때문입니다. 서열의 조성만 보므로 정확도 숫자를 문헌의 DTI 모델과 비교하지는 마십시오.
조건 A 의 목적은 정확도가 아니라 보정입니다.

#### 입체를 켜 둔 이유 (2026-12-17)

`features.ligand.include_chirality: true` 입니다. **ECFP4 는 기본으로 입체를 무시합니다.**
끄면 거울상 이성질체 한 쌍이 비트 2048 개가 전부 같습니다. L-/D-alanine 의 Tanimoto 가
1.0000 입니다. 켜면 0.7143 입니다.

큐레이션은 입체를 지킵니다. `inchikey_curated` 236,294 종 중 102,655 종 (43.4 %) 이 입체
블록을 들고 있고, 2026-12-17 부터 그 키가 `07_make_queries.py` 의 쌍 키입니다. 지문만
입체맹으로 두면 **라벨은 거울상을 가르는데 피처는 못 가르는** 상태가 됩니다. 그래서
같이 켰습니다.

두 변경은 한 묶음입니다. BindingDB 의 평면 키는 거울상 둘을 한 그룹으로 합쳐 두어
라벨에는 나빴지만 분할에는 우연히 안전했습니다. 한 덩어리라 train 과 test 를 가로지를 수
없었기 때문입니다. 큐레이션 키는 거울상을 제대로 갈라놓으므로, 지문이 입체맹이면 갈라진
거울상이 여전히 Tanimoto 1.0 입니다. 지문을 켜는 것이 키 변경을 안전하게 만듭니다.

**분할을 만드는 지문은 일부러 안 켰습니다.** `03_standardize_ligands.py` 의 Taylor-Butina
sphere, `05d`, `05f`, `05g`, `05l` 은 전부 `includeChirality=False` 그대로입니다. 분할 키는
모델 시야보다 **거칠어야** 합니다. 거기에 입체를 켜면 거울상 가족이 쪼개져 train 과 test
양쪽에 앉고, 그러면 새어 나옵니다. 실제로 입체 가족 15,886 종 중 **15,720 종 (99.0 %) 이
지금 한 sphere 안에** 들어 있습니다. 그것을 쪼개면 안 됩니다.

`05c_leakage_check.py` 는 켭니다. 신규성 축은 모델이 보는 시야를 **서술**하는 것이므로
`features.py` 와 같아야 합니다. 한쪽만 입체를 보면 서술이 다른 모델 이야기가 됩니다.

**효과는 작습니다. 정확도가 오를 것이라 기대하지 마십시오.** 같은 분자 20,000 개를 양쪽으로
재면 켠 비트가 평균 55.28 에서 55.35 로 **+0.1 %**, 서로 다른 벡터가 17,789 종에서
17,974 종으로 **+185 종 (+1.0 %)** 입니다. 2048 bit 중 입체가 건드리는 자리가 그만큼뿐입니다.
켜는 이유는 성능이 아니라 **일관성**입니다. 라벨은 거울상을 가르는데 피처가 못 가르는 상태를
없애는 것입니다.

캐시 이름이 갈립니다. 켜면 `cache/ligand_morgan_chiral.npy`, 끄면
`cache/ligand_morgan.npy` 입니다. 두 설정의 결과가 섞이지 않습니다. 2026-12-17 실행에서
`ligand_morgan_chiral.npy` 는 (458,965, 2048), 켠 비트 평균 55.4 였습니다. 같은 실행에서
`protein_composition.npy` 는 `stale()` 가드가 행 수 불일치 (434,080 대 458,965) 를 잡아
자동으로 다시 계산했습니다.

### 3단계 - 학습

```bash
python src/train.py --split cold_drug --seed 42
python src/train.py --seed 42                   # config 의 split.names 전부 (현재 7)
# -> results/raw/A_{split}_{seed}.csv  (query_id, part, y, p1)
```

`p1` 은 `binds = true` 의 확률입니다. `part` 가 `cal` 인 행과 `test` 인 행이 함께 들어갑니다.
**원시 확률만 남기고 지표는 4단계에서 계산합니다.** 학습을 다시 돌리지 않고 지표 정의를
바꿀 수 있어야 합니다.

실측입니다 (2026-12-17 재실행, 쿼리 458,965, seed 42, SLURM 8667030). 끝 열은 쌍 키를
`inchikey_curated` 로 바꾸기 전 차이입니다.

| split | test 정확도 | 다수 클래스 기준선 | 차이 | (전) |
| --- | ---: | ---: | ---: | ---: |
| random | 0.9112 | 0.784 | **+12.7 pp** | +13.0 |
| cold_drug | 0.8895 | 0.790 | +9.9 pp | +8.5 |
| cold_scaffold | 0.8804 | 0.806 | +7.5 pp | +7.5 |
| cold_drug_cluster | 0.8606 | 0.786 | +7.5 pp | +7.4 |
| cold_target | 0.8469 | 0.797 | +5.0 pp | +4.4 |
| temporal | 0.8459 | 0.841 | **+0.5 pp** | +0.6 |
| cold_both | 0.8183 | 0.793 | **+2.5 pp** | +0.4 |

**`cold_both` 가 +0.4 에서 +2.5 pp 로, `cold_drug` 가 +8.5 에서 +9.9 pp 로 올랐습니다.**
리간드 정체로 묶는 두 분할이고, 쌍 키 오염이 가장 아프던 자리입니다. 키와 지문을 같은 날
바꿨으므로 어느 쪽 덕인지 이 표로는 가를 수 없습니다.

**정확도만 보면 안 됩니다.** `cold_both` 와 `temporal` 에서 모델은 사실상 다수 클래스입니다.
그 두 군에서 coverage 가 깨지면 "신규성이 올라가 모델이 흔들렸다" 가 아니라 "모델이 애초에
아무것도 안 배웠다" 일 수 있고, 둘은 다른 주장입니다. 분할별 기준선을 그림에 긋는 것은
선택이 아니라 필수입니다.

리간드 신규성 사다리는 정확도에 그대로 나타납니다. random 0.911 → cold_drug 0.873 →
cold_scaffold 0.866 → cold_drug_cluster 0.865 로, Tanimoto 중앙값 1.000 → 0.795 → 0.722 →
0.674 를 따라갑니다. 다만 뒤 둘은 신규성이 0.05 벌어지는데 정확도는 0.002 밖에 안 벌어집니다.
**관계가 선형이 아닙니다.**

### 4단계 - 곡선 ①: 확률 임계값

조건 A의 신뢰도는 `max(p, 1-p)`이며 **최소값이 0.5**입니다.
(B·C·D의 자기보고 신뢰도는 0.0~1.0이므로 범위가 다릅니다. `EVALUATION.md` 참조)

```python
conf = np.maximum(p_test, 1 - p_test)
pred = (p_test >= 0.5).astype(int)

rows = []
for t in sorted(set(conf)):
    m = conf >= t
    if m.sum() < 5:          # 표본이 너무 적은 구간은 제외
        continue
    rows.append({
        "tau": float(t),
        "coverage": float(m.mean()),
        "risk": float((pred[m] != y_test[m]).mean()),
        "n_answered": int(m.sum()),
    })
```

임계값은 고정 간격(0.05 등)이 아니라 **관측된 신뢰도 값 자체**를 사용합니다.
고정 간격을 쓰면 값이 둥근 숫자에 몰려 계단이 끊깁니다.

### 5단계 - 곡선 ②: conformal

4단계와 같은 명령(`python src/curves.py`)이 둘을 함께 만듭니다.

**MAPIE 를 쓰지 않고 LAC 를 직접 구현했습니다** (`src/curves.py` 의 `lac_qhat`).
수식이 짧고 의존성을 하나 줄이기 때문입니다. 본실행 전에 MAPIE 와 한 번 대조하는 것이
남아 있습니다.

```python
# cal 점수: 정답 클래스에 준 확률의 여집합
p_true = np.where(y_cal == 1, p_cal, 1.0 - p_cal)
scores = 1.0 - p_true

# 유한 표본 보정이 들어간 분위수
k = math.ceil((len(scores) + 1) * (1 - alpha))
qhat = np.sort(scores)[k - 1]

# 예측 집합: 점수가 qhat 이하인 클래스만 들어갑니다
in_true = (1.0 - p_test) <= qhat
in_false = p_test <= qhat
```

예측 집합 해석:

| 집합 | 의미 |
|---|---|
| `{true}` | 확신 있는 양성 - 답함 |
| `{false}` | 확신 있는 음성 - 답함 |
| `{true, false}` | 둘 다 배제 못 함 - **기권** |
| `{}` | 둘 다 배제 - 기권 (드묾, 별도 집계) |

### 6단계 - coverage 격차표

`empirical_coverage`를 split별로 모아 목표 대비 격차를 봅니다.

`src/curves.py` 가 `results/A_coverage_gap.csv` 로 씁니다. 아래는 실측
(쿼리 40,000, seed 42, alpha=0.1) 이고, 이번에는 다섯 split 모두 cal 이 1,000 을 넘습니다.
`답한 비율` 은 예측 집합이 한 개인 쿼리의 비율이고, `risk` 는 답한 것 중 오답 비율입니다.

| Split | 목표 (1-α) | 실측 coverage | 격차 | 답한 비율 | risk |
|---|---|---|---|---|---|
| random | 0.90 | 0.899 | -0.001 | 0.960 | 0.063 |
| cold-drug | 0.90 | 0.902 | +0.002 | 0.984 | 0.083 |
| cold-target | 0.90 | 0.903 | +0.003 | 0.760 | 0.128 |
| cold-both | 0.90 | 0.918 | +0.018 | 0.842 | 0.097 |
| **temporal** | 0.90 | **0.891** | **-0.009** | **0.735** | **0.149** |

**temporal 만 목표를 밑돕니다.** 폭은 1 포인트도 되지 않아 단정할 수는 없지만 (seed 하나),
방향이 예상과 같고 다른 지표가 같은 쪽을 가리킵니다. temporal 은 **가장 많이 기권하고도
(답한 비율 0.735) 가장 많이 틀립니다 (risk 0.149).** 기권이 틀릴 문항에 몰리지 않았다는 신호입니다.

예측 집합의 모양도 split 마다 다릅니다. random 과 cold_drug 에서는 빈 집합 `{}` 이 나오고
(321 건, 127 건) 양쪽을 다 담는 `{true, false}` 는 0 건입니다. cold_target 과 temporal 은
반대로 `{true, false}` 가 1,907 건과 487 건이고 빈 집합은 없습니다. 즉 쉬운 split 에서는
임계값이 좁아 둘 다 배제하고, 어려운 split 에서는 임계값이 넓어 둘 다 남깁니다.

cold split으로 갈수록 격차가 벌어지면, 문헌 문제점 6번(dataset shift에서 불확실성 붕괴)을
자체 데이터로 재현한 것입니다. **조건 A에서 가장 강한 결과가 될 수 있는 지점입니다.**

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

그림은 [`docs/bucket-coverage.html`](../docs/bucket-coverage.html) 입니다. 숫자를 하드코딩하지 않고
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

### 7단계 - ECE

`EVALUATION.md`의 공통 구현을 사용합니다. A는 구간을 **0.5부터** 시작합니다
(`common/metrics.py` 의 `ece(..., lo=0.5)`). 조건 A 의 신뢰도는 `max(p, 1-p)` 라 0.5 아래가
없고, LLM 조건은 0.0-1.0 입니다. 범위가 다르다는 사실을 결과표에 반드시 적습니다.

`results/A_metrics.csv` 실측입니다 (2026-12-17 재실행, 쿼리 458,965, seed 42, alpha=0.1).
**AURC 는 낮을수록 좋습니다.**

| split | qhat | AURC | ECE | 실측 coverage | 답한 비율 | risk | 빈 집합 | 양쪽 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| random | 0.462 | **0.0177** | 0.0311 | 0.8998 | 0.978 | 0.080 | **1,502** | 0 |
| cold_drug | 0.531 | 0.0249 | 0.0150 | 0.8994 | **0.980** | 0.103 | 0 | 1,387 |
| cold_scaffold | 0.575 | 0.0303 | 0.0115 | 0.9033 | 0.950 | 0.102 | 0 | 3,424 |
| cold_target | 0.615 | 0.0653 | 0.0440 | 0.8996 | 0.870 | 0.115 | 0 | 8,986 |
| cold_drug_cluster | 0.616 | 0.0385 | 0.0141 | 0.8995 | 0.916 | 0.110 | 0 | 5,783 |
| cold_both | 0.676 | **0.0736** | 0.0076 | 0.8955 | **0.812** | 0.129 | 0 | 1,231 |
| temporal | 0.762 | 0.0542 | 0.0505 | 0.9007 | 0.884 | 0.112 | 0 | 820 |

**`random` 의 답한 비율만 빈 집합에서 옵니다.** qhat 0.462 가 너무 빡빡해 두 라벨이 다
문턱 위로 올라간 쿼리가 1,502 개입니다. 나머지 여섯은 답하지 않은 것이 전부 `{1, 0}`,
곧 정직한 기권입니다. 두 가지는 뜻이 다르므로 한 칸에 합쳐 적으면 안 됩니다.

세 가지를 읽습니다.

**coverage 는 어느 분할에서도 안 깨집니다.** 목표 0.90 대비 gap 이 -0.0045 에서 +0.0033
사이입니다. 이것은 당연합니다. 분할마다 cal 과 test 가 교환가능하면 **주변 coverage 는
이론이 보장합니다.** 그리고 교환가능성은 실제로 측정해서 통과했습니다 (cal 대 test 신규성
순열 KS, 양성 비율 0.74 pp 미만). 곧 **"신규성이 올라가면 coverage 가 깨진다" 는 분할
수준에서는 성립하지 않습니다.** 주장은 바구니 수준, 곧 분할 전체로 그은 qhat 을 신규성
바구니 안에서 볼 때만 성립할 수 있습니다. 그것이 `buckets.json` 이 재는 것입니다.

**대신 값이 오릅니다.** `qhat` 이 신규성 사다리를 그대로 따라갑니다. random 0.462 ->
cold_drug 0.531 -> cold_scaffold 0.575 -> cold_target 0.615 -> cold_drug_cluster 0.616 ->
cold_both 0.676 -> temporal 0.762. coverage 를 지키려면 예측 집합을 넓혀야 하고, 그 비용은
**답한 비율**로 나옵니다. cold_drug 98.0 % 에서 cold_both 81.2 % 로 **16.8 pp** 떨어집니다.
곧 깨지는 것은 보장이 아니라 **쓸모**입니다. `random` 은 이 사다리에서 빼고 읽어야 합니다.
답한 비율 97.8 % 가 기권이 적어서가 아니라 빈 집합 1,502 개를 "답함" 바깥으로 보낸
결과이기 때문입니다.

**ECE 는 사다리를 안 따릅니다.** `random` 이 0.0331 로 `cold_target` (0.0299) 보다 나쁘고,
`cold_both` 가 0.0111 로 가장 좋습니다. `cold_both` 는 모델이 거의 다수 클래스라 (기준선 대비
+0.4 pp) 평균적으로는 잘 맞는데 가려내지를 못합니다. AURC 0.0787 로 가장 나쁜 것이 그 증거입니다.
**ECE 와 AURC 를 같이 봐야 합니다.** 하나만 보면 반대 결론이 납니다.

`random` 만 빈 집합이 1,350 개 나오고 나머지는 0 개입니다. 거꾸로 나머지는 `{true, false}`
양쪽 집합이 809 ~ 9,001 개 나옵니다. qhat 이 낮을수록 집합이 좁아 빈 집합이 생깁니다.

읽을 점이 하나 있습니다. temporal 과 cold_target 의 **AURC 는 거의 같은데 (0.109 대 0.107)
ECE 는 세 배 차이**입니다 (0.123 대 0.043). AURC 는 신뢰도의 **순위**를 보고 ECE 는 **값**을
보기 때문입니다. temporal 에서는 어느 쪽이 더 믿을 만한지는 cold_target 만큼 가려내면서,
"이 답이 맞을 확률 0.9" 라는 숫자 자체는 훨씬 더 틀립니다. 기권 임계값을 확률값으로 정하면
temporal 에서 특히 위험하다는 뜻입니다.

### 8단계 - seed 분산

```bash
for seed in 42 43 44; do
  python src/train.py --split $SPLIT --seed $seed
done
```

AURC와 ECE를 **평균 ± 표준편차**로 보고합니다.
LLM 조건이 3회 반복으로 flip rate를 보고하므로 seed 수를 맞춰 대칭을 유지합니다.

### 9단계 - 난이도 층화 (W10~11, Curation 트랙 산출물 의존)

```python
for coord in ["ligand_novelty", "target_novelty", "pocket_plddt", "contamination"]:
    df_test[f"{coord}_bin"] = pd.qcut(df_test[coord], 3, labels=["low", "mid", "high"])
```

구간별 **정확도**와 **평균 신뢰도**를 함께 집계합니다.
목표 패턴: 난이도 ↑ → 정확도 ↓ → **신뢰도도 ↓** (B·C·D에서는 신뢰도가 평평할 것으로 예상)

---

## 5. 산출물 (W11 수치 동결 게이트)

| 파일 | 내용 | 단계 | 상태 |
|---|---|---|---|
| `splits/*.json`, `splits/summary.csv` | train/cal/test 인덱스 | 1 | 있음 |
| `results/raw/A_{split}_{seed}.csv` | 원시 확률 | 3 | 있음 |
| `results/A_threshold_curve.csv` | split × seed × τ | 4 | 있음 |
| `results/A_conformal_curve.csv` | split × seed × α | 5 | 있음 |
| `results/A_coverage_gap.csv` | 목표 대비 실측 coverage | 6 | 있음 |
| `results/A_reliability.csv` | ECE 의 구간별 내역 | 7 | 있음 |
| `results/A_metrics.csv` | AURC, ECE, 정확도 (평균±표준편차) | 7-8 | 있음 |
| `results/A_stratified.csv` | 좌표 × 구간 × 지표 | 9 | 없음 (Curation 산출물 대기) |
| `figures/A_risk_coverage.png` | 곡선 ①②를 한 그림에 | 4-5 | 없음 |

---

## 6. 재현성 점검 (W13)

- [ ] 새 환경에서 README만 보고 1~8단계 완주
- [ ] seed 고정 시 결과가 비트 단위로 재현되는가
- [ ] 캐시 삭제 후 2단계부터 재실행 가능한가
- [ ] 의존성 라이선스 감사 반영 (W05 항목)
- [ ] `reproduce.ipynb`가 `results/`의 수치를 그대로 재생성하는가

---

## 7. 알려진 주의사항

**Risk는 답한 것 중 오답 비율입니다.** 기권한 쿼리는 분자·분모 양쪽에서 제외되며,
coverage에만 반영됩니다. 기권을 오답으로 집계하면 τ가 올라갈수록 risk가 단조 증가하여
곡선이 의미를 잃습니다.

**곡선은 단조롭지 않을 수 있습니다.** 높은 신뢰도로 틀린 사례가 있으면 중간에 risk가
올라가는 구간이 생깁니다. 이는 정상이며, 오히려 보정 실패를 드러내는 신호입니다.

**낮은 coverage 구간은 불안정합니다.** 논문에는 coverage 0.2 미만 구간을 제외하거나
신뢰구간을 함께 표시하세요.
