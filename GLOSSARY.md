# abstain-dti

약물-타겟 결합 친화도 데이터를 모아 벤치마크를 만드는 저장소의 용어입니다.

## Language

**쌍 (pair)**:
화합물 하나와 단백질 하나의 조합. summary 테이블의 한 행입니다.
_Avoid_: 샘플, 레코드, interaction

**동일성 키 (identity key)**:
두 행이 같은 쌍인지 판정하는 기준. 약물은 InChIKey 27자 전체, 단백질은 서열 exact 일치입니다.
_Avoid_: ID, Drug_ID + Target_ID

**pAffinity**:
결합 친화도를 -log10(몰 농도) 로 바꾼 값. Kd 와 Ki 를 같은 눈금에 놓습니다. pY 6 = 1 µM, pY 5 = 10 µM.
_Avoid_: pY (코드 안에서만), log affinity, score

**검열값 (right-censored)**:
측정 상한(보통 10 µM) 에서도 결합이 보이지 않아 "그 이상" 으로만 알려진 값. TDC 는 상한 숫자 그대로 저장합니다.
_Avoid_: 상한값, 포화값, 음성

**양성 / 음성**:
양성은 pAffinity 5 초과, 음성은 5 이하 (2026-11-13 기준). 라벨은 테이블 컬럼이 아니라 규칙으로만 둡니다.
_Avoid_: active/inactive, binder/non-binder, decoy, 회색 구간 (이전 규칙의 용어)

**측정 (measurement)**:
한 출처가 보고한 값 하나. long 테이블의 한 행입니다. 같은 쌍에 측정이 여럿일 수 있습니다.
_Avoid_: 행, 레코드, 쌍

**대표값**:
같은 쌍의 여러 측정을 하나로 합친 pAffinity. **정확값 (부등호 없는 측정) 만의 median** 입니다.
정확값이 하나도 없는 쌍은 대표값을 비우고 `no_exact_value` 플래그를 답니다 (2026-12-03 변경,
이전 규칙은 "비검열이 없으면 가장 강한 상한" 이었습니다). 근거는 Curate-DTI 와 GenesisPotency-2026
두 공개 데이터셋이 같은 규칙을 쓰는 것입니다.
_Avoid_: 평균, consensus

**큐레이션 키 (curated InChIKey)**:
`ligand_smiles` 를 RDKit 으로 파싱해 염 제거와 전하 중화를 거친 모체 구조에서 다시 계산한 InChIKey.
2026-12-03 부터 리간드 동일성 키이고, 2026-12-17 부터 `07_make_queries.py` 의 **쌍 키이자
`query_id` 의 재료**입니다. BindingDB 가 준 `ligand_inchikey` 는 입체 층이 비어 있어
(고유 SMILES 의 42.75 %) 거울상 이성질체를 합쳐 버립니다.
**InChIKey 라는 형식 자체는 입체를 버리지 않습니다.** 블록 셋 중 **둘째가 입체층**입니다
(`QNAYBMKLOCPYGJ-UWTATZPHSA-N` 가 L-alanine, `-REOHCLBHSA-` 가 D-alanine, `-UHFFFAOYSA-`
가 평면). 우리 키 236,294 종 중 102,655 종 (43.4 %) 이 입체 블록을 들고, 표본 6,000 종을
실제 입체중심과 대조했을 때 손실은 0 건입니다 (2026-12-17). 버리는 쪽은 키가 아니라
BindingDB 의 InChI 생성 단계입니다.
_Avoid_: InChIKey (어느 쪽인지 밝히지 않은 채), 원본 키

**sphere 클러스터 (sphere exclusion cluster)**:
ECFP4 (Morgan r=2, 2048 bit) Tanimoto 0.60 으로 만든 리간드 묶음. 리더끼리는 0.60 이상 닮지 않고,
모든 분자는 어느 리더로부터 0.60 이내입니다. 유사도 기준 cold 분할의 묶음 단위입니다.
**이 지문은 일부러 입체맹입니다** (`includeChirality=False`). 분할 키는 모델 시야보다 거칠어야
합니다. 입체를 켜면 거울상 가족이 쪼개져 train 과 test 양쪽에 앉습니다. 실제로 입체 가족
15,886 종 중 **15,720 종 (99.0 %) 이 지금 한 sphere 안에** 들어 있습니다 (2026-12-17).
모델이 보는 지문 (`features.py`) 과 신규성 축 (`05c_leakage_check.py`) 만 입체를 켭니다.
_Avoid_: 화학 클러스터, 유사 그룹

**퍼짐 (p spread)**:
한 쌍 안에서 정확값들의 pAffinity 최대값 빼기 최소값. 2 를 넘으면 `wide_spread` 로 플래그합니다.
_Avoid_: 분산, 편차, 오차

**construct**:
같은 UniProt 계정에 붙었지만 서열이 다른 단백질 항목. 조각, 태그가 붙은 것, 점 변이가 섞여 있습니다.
우리는 서열을 고치지 않고 `construct_sibling` 플래그만 답니다.
_Avoid_: 변이체 (변이만 뜻하므로), 동형체

**단백질 그룹 (protein_group)**:
MMseqs2 30 % 클러스터를 UniProt 계정으로 한 번 더 묶은 단위. 유사도 기준 cold 타겟 분할의 묶음입니다.
클러스터만 쓰면 커버리지 조건 (`-c 0.8`) 때문에 같은 단백질의 construct 가 서로 다른 클러스터로 갈려
train 과 test 양쪽에 들어갑니다. 2026-12-03 에 이 묶기를 넣어 test 서열의 "train 에 90 % 이상 동일한
상대 보유" 비율이 26.0 % 에서 10.1 % 로 내려갔습니다.
_Avoid_: 타겟 그룹, 패밀리

**걸침 (mixed)**:
한 개체 (리간드 또는 서열) 가 한 분할 안에서 두 바구니 이상에 들어간 상태. `random` 은 쌍 단위로
나누므로 리간드의 25.2 % 와 서열의 61.9 % 가 걸칩니다. cold 분할은 개체 단위라 0 이어야 합니다.
_Avoid_: 중복, 누출 (누출은 유사도까지 포함하는 더 넓은 말입니다)

**2 차원 지도 (embedding)**:
PCA, t-SNE, UMAP 으로 지문이나 조성을 2 차원에 내린 그림. **국소 이웃만** 지킵니다. 덩어리 사이의
거리, 덩어리의 모양, 점의 밀도는 해석하지 않습니다 (Chari & Pachter 2023). 분할이 신규성을 만드는지는
최근접 유사도 분포로 재고, 지도는 그 보조입니다. 분할선을 긋는 데는 쓰지 않습니다.
_Avoid_: 화학 공간 (공간 자체는 2 차원이 아닙니다), 클러스터 그림

**assay context**:
측정 하나가 나온 상류 assay. 우리는 `pmid` 를 대리 키로 씁니다. pH 와 온도의 채움율이 5.6 % 와 4.8 %
라서 조건 열로는 호환 측정을 고를 수 없기 때문입니다.
_Avoid_: 실험 조건 (열 이름과 헷갈립니다)
