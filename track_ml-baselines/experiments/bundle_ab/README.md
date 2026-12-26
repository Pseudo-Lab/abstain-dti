# BindingDB 동결 분할 실험

[발표 및 Notion 원고](talk.md) · [오프라인 HTML 발표](talk.html) · [실험 성능표](summary.csv) · [입력 순열 결과](probes.csv)

## CP 담당자 빠른 시작

기존 팀 번들의 `data/all`과 [예측값](predictions.npz)을 사용한다. 이 폴더에서 아래 명령을 실행하면 GPU나 재학습 없이 **runs/cp/cp_inputs.zip**이 생성된다. 새 출력 디렉터리를 지정한다.

```bash
python -m pip install numpy pandas scikit-learn
python restore_cp.py --bundle /path/to/bundle/data/all --out runs/cp
```

세 원본 파일의 SHA-256이 다르면 행 순서가 달라질 수 있어 중단한다. NPZ는 분할/모델/cal 또는 test별로 결합 확률과 로그 오즈 두 행만 담는다. [팀 배포 기준](../../../track_curation/benchmark/README.md)에 따라 원본 키·정답·측정값·서열·SMILES는 로컬에서 결합한다. 복원 과정에서 예측표와 test AUROC를 검증한다. 생성된 ZIP은 팀 내부에서만 사용한다.

발표할 때는 talk.html을 내려받아 브라우저에서 열고 방향키로 이동한다. Notion에서는 talk.md를 Markdown으로 가져온다.

요청한 CLI 이름은 run_dtiam.sh이며 실제 모델은 기존 ECFP4 + ESM-C 600M + XGBoost다. DTIAM 원 논문 재현 실험은 아니다. CP 보정과 버킷 생성은 후속 단계다.

## 실행

Linux CUDA 12, Python 3.12에서 형제 실험의 requirements-gpu-cu12.txt와 고정된 biohub/ESMC-600M 가중치를 사용한다. 새 출력 경로를 지정한다.

```bash
python -m pip install -r ../esmc600m/requirements-gpu-cu12.txt
./run_dtiam.sh --bundle /path/to/bundle/data/all --gpus 4 --out runs/full
./run_dtiam.sh --train train.csv --test test.csv --out runs/custom
./run_dtiam.sh --train train.tsv --cal cal.tsv --test test.tsv --out runs/custom_cal
```

CSV/TSV 필수 열은 query_id, smiles, sequence, truth(0/1)다. train과 test에 양쪽 클래스가 필요하다. 선택 열은 measurement_type, organism, curation_source, ph, temp_c, pAffinity, qualifier다. 마지막 두 열은 기록 전용이다. 메타데이터를 생략하면 상수 입력이 되므로 baseline만 해석한다. cal을 생략하면 보정 파일이 만들어지지 않는다. 기본 GPU 수는 1이다. 네 GPU 모드는 번들 분할들을 분산 실행한다.

## 데이터와 방법

- 458,965개 동결 쿼리 중 양성 360,399개. SMILES 문자열 250,465개와 서열 6,181개. 중복 문자열 쌍은 없었다. split별 drop을 제외하고 공식 truth를 사용했다. cal과 test는 학습·선택에 쓰지 않았다.
- 1,000 nM 초과 10,000 nM 미만의 대표값이 없어 3클래스를 만들지 않았다. 원시 측정치를 별도 배정하지 않는다. pAffinity는 대표값을 변환한 값이며 부등호는 qualifier에 보존한다. 반올림된 0 nM 12건은 pAffinity를 비웠다.
- 기존 esmc_features.py의 잔기 평균과 2046 잔기 창, Morgan radius 2, 2048 bit, chirality off. 분할당 단일 GPU hist, depth 6, eta 0.1, max_bin 256, 500 rounds, seed 42. 기존 분산 학습과 수치 차이가 가능하다.
- metadata_only는 측정 종류·생물종·큐레이션 출처를 train에서 one-hot 인코딩한다(빈도 100 미만 통합, 미지 범주 무시). pH와 섭씨 온도는 표준화 분자 키·단백질 ID·측정 종류별 원시 측정 중앙값이다. 각각 31,581건과 26,679건에만 존재한다. 원본에 100°C 초과 표기 22건이 있어 단위 혼재 가능성이 있다. 임의 변환 없이 사용했다. 출처와 결측 패턴에 의존할 수 있고 실제 쿼리에는 없을 수 있으므로 combined는 실험용이다.
- 분류 기준 0.5. auprc는 average precision, ece는 양성 확률의 등폭 10구간 오차다. scores.csv는 원본 및 순열별 결과다. probes.csv는 test의 한 입력 블록씩 또는 모든 블록을 독립적으로 섞은 3회(seed 42/43/44)의 원본 대비 AUROC 하락과 평균 절대 확률 변화의 평균·표본 SD다. 학습 반복이나 인과효과로 해석하지 않는다.
- summary.csv에서 combined는 9개 중 8개에서 baseline보다 AUROC가 높았다. temporal에서는 0.7740에서 0.7512로 떨어지고 Brier도 0.1187에서 0.1376으로 악화했다. random에서 combined는 0.9608이고 단백질을 섞으면 평균 0.758, 메타데이터를 섞으면 0.927이다. cold_both_cluster에서는 메타데이터를 섞을 때 하락이 가장 컸다. 분할별 test 결과로 사용할 모델을 고르지 않는다.

## CP 전달

cp_inputs.zip은 로컬 공유용이다. 각 분할에 train_reference.csv와 모델별 cal_predictions.csv, test_predictions.csv가 있다. query_id가 원본 키다. drugs와 proteins는 ZIP 안의 drugs.csv와 proteins.csv에서 **동명 열**로 연결한다. truth는 정답이고 prob_0은 비결합, prob_1은 결합, log_odds는 이진 raw margin이다. 보정에는 cal만 사용한다. 일반적인 SMILES + 서열 질의에는 baseline을 사용한다. 전체 bundle 실행 결과는 9개 train 참조와 54개 예측표다.

모델과 캐시는 ZIP 외부에 보관한다. 분할별 encoder.pkl과 각 모델의 model.ubj가 있다. 입력 순서는 experiment.py의 블록 순서다. 원본과 가중치는 Git에 올리지 않는다. 복원 전용 실행에는 모델과 캐시가 필요 없다.
