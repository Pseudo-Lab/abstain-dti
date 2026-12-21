# ChemBERTa vs ECFP4

TDC BindingDB Patent에서 약물 표현만 바꾸고 **frozen ESM-C 600M + LightGBM AutoML / Two-Tower / Fusion**을 비교합니다.

**실행 결과:** full 데이터·seed 42/43/44·두 표현·세 head의 실행을 완료했습니다. 탐색 예산은 LightGBM seed당 300초입니다. 노트북을 열면 저장된 표와 그림이 바로 표시됩니다.

## 구성

- [comparison.ipynb](comparison.ipynb): GPU 실행 요청 및 저장된 표·분포·차트 확인
- `compare.py`: 데이터 다운로드, 공통 유효 SMILES 필터, 캐시, GPU/CPU 작업 배정
- `encode.py`: GPU별 frozen encoder 추출
- `train.py`, `models.py`: seed별 학습·지표·예측 저장

## 실행

앞 폴더와 동일한 Linux / Python 3.12 / 4-GPU 환경입니다. 공통 GPU lock을 재사용하고 FLAML/LightGBM만 추가합니다.

```bash
cd track_ml-baselines/experiments/chemberta_ecfp4
python -m pip install -r requirements.txt
python -u compare.py --gpus 4 --seeds 42 43 44 --automl-seconds 300 > comparison.log 2>&1
```

서버에서 GPU를 예약한 뒤 tmux 안에서 실행하세요. LightGBM용 NVIDIA OpenCL 런타임이 필요합니다. 현재 Linux wheel의 GPU 지원을 사용하며, 미지원 환경에서 CPU로 조용히 대체하지 않습니다. 임베딩 추출 후 신경망 작업은 GPU별 독립 seed 작업으로, LightGBM AutoML도 GPU별 seed 작업으로 병행합니다. 각 작업은 CPU 4 threads를 보조 사용하며 NVIDIA GPU와 OpenCL 장치를 PCI bus로 대조해 배정합니다. 단일 head를 DDP로 쪼개지는 않습니다. 노트북에서 명령을 실행할 수도 있습니다. 완료 후 결과 셀만 실행하면 됩니다. 데이터/실행/캐시는 `data/`, `runs/`에 저장하고 Git에는 포함하지 않습니다.

## 비교 규약

- TDC DTI-DG의 고정 temporal test를 유지합니다. 2013–2018 train_val에서 연도별 20% validation을 seed마다 생성한 다음 양쪽에 같은 RDKit 유효 SMILES 필터를 적용합니다. 제외 행 수/목록을 저장하며, 필터된 test는 공식 전체 test 점수가 아닙니다.
- 현재 원본 Y를 `ln(IC50[nM])`로 해석해 `pIC50 = 9 − Y/ln(10)`으로 변환합니다. 다른 데이터를 사용할 때는 변환/단위를 확인해야 합니다. 원본 Y도 보존합니다.
- ECFP4: Morgan radius=2, 2048 bits, chirality=False, 0/1 유지. ChemBERTa: train z-score 및 ±10 clip. 두 표현의 입력 차원과 head 파라미터 수는 다릅니다.
- 단백질 pooling/window는 형제 폴더 `esmc600m/esmc_features.py`를 공유합니다. BOS/EOS/padding을 제외하고 전체 단백질을 2,046잔기 window로 처리한 잔기 가중 평균을 사용합니다.
- LightGBM은 FLAML의 lgbm-only GPU 탐색, seed당 300초입니다. GPU backend는 OpenCL이며 max_bin=255로 고정합니다. 신경망은 45 epochs·patience 5·validation MSE로 checkpoint를 선택합니다. Test를 모델 선택에 사용하지 않습니다.
- 주 지표 PCC, pIC50 단위 RMSE/MAE; AUROC/AP는 pIC50 ≥ 6을 활성으로 정의합니다. EP/EF는 전역 상위 1%, AUPRC-N = (AP − prevalence)/(1 − prevalence)입니다. SD는 seed 간 표본 SD이며 신뢰구간이 아닙니다.
- PCA는 첫 seed의 training에서만 fit하고 같은 좌표로 valid/test를 투영합니다. 2차원 겹침만으로 OOD를 확정하지 않습니다. 현재 진단 그림은 ChemBERTa와 단백질 임베딩을 각각 보여줍니다.

원본 TDC archive URL/다운로드 SHA-256과 실행 환경·타깃 해석은 각각 `data/source.json`, `runs/<실행>/config.json`에 저장합니다. 이번 실행의 설정과 출처 기록은 `results/config.json`, `results/data_source.json`에서도 확인할 수 있습니다.

[TDC benchmark](https://tdcommons.ai/benchmark/dti_dg_group/overview/) · [ChemBERTa](https://huggingface.co/DeepChem/ChemBERTa-77M-MLM) · [ESM-C](https://huggingface.co/biohub/ESMC-600M)

## 빠른 검증

```bash
python -m unittest discover -s . -p test_smoke.py
```

다운로드나 인코더 없이 분할·지표·세 head의 CPU 소규모 학습/예측/저장을 확인합니다. GPU 전체 실험을 대신하는 검사는 아닙니다.

## 이번 test 결과

- fusion: ECFP4 − ChemBERTa의 평균 ΔPCC -0.008, ΔAUROC -0.015, ΔAUPRC -0.002.
- lightgbm: ECFP4 − ChemBERTa의 평균 ΔPCC -0.018, ΔAUROC -0.012, ΔAUPRC -0.004.
- two_tower: ECFP4 − ChemBERTa의 평균 ΔPCC +0.017, ΔAUROC +0.007, ΔAUPRC +0.013.

같은 seed의 차이이며 SD/설정/활성 비율은 노트북과 results/에 함께 기록했습니다. 전체 test에서 유효 SMILES 필터를 적용한 평가이며 공식 전체 test 점수로 보고하지 않습니다.
