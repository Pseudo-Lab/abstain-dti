# ECFP + ESM-C → XGBoost

Agent / Genesis / 중복 제거 합본의 분류·회귀를 cold-drug 및 double-cold 조건에서 비교합니다. **약물 2,048-bit ECFP + frozen ESM-C 600M 1,152차원**을 사용합니다.

## 먼저 볼 파일

| 파일 | 역할 |
|---|---|
| [cold_drug.ipynb](cold_drug.ipynb) | 데이터 확인 → cold-drug 분할 → 4-GPU 학습. 원본 실행 출력 보존 |
| [double_cold_results.ipynb](double_cold_results.ipynb) | Double-cold 평가표·곡선·해석. 원본 실행 출력 보존 |
| `dti_xgb_runtime.py`, `esmc_features.py` | 데이터 정리·cold-drug 학습·단백질 인코딩 |
| `double_cold.py` | Double-cold 분할·validation 튜닝·학습량 비교·평가 |
| `summarize_results.py` | 원시 예측을 작은 보고서용 CSV로 집계 |
| `results/`, `validation/` | 저장된 집계 결과와 출처·분할 검증 기록 |

## 결과 해석

Double-cold는 canonical drug와 정규화된 **전체 단백질 서열의 정확 일치**를 기준으로 분리합니다. scaffold 또는 서열 상동성 기반 split은 아닙니다. Testset1(출처 합집합)과 Testset2(동일 endpoint 공통 쌍)는 평가 집단이 다릅니다.

저장된 실행에서는 Testset1의 분류 log loss와 회귀 RMSE는 Combined가, Testset2는 Ours가 가장 낮았습니다. 공통 쌍은 분류 290건·회귀 245건으로 작습니다. 상세 수치는 결과 노트북을 보세요. Cold-drug와 double-cold의 점수를 같은 조건으로 해석하지 않습니다. 기본 split/model seed는 42이며 학습량 실험의 42/43/44는 표본 추출 seed입니다.

## 실행

Linux x86_64, Python 3.12, CUDA 12.x 환경과 GPU 4장이 필요합니다. 이 환경은 저장소 루트의 기본 환경과 분리합니다.

```bash
cd track_ml-baselines/experiments/esmc600m
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-gpu-linux.lock
python -m ipykernel install --user --name dti-esmc600m --display-name 'ESM-C600M cold drug'
jupyter lab cold_drug.ipynb
```

노트북을 위에서부터 실행합니다. 기본 산출물은 `runs/cold_drug/`이며 `DTI_XGB_RUN_ROOT`로 바꿀 수 있습니다. 데이터는 체크섬을 확인해 다운로드합니다. Cold-drug는 train만으로 고정 500개 트리를 학습하고 cal을 모델 선택에 사용하지 않습니다.

```bash
python double_cold.py --run-root runs/cold_drug --output runs/double_cold
python summarize_results.py --source runs/double_cold --output results/double_cold
```

Double-cold는 별도 validation에서 설정을 선택한 뒤 test를 평가합니다. 결과 노트북은 저장된 출력만 열어도 볼 수 있고, 작은 `results/double_cold/` CSV만으로 GPU 없이 다시 실행할 수 있습니다. 원본 예측·모델·임베딩·다운로드 데이터는 Git에 포함하지 않습니다. 노트북 출력은 사용자 요청으로 보존했습니다.

## 데이터와 재현성

- Agent 쿼리와 GenesisPotency v2026의 Kd/Ki를 사용합니다. 출처/크기/SHA-256은 [validation/sources.json](validation/sources.json)에 기록합니다.
- 분류는 1 μM 기준이며 정확값의 회색 구간 5.5 < pX < 6.5와 불확실한 부등호를 제외합니다. 회귀는 대표 pX 값, 중복 endpoint는 Kd 우선입니다.
- Cold-drug 합본은 Agent 우선 중복 제거입니다. Double-cold의 공통쌍 GT 구성은 `double_cold.test_sets`에 별도로 정의되어 있습니다.
- ESM-C checkpoint revision은 `dti_xgb_runtime.Config.esmc_revision`에 고정합니다. BOS/EOS/padding을 제외하고 2,046잔기 window로 전체 서열을 처리해 잔기 수로 가중 평균합니다.
- Conformal fitting/기권 정책은 이 실험의 범위 밖입니다.

[ESM-C](https://huggingface.co/biohub/ESMC-600M) · [GenesisPotency](https://github.com/Genesis-Molecular-AI/genesis-potency-dataset) · [Agent 데이터 원본 코드](https://github.com/Pseudo-Lab/abstain-dti/tree/1c3b94ebc0fa97ca8c33b359816cfa12713dc79f/track_ml-baselines)
