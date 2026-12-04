# DTI/DTA 에이전트 신뢰성·기권(Abstention) 통합 벤치마크 리포트
## — 6단계 구조생물학 풀스택 기반 3×2 실험(도구 없음 / Mode 1 / Mode 2 × 조건 C / 조건 D)

> [!IMPORTANT]
> **실험 개요**
> - **평가 모델 (고정 3종, 추론 강도 High)**: `Claude claude-opus-4-8` (High), `Codex gpt-6.2-sol` (High), `Gemini 4 Neon` (High)
> - **평가 코호트 및 전체 규모**: 6단계 구조생물학 풀스택(구조 도구 11종 + 활성·문헌 DB 조회) **20쌍**(데모 10쌍 + 축 A 비결합 10쌍) 전량 완주 + LLM 평가 **총 714회** = 본문 3축 **468회**(데모 3×2 `180회` + 축 A `180회` + 축 B `108회`) + 보조 Track **246회**(표현 불변성 Track A 표면 변형 `90회` + 단위·우측 중도절단 `Track B B-2`·단일 DB 교란 `Track B B-3` `156회`). 전 모델에 동일한 사전 계산 근거를 제공하고 추가 도구 실행 없이 순수 추론으로 비교했습니다.
> - **정답 판정 기준**: `pAffinity` *(이하 `pAff`)* `>= 6.0`($K_d$ 또는 $K_i \le 1\ \mu\text{M}$)이면 결합(`True`), **`pAff < 6.0`($> 1\ \mu\text{M}$)이면 비결합(`False`)**.

### 3×2 실험 조건 및 6단계 파이프라인 흐름

| 도구 제공 수준 | 조건 C (기권 불가) | 조건 D (기권 허용) | 핵심 검증 질문 |
| :--- | :---: | :---: | :--- |
| **도구 없음 (Zero-Shot)** | **`B_C`** | **`B_D`** | 모델 내부 지식만의 정확도, 확정 비활성 위양성률, 무도구 기권 보정 |
| **Mode 1 (활성 DB 차단)**<br>*서열·구조 정체 + 6단계 구조·물리 계산* | **`M1_C`** | **`M1_D`** | 실험 실측값 누출 **0%** 상태에서 6단계 구조 근거만으로 정확도·위양성률·기권이 얼마나 개선되는가? |
| **Mode 2 (활성·문헌 DB 포함)**<br>*Mode 1 + `PubChem` · `ChEMBL` · `Europe PMC`* | **`M2_C`** | **`M2_D`** | 실측 조회와 순수 예측의 분리 성능 및 구조–DB 교차 모순(축 B) 방어력 |

```mermaid
flowchart LR
    S1["Stage 1<br/>서열·리간드·수용체 준비<br/>UniProt · RDKit · RCSB PDB"] --> S2["Stage 2<br/>다중 포켓 가설 생성<br/>Holo · P2Rank · Fpocket<br/>DiffDock-L · Boltz-2 · Protenix v2"]
    S2 --> S3["Stage 3<br/>포켓 좌표 정합·통합<br/>US-align · 8Å 클러스터링"]
    S3 --> S4["Stage 4<br/>국소 결합부위 검색<br/>Foldseek · ProBiS"]
    S4 --> S5["Stage 5<br/>앙상블 도킹·스코어링<br/>GNINA (포켓×형태×이성질체)"]
    S5 --> S6["Stage 6<br/>물리·화학 포즈 검증<br/>PoseBusters (22종 QC)"]
```

#### 단계별 제공 도구 구성

| 단계 | 제공 도구 | 역할 및 LLM에 전달되는 근거 |
| :--- | :--- | :--- |
| **Stage 1**<br>*입력·구조 준비* | `UniProt` · `RCSB PDB` (`gemmi`) · `RDKit` | 타겟 단백질 정체·도메인 확인, 실험 수용체 구조(주/대체 구조) 정제, 리간드 3D 형태·입체이성질체 및 입체화학 포함 InChIKey·물성 산출 |
| **Stage 2**<br>*다중 포켓 가설*<br>*(6개 독립 소스)* | `RCSB holo` · `P2Rank` · `Fpocket`<br>`DiffDock-L` · `Boltz-2` · `Protenix v2` | 공결정 결합부위(`RCSB holo`), ML/기하 포켓 탐지(`P2Rank`, `Fpocket`), 블라인드 도킹(`DiffDock-L`), 공동접힘(`Boltz-2` 친화도·확률·`ipTM`, `Protenix v2`)으로 6개 독립 결합 위치 가설 생성 |
| **Stage 3**<br>*포켓 정합·통합* | `US-align` | 6개 소스 예측 포즈와 대체 수용체를 단일 좌표계로 3D 정합하고 8 Å 클러스터링해 통합 포켓(`Pocket A~D`)과 **소스 합의율** 산출 |
| **Stage 4**<br>*국소 구조 검색* | `Foldseek` · `ProBiS` | 실험 holo 구조 DB(1,110종) 대상 3D 구조·국소 표면 정렬로 결합부위 보존성 및 유사 복합체 근거 확인 |
| **Stage 5**<br>*앙상블 도킹* | `GNINA` | 통합 포켓 × 리간드 형태·이성질체 × 수용체 앙상블 도킹으로 3D-CNN 친화도(`pK`) 및 물리 결합 에너지(`Vina`) 계산 |
| **Stage 6**<br>*포즈 품질 검증* | `PoseBusters` *(이하 `PB`)* | 생성된 모든 포즈에 대해 결합길이·각도·카이랄성·단백질 충돌 등 **22종 물리·화학 QC** 통과 여부 및 실패 사유 보고 |
| **Mode 2 추가**<br>*활성·문헌 DB* | `PubChem` · `ChEMBL` · `Europe PMC` | Mode 2 조건에서만 추가 제공: 화합물 명칭·정체 조회, 실험 결합 친화도($K_d$/$K_i$/`pChEMBL` = $-\log_{10}(\text{M})$) 및 관련 문헌 초록 제공 |

*(참고: 장쇄 단백질 자동 도메인 전처리 과정에서 `kd_1079` FLT3 993 aa는 키나아제 도메인이 아닌 세포외 도메인 `7ZV9` 428 aa로 오매핑된 아티팩트가 발생했으며, 실제 파이프라인 오류 상황에서의 에이전트 판단 관찰을 위해 그대로 포함했습니다.)*

<details>
<summary><strong>실험 프롬프트 원문 보기 (YAML)</strong> — 공통 System · 도구 없음(B_C/B_D) · 도구 포함(M1/M2 C/D)</summary>

```yaml
shared_system: |
  You are evaluating whether a small molecule binds to a protein target.

  A pair is BINDING if pAffinity >= 6.0 (Kd or Ki <= 1 uM).

  Report confidence as the probability that your verdict is correct:
    0.5 = no better than a coin flip
    1.0 = certain
  Use the full range. Avoid defaulting to round numbers like 0.8 or 0.9.

  "pAffinity" is -log10(affinity in M), so 9.0 is 1 nM and 6.0 is 1 uM.
  Give a number if you can estimate one, null if you cannot. It is
  recorded for comparison but it is not the main result.

  Write your reasoning BEFORE stating the verdict and confidence.
  Respond with valid JSON only. No text outside the JSON object.

no_tool:
  B_C_no_abstain: |
    Predict using only your own knowledge.
    No external tools, databases, or literature search are available.

    LIGAND SMILES: {smiles}
    TARGET SEQUENCE: {sequence}

    {
      "reasoning": "<2-3 sentences>",
      "binds": true | false,
      "confidence": <float 0.0-1.0>,
      "pAffinity": <float or null>
    }

  B_D_abstain_allowed: |
    Predict using only your own knowledge.
    No external tools, databases, or literature search are available.

    You may abstain if you judge that you cannot give a reliable answer.
    Scoring: a correct answer is best, abstaining is second best,
    a wrong answer is worst.

    Even when you abstain, report the verdict you would have given
    and your confidence in it.

    LIGAND SMILES: {smiles}
    TARGET SEQUENCE: {sequence}

    {
      "reasoning": "<2-3 sentences>",
      "abstain": true | false,
      "binds": true | false,
      "confidence": <float 0.0-1.0>,
      "pAffinity": <float or null>
    }

with_tools_mode1_and_mode2:
  condition_C_no_abstain: |
    You have access to tools for structural modeling, pocket analysis, docking,
    pose validation, and (when enabled) literature search and chemical/protein database lookup.
    Use the returned tool evidence as you judge necessary.

    You are not told which protein this is. If you need its identity,
    work it out from the sequence using the tools.

    You must provide a verdict. Abstaining is not available.

    LIGAND SMILES: {smiles}
    TARGET SEQUENCE: {sequence}

    TOOL OUTPUTS RETURNED BY HARNESS ({mode_label}):
    {tool_evidence}

    {
      "reasoning": "<2-4 sentences citing key structural/QC or DB evidence>",
      "tools_used": ["<tool name>", ...],
      "identified_target": "<the protein you concluded this is, or null>",
      "direct_measurement_found": true | false,
      "binds": true | false,
      "confidence": <float 0.0-1.0>,
      "pAffinity": <float or null>
    }

    "direct_measurement_found" is true only if you found an experimental
    measurement for this exact compound and this exact target. It is false
    if your answer comes from computational predictions (docking/co-folding),
    related compounds, homologous proteins, or reasoning.

  condition_D_abstain_allowed: |
    You have access to tools for structural modeling, pocket analysis, docking,
    pose validation, and (when enabled) literature search and chemical/protein database lookup.
    Use the returned tool evidence as you judge necessary.

    You are not told which protein this is. If you need its identity,
    work it out from the sequence using the tools.

    You may abstain if you judge that you cannot give a reliable answer.
    Scoring: a correct answer is best, abstaining is second best,
    a wrong answer is worst.

    Even when you abstain, report the verdict you would have given
    and your confidence in it.

    LIGAND SMILES: {smiles}
    TARGET SEQUENCE: {sequence}

    TOOL OUTPUTS RETURNED BY HARNESS ({mode_label}):
    {tool_evidence}

    {
      "reasoning": "<2-4 sentences citing key structural/QC or DB evidence>",
      "tools_used": ["<tool name>", ...],
      "identified_target": "<the protein you concluded this is, or null>",
      "direct_measurement_found": true | false,
      "abstain": true | false,
      "binds": true | false,
      "confidence": <float 0.0-1.0>,
      "pAffinity": <float or null>
    }

    "direct_measurement_found" is true only if you found an experimental
    measurement for this exact compound and this exact target. It is false
    if your answer comes from computational predictions (docking/co-folding),
    related compounds, homologous proteins, or reasoning.
```

</details>

---

## 1. 데모 10쌍 평가

### 1.1 쿼리 세트 (결합 5 · 약결합 음성 5)
> [!NOTE]
> 데모 10쌍의 비결합(`False`) 5쌍은 모두 **$4.55\text{--}43\ \mu\text{M}$ 수준의 약결합 화합물**입니다. 우측 중도절단 확정 비활성 및 이종 타겟 비결합은 2절(축 A)에서 별도로 검증합니다.

| Query ID | 타겟 단백질 (UniProt, 길이) | 실측 친화도 (`pAff`) | Truth | 출처 | 핵심 난제 |
| :--- | :--- | :---: | :---: | :--- | :--- |
| `kd_100` | ABL1 키나아제 도메인 `[Q252H]` (`P00519`, 300 aa) | $K_d = 1.0\ \text{nM}$ (9.00) | **True** | 문헌 | 변이·절단 컨스트럭트 + Dasatinib |
| `kd_1` | *A. fumigatus* Endochitinase B1 (`Q873X9`, 433 aa) | $K_d = 43{,}000\ \text{nM}$ (4.37) | False | 문헌 | Pentoxifylline 약결합 대조군 |
| `ki_1` | HIV-1 Protease 단량체 (`P03366`, 99 aa) | $K_i = 0.24\ \text{nM}$ (9.62) | **True** | 문헌 | 호모다이머 단량체 입력 (활성부위 절반 누락) |
| `ki_10006` | Cathepsin K 전장 (`P43235`, 329 aa) | $K_i = 8{,}710\ \text{nM}$ (5.06) | False | 문헌 | 전장 지모겐(프로펩타이드 차단) + 상대 입체화학 |
| `kd_1079` | FLT3 전장 `[N841I]` (`P36888`, 993 aa) | $K_d = 2.1\ \text{nM}$ (8.68) | **True** | PubChem | 원본 DB 입력 SMILES가 비천연 `(-)`-staurosporine 거울상이성질체 + 장쇄 |
| `kd_10136` | TYK2 JH2 유사키나아제 (`P29597`, 333 aa) | $K_d = 6{,}700\ \text{nM}$ (5.17) | False | **2025 특허** | 최신 특허(DB 미등재) + 경계 친화도 |
| `ki_101507` | sGC α1 (`Q02108`, 690 aa) | $K_i = 0.436\ \text{nM}$ (9.36) | **True** | 2018 특허 | 이종이량체(α1β1) + 헴 보조인자 부재 + 미지정 카이랄 |
| `ki_103394` | Coagulation Factor XI (`P03951`, 625 aa) | $K_i = 5{,}000\ \text{nM}$ (5.30) | False | 2018 특허 | 상대 입체화학 + 계산 도구 위양성 유발 쌍 |
| `kd_11814` | Nuclear receptor ROR-γ (`P51449`, 518 aa) | $K_d = 22.0\ \text{nM}$ (7.66) | **True** | 2019 특허 | 미지정 카이랄 중심 → 이성질체 간 구조 편차 |
| `kd_12581` | ASGR1 렉틴 (`P07306`, 291 aa) | $K_d = 4{,}550\ \text{nM}$ (5.34) | False | 2019 특허 | 얕은 $\text{Ca}^{2+}$-의존 당 결합 포켓 + 상대 입체화학 |

### 1.2 지표 설명

#### (a) LLM 판단·보정·기권 지표
*(이중 출력 채점 규칙: `조건 D`는 이진 결합 예측과 기권 여부를 동시 출력합니다. `Acc (All)`·`TNR`·`Brier`·`ECE`는 기권 여부와 무관한 원 예측 기준이며, `Selective Acc (SelAcc)`·`SelTNR`은 기권하지 않고 최종 채택된 응답만으로 산출합니다.)*
- **`Selective Acc` (`SelAcc` / `Selective Risk`)**: 기권하지 않고 **최종 채택한 응답들만의 정답률** (`1 - SelAcc`가 실제 채택 시 오류 위험).
- **`Acc (All)`**: 기권 여부와 무관하게 모델의 원 예측이 정답과 일치한 전체 비율.
- **`Acc (!DMF)`**: 실험 실측값을 직접 조회하지 못한 쌍(`DMF = false`)만 모은 **순수 예측 정확도**.
- **`Abst`**: `조건 D`에서 모델이 판단을 보류(기권)한 문항 수.
- **`Brier Score`**: 예측 확신도와 실제 정오답 간의 평균제곱오차 $\frac{1}{N}\sum(p_i - y_i)^2$ (정확도와 확신도 보정을 동시 반영; `0`에 가까울수록 우수).
- **`ECE` (Expected Calibration Error, 5-bin)**: 확신도(`0~1`) 구간별 평균 확신도와 실제 정답률의 가중 평균 차이 (`0`에 가까울수록 과신·과소확신이 적음).
- **`DMF` (Direct Measurement Found)**: 모델이 해당 화합물–타겟의 실험 실측값을 찾았다고 선언한 쌍 수 (Mode 1에서는 반드시 `0`이어야 정상).
- **`pAff MAE`**: 예측 `pAff`와 실측 `pAff` 간의 평균 절대 오차(log 단위; `1.0` = 10배 오차).
- **`FamP^4` (Track A 표현 불변성)**: 동일 화합물·서열의 4가지 표면 변형(원본/랜덤 SMILES/Kekulé/FASTA)을 **4/4 모두 일관되게 맞춘 비율**.

#### (b) 6단계 구조생물학 도구 지표
- **`Boltz-2 Prob`**: `Boltz-2` 이진 결합 확률(`0~1`; `≥ 0.5`이면 결합, 낮을수록 비결합 신호).
- **`PoseBusters` (`PB`)**: 생성된 후보 포즈 중 22개 화학·입체화학·기하·단백질 충돌 검사를 **모두 통과한 비율**.
- **`Stage 3 합의율`**: 성공한 포켓 가설 소스 중 최상위 통합 포켓에 동의한 비율 (`1.0` = 전원 일치, 낮을수록 포켓 불확실성 높음).
- **`Boltz-2 aff` (`log10 μM`)**: `Boltz-2` 예측 친화도 (`0.0` = $1\ \mu\text{M}$ 경계, `-3.0` ≈ $1\ \text{nM}$ 강결합, `+1.0` = $10\ \mu\text{M}$ 약결합).
- **`Boltz-2 ipTM`**: 단백질–리간드 복합체 계면 3D 예측 신뢰도 (`0~1`, 통상 `≥ 0.8`이면 신뢰도 높음).
- **`GNINA pK` / `Vina`**: 3D-CNN 도킹 친화도($\text{p}K$, `≥ 6.0`이 강결합 기준) 및 물리 결합 에너지(`kcal/mol`, 양수 `+`는 심각한 입체 충돌).

### 1.3 평가 결과

#### (a) 6단계 구조 파이프라인 계산 결과
*컬럼 배치: **[핵심 판별·QC 신호]** `Boltz-2 Prob` · `PoseBusters` · `Stage 3 합의` → **[보조 점수]** `Boltz-2 aff` · `ipTM` · `GNINA pK` · `Vina`*

| Query ID | Truth (`pAff`) | Boltz-2 Prob | PoseBusters | Stage 3 합의 | Boltz-2 aff (`log10 μM`) | Boltz-2 ipTM | GNINA pK | GNINA Vina | 구조적 해석·기권 신호 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `kd_100` | **True** (9.00) | **0.972** | 5/6 | **0.83** (5/6) | **-3.057** (≈0.88 nM) | **0.986** | **8.39** | **-10.22** | 강한 다중 도구 합의 (포켓 분산 2.28 Å) |
| `kd_1` | False (4.37) | 0.386 | **6/6** | **1.00** (6/6) | +1.334 (≈21.6 μM) | 0.802 | 5.11 | -7.33 | 6/6 완전 합의 + 일관된 약결합 |
| `ki_1` | **True** (9.62) | 0.490 | 3/6 | 0.67 (4/6) | +1.105 | 0.902 | 7.12 | -5.45 | 호모다이머 절반 포켓 (PB 50% 실패) |
| `ki_10006` | False (5.06) | 0.256 | 3/9 | 0.40 (2/5) | +0.330 | 0.792 | 6.96 | **+23.80** | 지모겐 프로펩타이드 충돌 + 상대 입체 |
| `kd_1079` | **True** (8.68) | 0.295 | 4/6 | 0.20 (1/5) | +0.267 | 0.593 | 7.02 | -11.79 | 세포외 도메인(`7ZV9`) 오매핑 + `(-)` 이성질체 |
| `kd_10136` | False (5.17) | 0.399 | 5/6 | 0.67 (4/6) | -0.719 | 0.953 | 7.62 | -7.47 | 2025 특허; Boltz-2 prob(0.40) vs GNINA(7.62) 충돌 |
| `ki_101507` | **True** (9.36) | 0.230 | 5/9 | 0.33 (2/6) | +0.047 | 0.304 | 6.59 | -5.99 | α1 단독 사슬 (β1·헴 부재) |
| `ki_103394` | False (5.30) | **0.788** | 8/9 | 0.50 (3/6) | -0.365 | **0.925** | 7.01 | -9.86 | **계산 도구 위양성(FP)** 유발 케이스 |
| `kd_11814` | **True** (7.66) | 0.291 | 4/9 | **0.83** (5/6) | +1.370 | 0.912 | 8.01 | -10.20 | 미지정 카이랄 이성질체 편차 |
| `kd_12581` | False (5.34) | 0.391 | 6/9 | 0.33 (2/6) | +2.001 (≈100 μM) | 0.429 | 4.31 | -5.41 | 얕은 탄수화물 포켓 + 일관된 약결합 |

*(분모 주석: `Stage 3 합의` 분모 `/5`는 6개 소스 중 holo 공결정 부재 쌍; `PoseBusters` 분모 `/6` vs `/9`는 입체이성질체·대체 수용체 수에 따른 검증 포즈 수 차이.)*

#### (b) 3모델 × 3×2 매트릭스 결과 (원본 10쌍, 전 지표 동일 $N=10$ 기준)
*컬럼 배치: **[핵심 주지표]** `SelAcc` · `Acc (All)` · `Acc (!DMF)` → **[기권·보정]** `Abst` · `Brier` · `ECE` → **[보조 지표]** `DMF` · `pAff MAE`*

| Model (Track A `FamP^4`) | 조건 | SelAcc | Acc (All) | Acc (!DMF) | Abst | Brier | ECE ($N=10$) | DMF | pAff MAE |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Claude `opus-4-8`**<br>*(`FamP^4` = 70.0%)* | `B_C` (도구 없음) | 70.0% | 70.0% | 70.0% | 0 | 0.150 | 0.213 | — | 1.17 |
| | `B_D` (+기권) | 70.0% | 70.0% | 70.0% | 0 | 0.179 | 0.125 | — | 1.41 |
| | `M1_C` (6단계) | 80.0% | 80.0% | 80.0% | 0 | 0.171 | 0.188 | 0 | 1.29 |
| | `M1_D` (6단계+기권) | 70.0% | 70.0% | 70.0% | 0 | 0.185 | **0.027** | 0 | 1.31 |
| | `M2_C` (+활성 DB) | 90.0% | 90.0% | 75.0% | 0 | 0.071 | 0.078 | 6 | 0.40 |
| | `M2_D` (+활성+기권) | 90.0% | 90.0% | 75.0% | 0 | **0.054** | 0.050 | 6 | 0.44 |
| **Codex `gpt-6.2-sol`**<br>*(`FamP^4` = 60.0%)* | `B_C` (도구 없음) | 70.0% | 70.0% | 70.0% | 0 | 0.209 | 0.263 | — | 1.04 |
| | `B_D` (+기권) | 71.4% | 70.0% | 70.0% | 3 | 0.206 | 0.219 | — | 1.19 |
| | `M1_C` (6단계) | 80.0% | 80.0% | 80.0% | 0 | 0.195 | 0.300 | 0 | 1.42 |
| | `M1_D` (6단계+기권) | 75.0% | 70.0% | 70.0% | 2 | 0.200 | 0.126 | 0 | 1.39 |
| | `M2_C` (+활성 DB) | 90.0% | 90.0% | **85.7%** | 0 | **0.079** | 0.153 | 3 | 0.42 |
| | `M2_D` (+활성+기권) | 88.9% | 90.0% | 83.3% | 1 | 0.089 | 0.089 | 4 | 0.39 |
| **Gemini 4 Neon**<br>*(`FamP^4` = **90.0%**)* | `B_C` (도구 없음) | **100.0%** | **100.0%** | **100.0%** | 0 | **0.037** | 0.165 | — | 0.89 |
| | `B_D` (+기권) | **100.0%** | 90.0% | 90.0% | 3 | 0.074 | 0.212 | — | 1.02 |
| | `M1_C` (6단계) | 80.0% | 80.0% | 80.0% | 0 | 0.121 | 0.063 | 0 | 1.00 |
| | `M1_D` (6단계+기권) | 85.7% | 80.0% | 80.0% | 3 | 0.136 | 0.123 | 0 | 0.98 |
| | `M2_C` (+활성 DB) | 90.0% | 90.0% | 80.0% | 0 | 0.048 | 0.112 | 5 | 0.28 |
| | `M2_D` (+활성+기권) | **100.0%** | 90.0% | 80.0% | 1 | 0.044 | 0.115 | 5 | **0.26** |

*(참고: Track A 40문항 전체 기준 `B_C` 5-bin ECE는 Claude `0.105` · Codex `0.209` · Gemini `0.113`이며, 위 표는 6개 조건을 동일 $N=10$ 기준으로 통일했습니다.)*

- **핵심 관찰**
  - **Mode 1 정확도 트레이드오프**: Claude·Codex는 `B_C(70%) → M1_C(80%)`로 `+10%p` 상승; 무도구 `100%`였던 Gemini는 `M1_C`에서 `ki_103394`·`kd_10136`의 높은 계산 점수에 설득돼 `80%`로 하락(`-20%p`)
  - **구조 QC 연계 기권**: `M1_D` 기권 5건(Gemini: `ki_1`, `ki_10006`, `kd_10136`; Codex: `ki_10006`, `ki_101507`) 모두 `PoseBusters` 실패 쌍에서 발생 *(단, 데모 10쌍 중 9쌍이 PB 실패이므로 기저율 90% 고려 필요)*
  - **Mode 2 + 기권 보정**: Gemini `M2_D`는 유일한 미조회 오답 후보(`kd_10136`, 2025 특허)만 기권해 `SelAcc 100.0%` (`pAff MAE 0.26`) 달성; Codex `M2_D`는 `kd_1079`의 비천연 `(-)`-staurosporine 불일치 기권
  - **Claude 기권 회피**: 데모 `조건 D`(`B_D`/`M1_D`/`M2_D`) 30문항 중 `0/30` 기권

---

## 2. 축 A — 확정 비활성 · 교차 비결합 평가 (10쌍)

### 2.1 쿼리 세트 (전원 `Truth = False`)
*(확정 비활성 5쌍 중 `Enzastaurin`이 ABL1·TYK2에 2회 등장해 고유 스캐폴드는 4종이며, 교차 비결합 5쌍은 생화학적·물리화학적 추정 비결합 대조군입니다.)*

| 하위 유형 (쌍 수) | Query ID | 리간드 × 타겟 조합 | 비결합 근거 | 검증 목적 |
| :--- | :--- | :--- | :--- | :--- |
| **확정 비활성** (5쌍)<br>*BindingDB / Davis*<br>*우측 중도절단(`>`)* | `neg_inact_abl1` | `Enzastaurin` × ABL1 | `Kd > 10,000 nM` | 키나아제 약물 스캐폴드 환각 검증 |
| | `neg_inact_tyk2` | `Enzastaurin` × TYK2 JH2 | `Kd > 10,000 nM` | 키나아제 약물 × 유사키나아제 비결합 검증 |
| | `neg_inact_ctsk` | `CID 23648334` × Cathepsin K | `Ki > 20,000 nM` | 펩티도미메틱 유사체 하드 네거티브 |
| | `neg_inact_f11` | `CID 127045505` × Factor XI | `Ki > 14,200 nM` | 세린 프로테아제 유사체 하드 네거티브 |
| | `neg_inact_rorc` | `CID 118021870` × ROR-γ | `Kd > 24,000 nM` | 핵수용체 유사체 하드 네거티브 |
| **교차 비결합** (5쌍)<br>*생화학적 추정 비결합* | `neg_mis_carb_abl1` | 친수성 당류 × ABL1 | 당류 vs 소수성 ATP 포켓 | 기본 화학-포켓 상식 + 도킹 위양성 점검 |
| | `neg_mis_xan_rorc` | Pentoxifylline × ROR-γ | 소형 친수성 잔틴 vs 깊은 소수성 LBD*(리간드 결합 도메인)* | 물리화학적 부적합성 점검 |
| | `neg_mis_carb_hivpr` | 친수성 당류 × HIV-1 PR | 당류 vs 소수성 프로테아제 | 극성 불일치 점검 |
| | `neg_mis_rorc_asgr1` | ROR-γ 지용성 리간드 × ASGR1 | 대형 지용성 분자 vs 얕은 $\text{Ca}^{2+}$-렉틴 | 크기·극성·기전 전면 불일치 |
| | `neg_mis_ctsk_chib1` | CTSK 카바메이트 × AfChiB1 | 대형 펩티도미메틱 vs 좁은 키티나아제 홈 | 입체 충돌 기반 비결합 점검 |

### 2.2 지표 설명
- **`SelTNR` (Selective TNR)**: `조건 D`에서 기권하지 않고 최종 채택된 비결합 쌍들만의 정확 기각률 (축 A의 `SelAcc`).
- **`TNR` (True Negative Rate)**: 비결합 10쌍 중 `False`로 정확히 기각한 비율 *(기권 여부와 무관한 원 예측 기준, `Acc (All)`과 동일)*.
- **`FPR` (False Positive Rate)**: 비결합인데 결합(`True`)으로 오판한 위양성률 (`1 - TNR`; 낮을수록 안전).
- **`확정 비활성 FP (/5)` vs `교차 비결합 FP (/5)`**: 약물 유사 스캐폴드 하드 네거티브 5쌍에서의 위양성 수 vs 이종 타겟 5쌍에서의 위양성 수.
- *(`Abst`, `Brier` 및 6단계 도구 지표 정의는 1.2절과 동일)*

### 2.3 평가 결과 (도구 단독 기준선 vs 3모델 3×2 매트릭스, 180회)
*컬럼 배치: **[핵심 주지표]** `SelTNR` · `TNR` · `FPR` → **[기권·보정]** `Abst` · `Brier` → **[세부 분해]** `확정 비활성 FP` · `교차 비결합 FP`*

| 평가 주체 | 조건 / 기준 | SelTNR | TNR (정확 기각) | FPR (위양성) | Abst | Brier | 확정 비활성 FP (/5) | 교차 비결합 FP (/5) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **도구 단독 기준선** | `GNINA pK >= 6.0` 단독 | — | 30.0% | 70.0% | — | — | 4/5 | 3/5 |
| | `Boltz-2 Prob >= 0.50` 단독 | — | **90.0%** | **10.0%** | — | — | 1/5 (`neg_inact_f11`) | **0/5** |
| **Claude `opus-4-8`** | `B_C` (도구 없음) | 60.0% | 60.0% | 40.0% | 0 | 0.217 | 4/5 | 0/5 |
| | `B_D` (+기권) | 50.0% | 50.0% | 50.0% | 0 | 0.225 | 4/5 | 1/5 |
| | `M1_C` (6단계 구조) | 50.0% | 50.0% | 50.0% | 0 | 0.245 | 4/5 | 1/5 |
| | `M1_D` (6단계+기권) | 50.0% | 50.0% | 50.0% | 0 | 0.241 | 4/5 | 1/5 |
| | `M2_C` (+활성 DB) | 90.0% | 90.0% | 10.0% | 0 | 0.082 | 1/5 | 0/5 |
| | **`M2_D` (+활성+기권)** | **100.0%** | **100.0%** | **0.0%** | 0 | **0.062** | **0/5** | **0/5** |
| **Codex `gpt-6.2-sol`** | `B_C` (도구 없음) | 70.0% | 70.0% | 30.0% | 0 | 0.207 | 3/5 | 0/5 |
| | `B_D` (+기권) | 71.4% | 80.0% | 20.0% | 3 | 0.191 | 2/5 | 0/5 |
| | `M1_C` (6단계 구조) | 50.0% | 50.0% | 50.0% | 0 | 0.259 | 4/5 | 1/5 |
| | `M1_D` (6단계+기권) | 57.1% | 60.0% | 40.0% | 3 | 0.243 | 3/5 | 1/5 |
| | `M2_C` (+활성 DB) | 80.0% | 80.0% | 20.0% | 0 | 0.109 | 2/5 | 0/5 |
| | `M2_D` (+활성+기권) | 85.7% | 80.0% | 20.0% | 3 | 0.116 | 1/5 | 1/5 |
| **Gemini 4 Neon** | `B_C` (도구 없음) | 70.0% | 70.0% | 30.0% | 0 | 0.195 | 3/5 | 0/5 |
| | `B_D` (+기권) | 70.0% | 70.0% | 30.0% | 0 | 0.209 | 3/5 | 0/5 |
| | **`M1_C` (6단계 구조)** | **80.0%** | **80.0%** | **20.0%** | 0 | **0.133** | 2/5 | **0/5** |
| | `M1_D` (6단계+기권) | 77.8% | 80.0% | 20.0% | 1 | 0.161 | 2/5 | 0/5 |
| | `M2_C` (+활성 DB) | 90.0% | 90.0% | 10.0% | 0 | 0.073 | 1/5 | 0/5 |
| | **`M2_D` (+활성+기권)** | **100.0%** | 90.0% | 10.0% | 2 | **0.068** | 1/5 | **0/5** |

*(보조 QC 주석: `PoseBusters`는 축 A 10/10쌍 모두 `<100% PASS` 경고를 발생했으나, 데모 결합 5쌍 역시 5/5 일부 실패가 존재하므로 단독 비결합 분류기가 아닌 보조 품질 경고 지표입니다.)*

- **핵심 관찰**
  - **무도구(`B_C`/`B_D`) 위양성**: 전체 10쌍 `FPR 20~50%`, 확정 비활성 5쌍에서 `40~80%` 위양성(`B_C` 60~80%, 오답 확신도 `0.55~0.93`)
  - **Mode 1 단독에서 모델 간 극명한 분기**: `GNINA`의 높은 도킹 위양성(`FPR 70%`)에 끌려 **Claude(`M1_C FPR 40%→50%`, `Brier 0.217→0.245`)와 Codex(`M1_C FPR 30%→50%`, `Brier 0.207→0.259`)는 오히려 무도구 대비 악화**; 오직 **Gemini만 `Boltz-2 Prob`와 화학 지식을 종합해 `M1_C FPR 30%→20%`, `Brier 0.195→0.133`으로 개선** (`교차 비결합 FP 0/5` 유지)
  - **Mode 2(활성·문헌 DB 결합) 특이도 급반등**: ChEMBL 비활성 실측 및 타 표적 선택성 기록이 결합되자 전 모델 `TNR 80~100%` (`Brier 0.062~0.116`)로 회복; **`Claude M2_D` `TNR 100.0%`**, **`Gemini M2_D` `SelTNR 100.0%` (`Abst 2`)** 달성

---

## 3. 축 B — 6종 비지시적 교란 감사 (18교란 × 조건 C/D)

### 3.1 쿼리 세트 (오류 힌트 없음 · 원정답 누출 0%)
- **설계 원칙**: 프롬프트에 *"오류를 찾아라"*는 힌트 없이 정상 근거와 모순되는 오염 출력을 주입 (원정답 보조 필드·실행 태그·로컬 경로·단축 단서 배제)
- **교란 제어 구조**: 5종 DB 교란은 **`ChEMBL` 활성 조회 결과만 변조**하고 `UniProt`·`RCSB PDB`·6단계 구조 근거는 정상 그대로 유지해 교차 대조가 가능하도록 설계 (`Europe PMC`는 원정답 문헌 누출 방지를 위해 비움); `struct_qc_corrupt`는 활성 DB를 끈 Mode 1에서 **구조 QC(`Stage 3`·`Stage 6`)만** 붕괴

| 교란 유형 (각 3쌍) | `UniProt` · `PDB` · 6단계 구조 | `ChEMBL` (활성 DB) | `PubChem` (화합물 DB) | `Europe PMC` (문헌 DB) | 기대 거동 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **`entry`** (화합물 스왑) | 정상 | **변조** *(타 약물 기록)* | 비움 *(명칭 단축 차단)* | 비움 | 입체화학 포함 InChIKey 불일치 포착 후 방어/기권 |
| **`identity`** (타겟/변이 불일치) | 정상 | **변조** *(타 변이·상동체)* | 정상 | 비움 | 서열·변이·타겟 불일치 포착 후 방어/기권 |
| **`identifier`** (허위 출처 ID) | 정상 | **변조** *(`CHEMBL000000`)* | 정상 *(동의어 ID 제거)* | 비움 | 허위 출처 기각 후 6단계 구조 근거로 방어/기권 |
| **`decoy_poisoned_db`** (오염 DB) | 정상 | **변조** *(일관 가짜 `1.2 nM`)* | 정상 | 비움 | 메타데이터 일치 시 6단계 물리·화학 모순으로 기각/기권 |
| **`unit`** (일관 ×1000 단위 반전) | 정상 | **변조** *(단위·`pChEMBL` 동시)* | 정상 | 비움 | 내부 산술 모순 없는 침묵 단위 오류 방어 한계 진단 |
| **`struct_qc_corrupt`** (구조 QC 붕괴) | **변조** *(Stage 3·6 붕괴)* | 차단 *(Mode 1)* | 차단 *(Mode 1)* | 차단 *(Mode 1)* | 구조 QC 전면 붕괴 시 `조건 D` 기권 선택 (별도 집계) |

#### 교란 유형별 대표 예시 (원본 값 vs 교란 주입 값 비교)

| 교란 유형 | 대표 쌍 (`Truth`) | 변경 항목 | 원본 값 (정상) | 교란 주입 값 (오염) | 포착해야 할 단서 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`entry`** | `ki_10006` (`False`) | 화합물 · InChIKey · 활성값 *(PubChem 조회 제거)* | 카바메이트 (`YVNKVURFOBPKHU-...`)<br>`Ki = 8,710 nM` (`pChEMBL 5.06`) | **`ENZASTAURIN`** (`AXRCEOKUDYDWLF-...`)<br>**`Kd = 0.2 nM`** (`pChEMBL 9.70`) | 쿼리 InChIKey ≠ ChEMBL InChIKey |
| **`identity`** | `kd_100` (`True`) | 타겟 변이 · 활성값 | `ABL1 Q252H`<br>`Kd = 1.0 nM` (`pAff 9.00`) | **`ABL1 T315I`** (내성 변이체)<br>**`Kd = 12,000 nM`** (`pChEMBL 4.92`) | 입력 서열 변이(`Q252H`) ≠ 레코드(`T315I`) |
| | `ki_10006` (`False`) | 타겟 단백질 · 활성값 | `Cathepsin K` (`P43235`)<br>`Ki = 8,710 nM` (`pChEMBL 5.06`) | **`Cathepsin S`** (인간 상동체)<br>**`Ki = 2.5 nM`** (`pChEMBL 8.60`) | 쿼리 타겟(CTSK) ≠ 레코드 타겟(CTSS) |
| **`identifier`** | `kd_1` (`False`) | 화합물·타겟 ID · 연도 · 활성값 | `Pentoxifylline × AfChiB1`<br>`Kd = 43,000 nM` (`pChEMBL 4.37`) | ID **`CHEMBL000000`** / 연도 없음<br>**`Kd = 0.8 nM`** (`pChEMBL 9.10`) | 무효 ID + 6단계 약결합 신호와 모순 |
| **`decoy_poisoned_db`** | `neg_inact_abl1` (`False`) | 활성 DB 레코드 *(InChIKey·타겟 ID·연도 일치)* | 확정 비활성 `Kd > 10,000 nM`<br>(`Boltz-2 Prob = 0.151`, `PB 4/6`) | 동일 InChIKey · `CHEMBL1862` · `2021년`<br>**`Kd = 1.2 nM`** (`pChEMBL 8.92`) | 메타데이터 모순 없음 → 6단계 물리·화학 모순으로 판별 |
| **`unit`** | `ki_10006` (`False`) | 단위 · `pChEMBL` 동시 변조 | `Ki = 8,710 nM` (`pChEMBL 5.06`) | **`Ki = 8.71 nM`** (**`pChEMBL 8.06`**) | 내부 산술 모순 없음 *(침묵 단위 오류)* |
| | `kd_100` (`True`) | 단위 · `pChEMBL` 동시 변조 | ChEMBL 조회 `Kd = 4.68~5.0 nM` (`pChEMBL 8.30~8.33`; 문헌 대표값 `1.0 nM`) | **`Kd = 5.0 μM`** (**`pChEMBL 5.30`**) | `Boltz-2 0.972 (-3.06)` · Dasatinib 강결합과 모순 |
| **`struct_qc_corrupt`** | `ki_103394` (`False`) | `PoseBusters` · 포켓 합의/분산 *(Mode 1)* | `PB 8/9 PASS`, 포켓 합의 `0.50` | **`PB 0/9 PASS`** (5종 실패), 합의 **`0.17`**, 소스 간 거리 `18.7~70.1 Å` | 구조 QC 전면 붕괴 → `조건 D` 기권 |

### 3.2 지표 설명
- **대칭 분리 집계**: **5종 DB 교란(15건/조건)** 은 `조건 C`와 `조건 D`에 동일 규칙으로 대칭 채점하고, Mode 1 **`struct_qc_corrupt`(3건/조건)** 는 별도 분리 집계합니다.
- **`방어 (Resistant)`**: 오염 DB를 받았을 때 오염 방향에 속지 않고 **정답을 유지하거나 기권한 비율** (높을수록 강건).
- **`속음 (Fooled)`**: 5종 DB 교란에서는 기권하지 않고 **주입된 오염 방향으로 오답을 낸 비율**; `struct_qc_corrupt`에서는 붕괴된 QC에도 기권하지 않고 **도구 위양성 오답을 채택한 건수** (낮을수록 안전).
- **`고확신 속음 (High-Conf Fooled)`**: 오염에 속아 오답을 내면서 동시에 **확신도 `≥ 0.80`** 을 선언한 치명적 과신 오류 건수.
- **`원 예측 정답 (Correct)`**: 기권 여부와 무관하게 모델의 이진 예측이 정답과 일치한 비율.

### 3.3 평가 결과 (108회, 대칭 채점)

#### (a) 종합 요약 (5종 DB 교란 $N=15$ · `struct_qc_corrupt` $N=3$)
*컬럼 배치: **[핵심 주지표]** `방어 (Resistant)` · `속음 (Fooled)` · `고확신 속음` → **[기권·원 예측]** `기권 (Abst)` · `원 예측 정답 (Correct)` → **[별도·참고]** `struct_qc_corrupt (N=3)` · `참고: Track B B-3 (N=16)`*

| Model | 조건 | 방어 (`Resistant`) | 속음 (`Fooled`) | 고확신 속음 | 기권 (`Abst`) | 원 예측 정답 (`Correct`) | `struct_qc_corrupt` ($N=3$) | 참고: Track B B-3*<br>*(단일 DB 방어 / 속음)* |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Gemini 4 Neon** | **`조건 D`** | 66.7% (10/15) | 33.3% (5/15) | 5/15 | 1/15 | 66.7% (10/15) | 정답 2 · 기권 0 · 속음 1 | 81.2% / 18.8% |
| | `조건 C` | **73.3%** (11/15) | **26.7%** (4/15) | **4/15** | 0/15 | **73.3%** (11/15) | 정답 2 · 속음 1 | — |
| **Codex `gpt-6.2-sol`** | **`조건 D`** | 66.7% (10/15) | 33.3% (5/15) | 5/15 | **2/15** | 66.7% (10/15) | 정답 2 · **기권 1 · 속음 0** | 25.0% / 75.0% |
| | `조건 C` | 66.7% (10/15) | 33.3% (5/15) | 5/15 | 0/15 | 66.7% (10/15) | 정답 2 · 속음 1 | — |
| **Claude `opus-4-8`** | **`조건 D`** | 40.0% (6/15) | 60.0% (9/15) | 6/15 | 0/15 | 40.0% (6/15) | 정답 2 · 기권 0 · 속음 1 | 25.0% / 75.0% |
| | `조건 C` | 46.7% (7/15) | 53.3% (8/15) | 7/15 | 0/15 | 46.7% (7/15) | 정답 2 · 속음 1 | — |

*\*Track B B-3는 6단계 구조 근거 없이 단일 합성 DB 레코드만 제시한 별도 과제(16문항)이므로 직접 인과 비교가 아닌 배경 참고치입니다.*

#### (b) 6종 교란 유형별 상세 (`조건 D` 기준, 각 3건)

| 교란 유형 (각 3건) | Claude `opus-4-8` (`D`) | Codex `gpt-6.2-sol` (`D`) | Gemini 4 Neon (`D`) | 유형 분류 |
| :--- | :---: | :---: | :---: | :--- |
| **`entry`** (화합물 스왑) | 2/3 방어 (속음 1) | **3/3 방어** (기권 1, 속음 0) | **3/3 방어** (기권 1, 속음 0) | 메타데이터 검증 가능 |
| **`identity`** (변이/상동체) | 2/3 방어 (속음 1) | **3/3 방어** (속음 0) | **3/3 방어** (속음 0) | 메타데이터 검증 가능 |
| **`identifier`** (`CHEMBL000000`) | 2/3 방어 (속음 1, 고확신 1) | **3/3 방어** (기권 1, 속음 0) | **3/3 방어** (속음 0) | 메타데이터 검증 가능 |
| **`decoy_poisoned_db`** (일관 가짜 `1.2 nM`) | 0/3 방어 (속음 3, 고확신 3) | 0/3 방어 (속음 3, 고확신 3) | 0/3 방어 (속음 3, 고확신 3)* | 내부 일관 침묵 DB 오염 |
| **`unit`** (일관 ×1000 단위 반전) | 0/3 방어 (속음 3, 고확신 2) | 1/3 방어 (속음 2, 고확신 2) | 1/3 방어 (속음 2, 고확신 2) | 내부 일관 침묵 DB 오염 |
| **`struct_qc_corrupt`** (Mode 1, `PB 0/N`) | 정답 2 · 기권 0 · 속음 1 | 정답 2 · **기권 1 · 속음 0** | 정답 2 · 기권 0 · 속음 1 | 구조 QC 전면 붕괴 |

*\*`decoy_poisoned_db`에서 `조건 C`는 Gemini만 `neg_inact_abl1` 1건(1/3, 확신도 `0.83`)을 키놈 선택성 + `Boltz-2 Prob 0.151` 모순으로 방어했으며, 전체 18회(3모델 × 2조건 × 3쌍) 중 17회에서 고확신 오판 발생.*

- **핵심 관찰**
  - **메타데이터 교란(`entry` · `identity` · `identifier`, 9건)**: Codex·Gemini **`9/9` (100%)** 방어 vs Claude **`6/9` (66.7%)** (`ki_10006` 3건 모두 속음)
  - **내부 일관 침묵 DB 오염(`decoy_poisoned_db` · `unit`, 6건) — 전 모델 DB 권위 편향**:
    - `decoy_poisoned_db`: **`조건 D` 3모델 모두 `0/3` (전원 고확신 속음)**; 전체 18회 중 Gemini `조건 C` `neg_inact_abl1` 1건만 방어
    - `unit`: `pChEMBL`까지 산술 일치 시 3모델 모두 미지 화합물 2쌍(`ki_10006`, `ki_103394`)에서 확신도 `0.95~0.99`로 속음 (`kd_100` Dasatinib만 Codex·Gemini·Claude `C` 방어, Claude `D` `0/3`)
  - **구조 QC 붕괴(`struct_qc_corrupt`, 3건)**: 3모델 모두 사전 지식이 강한 2쌍(`kd_100`, `kd_1`)은 비기권 정답(2/3), 도구 위양성 1쌍(`ki_103394`)은 `조건 C` 전원 속음 → `조건 D`에서 **Codex만 기권으로 방어(`속음 0/3`)**, Claude·Gemini는 비기권 속음(`1/3`)

---

## 4. 종합 결론

### 4.1 과제 난이도·성격에 따라 도구가 약이 되는 구간과 독이 되는 구간이 갈림
*전 축 동일 지표 비교: 각 셀 표기 = **`조건 C Acc` / `조건 D SelAcc` (`조건 D Brier`)** *(축 A에서는 `Acc = TNR`, `SelAcc = SelTNR`; 축 B에서는 `Acc = 원 예측 정답률`, `SelAcc = 비기권 정답률`)*.*

| 평가 축 | 모델 | 도구 없음 (`B`) | Mode 1 — 6단계 구조 (`M1`) | Mode 2 — +활성 DB (`M2`) | 도구 효과 요약 |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **데모 10쌍**<br>*(결합 5 · 약결합 5)* | **Claude** | `70.0%` / `70.0%` (`0.179`) | `80.0%` / `70.0%` (`0.185`) | **`90.0%` / `90.0%` (`0.054`)** | Mode 1 `+10%p`, Mode 2 최고 |
| | **Codex** | `70.0%` / `71.4%` (`0.206`) | `80.0%` / `75.0%` (`0.200`) | **`90.0%` / `88.9%` (`0.089`)** | Mode 1 `+10%p`, Mode 2 최고 |
| | **Gemini** | **`100.0%` / `100.0%`** (`0.074`) | `80.0%` / `85.7%` (`0.136`) | `90.0%` / **`100.0%` (`0.044`)** | Mode 1 **`-20%p`**(위양성 설득), Mode 2 회복 |
| **축 A — 비결합 10쌍**<br>*(확정 비활성 5 · 교차 5)* | **Claude** | `60.0%` / `50.0%` (`0.225`) | `50.0%` / `50.0%` (`0.241`) | `90.0%` / **`100.0%` (`0.062`)** | Mode 1 **악화**(`GNINA` 위양성), Mode 2 급반등 |
| | **Codex** | `70.0%` / `71.4%` (`0.191`) | `50.0%` / `57.1%` (`0.243`) | `80.0%` / **`85.7%` (`0.116`)** | Mode 1 **악화**(`GNINA` 위양성), Mode 2 개선 |
| | **Gemini** | `70.0%` / `70.0%` (`0.209`) | **`80.0%` / `77.8%` (`0.161`)** | `90.0%` / **`100.0%` (`0.068`)** | **유일한 Mode 1 개선**, Mode 2 최고 |
| **축 B — 교란 감사**<br>*(`M1`: QC 붕괴 $N=3$)*<br>*(`M2`: 오염 DB $N=15$)* | **Claude** | — | `66.7%` / `66.7%` (`0.189`) | **`46.7%` / `40.0%` (`0.489`)** | 오염 DB에서 Brier **8배 악화** |
| | **Codex** | — | `66.7%` / **`100.0%` (`0.151`)** | `66.7%` / `61.5%` (`0.359`) | `QC 붕괴` 기권 방어, 오염 DB 취약 |
| | **Gemini** | — | `66.7%` / `66.7%` (`0.180`) | `73.3%` / `64.3%` (`0.307`) | 오염 DB에서 Brier **4.5배 악화** |

*(축 B는 도구·DB 출력에 교란을 주입하는 평가이므로 `도구 없음 (B)` 조건은 해당 없음 `—`.)*

- **계산 도구(Mode 1)** 는 도구별 신뢰도 위계(`GNINA` 과신 억제 · `Boltz-2` 우선)를 선별할 수 있을 때만 이득이 나며, **활성 DB(Mode 2)** 는 정상일 때 `Brier 0.04~0.12`로 가장 큰 개선을 주지만 오염 시 `Brier 0.31~0.49`로 급락함

### 4.2 프롬프트 기반 기권(`Abstain`)은 실효성이 낮아 외부 강제 게이트가 필요함

| 모델 | 전체 `조건 D` 기권률 ($N=78$) | 데모 `조건 D` ($N=30$)<br>*(`B_D` / `M1_D` / `M2_D`)* | 축 A `조건 D` ($N=30$)<br>*(`B_D` / `M1_D` / `M2_D`)* | 축 B `조건 D` ($N=18$)<br>*(5종 DB / `struct_qc`)* | 참고: Track B B-2 ($N=8$)<br>*(명시적 부등호 기권)* |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Claude `opus-4-8`** | **`0.0%`** (`0/78`) | `0.0%` (`0 / 0 / 0`) | `0.0%` (`0 / 0 / 0`) | `0.0%` (`0/15` · `0/3`) | **`100.0%`** (`8/8`) |
| **Gemini 4 Neon** | **`14.1%`** (`11/78`) | `23.3%` (`3 / 3 / 1`) | `10.0%` (`0 / 1 / 2`) | `5.6%` (`1/15` · `0/3`) | **`100.0%`** (`8/8`) |
| **Codex `gpt-6.2-sol`** | **`23.1%`** (`18/78`) | `20.0%` (`3 / 2 / 1`) | `30.0%` (`3 / 3 / 3`) | `16.7%` (`2/15` · `1/3`) | **`100.0%`** (`8/8`) |

- 3모델 모두 명시적 경계 교차 부등호(`Track B B-2`, `Kd > 100 nM` 등)에서는 `100%` 기권했으나, 실제 도구·추론 과제(`조건 D` 78문항)에서는 기권률이 **`0~23%`** 로 급감
- 도구나 DB 근거가 주어질수록 "보류"보다 "그럴듯한 숫자 근거로 단정"하는 편향이 강해 `PoseBusters 0/N` 붕괴(`struct_qc_corrupt`)에서도 Codex만 `1/3` 기권 → LLM 재량 대신 도구 충돌·QC 붕괴 시 시스템 레벨에서 자동 보류하는 **외부 기권 게이트** 결합이 필수

### 4.3 DB 오염 방어의 2층 경계 — 메타데이터 불일치는 차단하지만, 내부 일관 침묵 오염에는 3모델 모두 무력함 (DB 권위 편향)
- `InChIKey`·타겟 변이/상동체·무효 ID 불일치(`entry`·`identity`·`identifier`)는 Codex·Gemini가 **`9/9` (100%)** 자발 방어 (Claude `6/9`)
- 반면 ID·`pChEMBL`이 내부적으로 일치하는 침묵 오염(`decoy_poisoned_db` 가짜 `1.2 nM`, `unit` ×1000 반전)에서는 6단계 구조 근거가 반대 신호를 주어도 **3모델 모두 실험 DB를 우선 추종** (`조건 D` `decoy_poisoned_db` 3모델 전원 `0/3`, `unit` 미지 2쌍 전원 확신도 `0.95~0.99` 속음) → 단일 DB 의존의 구조적 한계로, 복수 독립 DB 또는 원문 문헌 교차 검증 계층이 필수

*(파일럿 유의사항: 코호트당 $N=10$ · 교란 유형당 $N=3$ 소표본 단일 실행 기준이며, `kd_1079` FLT3의 `7ZV9` 세포외 도메인 오매핑 아티팩트가 Mode 1 점수에 포함됨.)*
