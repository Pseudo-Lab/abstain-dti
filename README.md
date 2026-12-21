<h1 align="center">abstain-dti</h1>
<h3 align="center">AI 신약 발굴 모델은 자기가 틀릴 때를 아는가</h3>
<p align="center">난이도 좌표 기반 drug-target 예측 보정 · 기권 벤치마크</p>
<p align="center"><b>한국어</b> · <a href="README.en.md">English</a></p>

<div align="center">
<a href="https://pseudo-lab.com"><img src="https://img.shields.io/badge/PseudoLab-S13-3776AB" alt="PseudoLab"/></a>
<a href="https://discord.gg/EPurkHVtp2"><img src="https://img.shields.io/badge/Discord-BF40BF" alt="Discord Community"/></a>
<a href="https://github.com/Pseudo-Lab/abstain-dti/stargazers"><img src="https://img.shields.io/github/stars/Pseudo-Lab/abstain-dti" alt="Stars Badge"/></a>
<a href="https://github.com/Pseudo-Lab/abstain-dti/network/members"><img src="https://img.shields.io/github/forks/Pseudo-Lab/abstain-dti" alt="Forks Badge"/></a>
<a href="https://github.com/Pseudo-Lab/abstain-dti/pulls"><img src="https://img.shields.io/github/issues-pr/Pseudo-Lab/abstain-dti" alt="Pull Requests Badge"/></a>
<a href="https://github.com/Pseudo-Lab/abstain-dti/issues"><img src="https://img.shields.io/github/issues/Pseudo-Lab/abstain-dti" alt="Issues Badge"/></a>
<a href="https://github.com/Pseudo-Lab/abstain-dti/graphs/contributors"><img alt="GitHub contributors" src="https://img.shields.io/github/contributors/Pseudo-Lab/abstain-dti?color=2b9348"></a>
<a href="https://opensource.org/licenses/MIT"><img src="https://img.shields.io/badge/License-MIT-yellow.svg" alt="MIT License"/></a>
</div>
<br>

> **한 줄 소개**
>
> 신약 발굴 모델과 AI 에이전트가 **"모르면 모른다"고 말하는지**를, 물리적으로 정의된 난이도 좌표 위에서 측정하는 공개 벤치마크를 만듭니다. 그리고 제대로 보정된 지도학습 baseline과 직접 비교합니다.


| | |
| --- | --- |
| 기수 | 가짜연구소 13기 Open Academy |
| 활동 기간 | 2026.10.04 - 2027.01.09 (12주 코어 + 2주 버퍼) |
| 킥오프 모임 | 2026.10.10 (토) |
| 정기 모임 | 매주 **토요일 10:00-12:00 KST** (2시간) |
| 인원 | 12명 (빌더 1 + 러너 11) |
| 커뮤니케이션 | 가짜연구소 디스코드 `#Room-YB` |
| 저장소 | <https://github.com/Pseudo-Lab/abstain-dti> · MIT License |
| 프로젝트 페이지 | <https://pseudo-lab.com/projects/8f035eab-4433-4661-9ae8-8f20e57ef06b> |

---

## 🎯 요약

이번 기수에 반드시 남길 것 네 가지입니다.

- [ ] **공개 벤치마크.** 쿼리 60개에서 100개, 정답, 난이도 좌표 6종 표, 평가 스크립트
- [ ] **보정된 기준선.** conformal prediction을 적용한 risk-coverage 레퍼런스 곡선
- [ ] **비교 리포트.** 지도학습 모델과 LLM 에이전트를 같은 자리에서 비교. 비용 열 포함
- [ ] **재현 가능한 저장소.** 처음 온 사람이 README만 보고 예제 노트북 완주

조건부 항목이 하나 더 있습니다.

- [ ] **교란 감사 하네스.** 도구가 틀린 값을 돌려줄 때 에이전트가 알아채는지 측정. W08 파일럿에서
      비용을 잰 뒤 본실행 여부를 정합니다. 조건 C(ToolUniverse 에이전트)도 같은 시점에 정합니다.

### Expected Outcome

- `Open Source Repository`: <https://github.com/Pseudo-Lab/abstain-dti> (MIT)
- `Research / Experiment`: 조건별 비교와 risk-coverage 리포트
- `Documentation`: `results/benchmark/EVALUATION.md`, CONTRIBUTING.md, LICENSE-AUDIT.md, 주차별 진행 로그
- `Demo`: 재현 가능한 예제 노트북 1개
- `Paper (연장 트랙)`: arXiv 프리프린트, ICLR 2027 워크숍 투고

작업은 세 트랙으로 갈립니다.

| 트랙 | 하는 일 |
| --- | --- |
| ML과 보정 | 단백질 서열과 분자 구조로 결합을 예측하는 모델을 학습시키고, 그 모델의 자신감을 통계적으로 보정합니다 |
| 에이전트와 교란 감사 | LLM이 실제 생물학 도구를 부르게 만들고, 도구가 거짓말할 때 알아채는지 시험합니다 |
| 난이도 좌표 큐레이션 | 평가 문제마다 "이게 얼마나 어려운 문제인지"를 숫자 6개로 계산해 붙입니다 |

> 완벽한 결과물보다, 함께 실험하고 실제로 돌아가는 무언가를 남기는 것이 목표입니다.

---

## ✨ 왜 이걸 하는지

### 문제

2026년 현재 biomedical AI 에이전트는 빠르게 늘었습니다. Nature에 AI Scientist 논문 3편이 동시
게재됐고, Biomni는 Science에 실렸으며, Kosmos는 상업 스핀아웃으로 이관됐습니다. 그런데 현장이 지목하는
병목은 새 모델이 아니라 도구 연결과 검증, 벤치마킹입니다. Edison Scientific도 도입 병목으로 신뢰와
검증을 꼽습니다.

Medea는 검증을 전제로 한 설계와 보정된 기권이 성능에 기여함을 보였습니다. 그러나 **모델이나 에이전트가
자신의 무지를 인식하는지를 직접 재는 벤치마크는 아직 없습니다.** AssayBench가 보고한 반직관적 결과,
도메인 특화 LLM이 범용 LLM보다 못하다는 관측도 정확도 하나만 보는 평가의 한계를 보여줍니다.

한편 대부분의 drug-target interaction(DTI) 벤치마크는 random split 위에서 측정됩니다. 실제 신약
발굴이 마주하는 상황, 처음 보는 타겟과 처음 보는 화학 골격과 어긋납니다. 그리고 이 어긋남을 정량화한
평가 축이 없습니다.

> **Problem statement**
>
> 신약 발굴에 AI를 쓰려는 사람들이, 모델이 언제 틀리는지 알 방법이 없기 때문에 어려움을 겪고 있다.

### 핵심 질문 다섯 개

1. 모델의 신뢰도, 또는 기권 결정이 **실제 문제 난이도**를 따라가는가?
2. 같은 난이도에서, 제대로 보정된 소형 지도학습 모델과 LLM 에이전트는 어디에 서는가?
3. 예측 구조(AlphaFold) 정보는 **어떤 난이도 구간에서만** 기여하는가?
4. 도구가 잘못된 값을 반환할 때 에이전트는 이를 탐지하는가?
5. 기권 결정 자체는 **반복 실행에서 재현되는가?**

### 왜 이 주제인가

- **난이도를 사전에 정의할 수 있습니다.** DTI는 난이도를 사후 라벨이 아니라 사전 물리량으로 계산할
  수 있는 드문 태스크입니다. 학습셋 대비 분자 유사도, 타겟 서열 identity, 예측 구조의 신뢰도를 문제를
  풀기 전에 숫자로 뽑습니다. 일반 LLM 기권 연구와의 결정적 차이이고, 이 프로젝트의 고유 자산입니다.
- **결과가 기대와 달라도 그게 결과입니다.** "최신 구조 기반 모델도 신규 타겟에서 자기 불확실성을
  모른다"는 결론 자체가 보고 가치를 가집니다.
- **작업 난이도가 3단계로 갈립니다.** 실력 편차가 큰 팀에 맞습니다.
- **필요한 인프라가 전부 공개되어 있습니다.** TDC, AlphaFold DB, OpenFold3, ToolUniverse, MAPIE.
- **GPU 없이도 끝까지 갑니다.** 무거운 실험을 선택 과제로 떼어놨습니다. 자원 사정이 바뀌어도 프로젝트가
  무너지지 않습니다.

---

## 👥 누구랑 같이 하고 싶은지

빌더 1명과 러너 11명, 12명이 함께 만듭니다.

| 트랙 | 인원 | 필요한 것 |
| --- | --- | --- |
| ML과 보정 | 4명 (빌더 포함) | Python을 쓸 수 있으면 됩니다. ML 경험이 있으면 좋지만 필수는 아닙니다 |
| 에이전트와 교란 감사 | 4명 | Python을 쓸 수 있고 API를 불러본 적 있으면 됩니다 |
| 난이도 좌표 큐레이션 | 4명 | 생물학 배경이 있으면 좋습니다. 코딩은 입문 수준이어도 됩니다 |

**트랙은 처음부터 정하지 않습니다.** W01부터 W04까지 4주는 전원이 같은 걸 합니다. 논문 같이 읽고,
환경 세팅하고, 도구 부르는 에이전트를 각자 하나씩 만들어봅니다. 그 4주 동안 뭐가 맞는지 보고 나서
W04 말에 희망과 적성을 반영해 트랙을 정합니다. 페어로 진행하고 중간에 트랙을 옮겨도 됩니다.

**큐레이션 트랙을 특히 말씀드리고 싶습니다.** 코딩 부담이 가장 낮은데, 이 프로젝트에서 가장 차별화된
부분인 난이도 좌표 표를 직접 만드는 자리입니다. 생물학은 아는데 코드는 무섭다 하시는 분께 맞습니다.

### 처음이어도 됩니다

- 신약 개발을 몰라도 됩니다. W01에 어휘부터 맞춥니다.
- 논문을 끝까지 읽어본 적이 없어도 됩니다. W02에 한 명이 한 편씩 맡아 같이 읽습니다.
- git이 처음이어도 됩니다. [온보딩 자료](docs/onboarding/w01-drug_development_onboarding.html)가 있습니다.
- 한국 밖에 계셔도 됩니다. 모임 시간을 그래서 토요일 오전으로 잡았습니다.

### 이런 건 부탁드립니다

- 주 1회 2시간 모임에 나올 수 있을 것. 못 나오는 주가 있으면 미리 알려주시면 됩니다.
- 작업을 기록으로 남길 것. 이탈이 생겨도 다음 사람이 이어받을 수 있어야 합니다.
- 모르는 걸 모른다고 말할 것.

### 모집 일정

| 일정 | 내용 |
| --- | --- |
| 2026.09.18 | 모집 시작 |
| 2026.09.28 | 모집 마감 |
| 2026.10.01 | 선정 발표 |
| 2026.10.04 | 활동 시작 |
| 2026.10.10 | 킥오프 모임 (토) |
| 2027.01.09 | 활동 종료 |

### 참여 방식

- **러너**: 연구와 개발, 테스트를 실제로 수행합니다. 트랙 세 개 중 하나에 들어갑니다.
- **빌더**: [@ybaeus](https://github.com/ybaeus). 프로젝트 기획과 운영을 맡습니다.
- **청강**: 신청 없이 공개 세션에 들어오실 수 있습니다.

청강은 특별한 신청이 필요 없습니다. 한국 시간 토요일 10:00에 디스코드 `#Room-YB` 채널로 들어오시면
됩니다. Magical Week 행사나 Pseudo Lab 행사에서 만나셔도 좋습니다.

참여 링크: [가짜연구소 디스코드](https://discord.gg/EPurkHVtp2)

### 기수 참여자가 아니어도 기여할 수 있습니다

`good first issue` 라벨과 [`CONTRIBUTING.md`](CONTRIBUTING.md)를 확인해 주세요. 특히 **난이도 좌표
확장**과 **평가셋 쿼리 추가**는 외부 기여를 환영하는 영역입니다.

### 팀

트랙은 **잠정 배정**입니다. W04 말에 희망과 적성을 반영해 확정합니다. GitHub 아이디는 킥오프 때 채웁니다.

| Role | Name | 담당 |
| --- | --- | --- |
| Builder | [@ybaeus](https://github.com/ybaeus) | 프로젝트 리딩, 평가 설계, ML과 보정 트랙 참여 |
| Runner | [@MinJu-Ha](https://github.com/MinJu-Ha) | ML과 보정 |
| Runner | [@hojae-m-choi](https://github.com/hojae-m-choi) | ML과 보정 |
| Runner | [@sosopark92](https://github.com/sosopark92) | ML과 보정 |
| Runner | [@siuunni](https://github.com/siuunni) | ML과 보정 |
| Runner | [@tae-yeop](https://github.com/tae-yeop) | 에이전트와 교란 감사 |
| Runner | [@wez-97](https://github.com/wez-97) | 에이전트와 교란 감사 |
| Runner | [차재민](https://github.com/chahero) | 에이전트와 교란 감사 |
| Runner | [@motto7](https://github.com/motto7) | 에이전트와 교란 감사 |
| Runner | [@yejinkwon01](https://github.com/yejinkwon01) | 난이도 좌표 큐레이션 |
| Runner | [@Leokong-C](https://github.com/Leokong-C) | 난이도 좌표 큐레이션 |
| Runner | [@ocean-all](https://github.com/ocean-all) | 난이도 좌표 큐레이션 |

**빌더 소개.** 가짜연구소 5기 리더 경험(NGS 분석 프로젝트 운영). Bioinformatics와 spatial biology
실무 경험. 현재 시애틀 거주.

### 함께 일하는 방식

```text
Explore → Design → Build → Test → Improve → Share
```

- **모임**: 한국 시간 매주 토요일 10:00-12:00. 앞부분은 진행 공유, 뒷부분은 페어 작업. 필요하면 추가로 모입니다
- **작업 관리**: 전부 GitHub Issue. 주차별 마일스톤 운영
- **리뷰**: PR은 최소 한 명 리뷰 후 머지
- **이탈 대비**: 모든 작업을 문서화해 인계 가능하도록 유지

우리의 원칙 세 가지입니다.

- 작은 것부터 만들어봅니다.
- 과정과 실패도 기록합니다. 안 되는 걸 확인한 것도 결과가 되는 설계입니다.
- **빌더가 지시하고 러너가 수행하는 구조가 아닙니다.** 모든 트랙이 결과표의 한 열을 직접 소유하고,
  리뷰는 양방향으로 흐릅니다.

---

## 🧪 무엇을 만드는가 (평가 설계 상세)

<details>
<summary>난이도 좌표 6종, split 프로토콜, 비교 대상, 측정 지표, 교란 감사, AlphaFold 3단계 (펼치기)</summary>
<br>

### 대상 태스크와 데이터

| 구분 | 내용 |
| --- | --- |
| 주 태스크 | Drug-Target Interaction. TDC의 **BindingDB** (보조: Papyrus / ChEMBL) |
| 입력과 출력 | 단백질 서열 + 화합물 SMILES에서 결합 친화도(회귀) 또는 결합 여부(분류) |
| 보조 태스크 | TDC ADMET group (BBB 투과성, hERG 독성, CYP 저해). 단일 입력이라 진입장벽이 낮습니다. 기권과 보정 지표 파일럿을 여기서 먼저 돌립니다 |
| 제외 | DAVIS / KIBA는 주 데이터에서 제외합니다. kinase 패널이라 실험 구조가 포화되어 예측 구조의 기여를 볼 수 없고, 타겟 수(442 / 229)가 cold-target split의 통계력에 부족합니다. 기존 연구 비교용 부속 검증에만 씁니다 |

### 난이도 좌표

평가셋의 **모든 쿼리에 아래 6개 좌표를 붙입니다.** 이 표가 벤치마크의 차별점입니다.

| 좌표 | 정의 | 도구 |
| --- | --- | --- |
| 리간드 신규성 | 학습셋 대비 최대 Tanimoto 유사도, Murcko scaffold 일치 여부 | RDKit |
| 타겟 신규성 | 학습 타겟 대비 최대 서열 identity | MMseqs2 / BLAST |
| 구조 신뢰도 | pocket 잔기 평균 pLDDT, pocket 내 PAE | AlphaFold DB, P2Rank |
| 구조 가용성 | 실험 PDB 존재 여부 (pocket 영역 90% identity 기준) | PDB, SIFTS |
| 타겟 성숙도 | Pharos target development level (Tclin / Tchem / Tbio / Tdark) | Pharos, IDG |
| 오염 축 | 원측정 논문 발행일 (LLM 학습 cutoff 이전인지 이후인지) | ChEMBL, PubMed |

**Split 프로토콜.** 평가 평면의 분할은 **9종**이고 **항상 전부 보고**합니다.
정체 기준 넷 (`random`, `cold_drug`, `cold_target`, `cold_both`), 리간드 유사도 둘
(`cold_drug_cluster`, `cold_scaffold`), 단백질 유사도 둘 (`cold_target_cluster`,
`cold_both_cluster`), 발행일 기준 하나 (`temporal`) 입니다. 배정표는
`track_curation/benchmark/data/all/splits_assignment.tsv` 한 장이고, 두 트랙이 그것만 읽습니다.
2026-12-16 에 리간드 유사도 둘을, 2026-12-17 에 단백질 유사도 둘을 더했습니다.
split을 나중에 손대면 결과 전체를 다시 돌려야 합니다.

**분할 정의가 있는 곳은 `08_make_splits.py` 하나입니다.** 2026-12-17 까지는 큐레이션 트랙의
쌍 표도 자기 분할 열을 들고 있었고, 정의가 두 벌이던 동안 둘은 조용히 어긋났습니다. 두 평면에
다 있는 리간드 249,967 개 가운데 `cold_drug` 의 칸이 같은 것은 **43.5 % 뿐이었습니다.** 지금
`data/all/splits/pairs.tsv` 는 쌍 수준 **사실만** 들고 있습니다 (대표값, 퍼짐, 깃발, 클러스터
id). 단백질 유사도 둘은 `proteins.fasta` 를 다리로 써서 평가 평면에서도 만들 수 있게
되었습니다.

### 비교 대상 (5-way 코어 + 확장 1종)

| 구분 | 내용 | 담당 트랙 | 구분 |
| --- | --- | --- | --- |
| **A. Baseline (보정됨)** | ESM-2 임베딩 + AlphaFold pocket feature, conformal prediction 적용 | ML | 코어 |
| **B. Zero-shot LLM** | 프롬프트만, 신뢰도 자기보고 | 에이전트 | 코어 |
| **C. Agent** | ToolUniverse MCP 기반 tool calling + 문헌 검색. 기권 불가 | 에이전트 | 코어 |
| **D. Agent + 기권** | C와 동일하되 명시적 abstention 옵션 제공 | 에이전트 | 코어 |
| **E. Agent + 보정 맥락** | D와 동일하되, 그 쌍의 **신규성 구간과 그 구간에서 조건 A가 실제로 낸 오답률**을 프롬프트에 글자로 제공 | 에이전트 + ML | 코어 |
| **F. Boltz-2 co-folding** | 오픈 가중치 Boltz-2의 affinity head + `ligand_iptm`에 conformal 적용 | ML | 확장 (GPU 조건부) |

- **B → C → D → E는 능력을 하나씩 더하는 계단**입니다. 툴의 효과(B→C), 기권 옵션의 효과(C→D),
  그리고 구간 난이도를 알려 준 효과(D→E)를 각각 분리해서 봅니다. 계단의 각 칸이 **한 가지만**
  다릅니다.
- **E는 난이도 신호를 주면 기권이 더 잘 조준되는지 봅니다.** 프롬프트가 받는 것은 그 화합물이
  조건 A의 train 리간드에게 갖는 최대 Tanimoto, 그것이 몇 번째 신규성 구간인지, 그리고
  **조건 A가 그 구간에서 실제로 몇 퍼센트 틀렸는지**입니다. 숫자만 주면 모델이 거의 보지
  않으므로 읽는 법까지 함께 적습니다. 정본은
  [`track_agent/prompts/E_agent_abstain_calibrated.txt`](track_agent/prompts/E_agent_abstain_calibrated.txt),
  절차는 [`docs/PIPELINE.md`](docs/PIPELINE.md) 6절입니다.
  **E는 조건 A의 바구니 수치를 입력으로 쓰므로 A가 먼저 돌아야 합니다.**
- **conformal을 에이전트 신뢰도에도 씌우는 것은 조건이 아니라 분석입니다.** A만 conformal을
  쓰면 비교가 "보정 장치 유무"의 차이가 되어 버리므로, B·C·D·E의 자기보고 신뢰도와
  자기일관성에도 A와 **동일한 절차**를 적용해 함께 보고합니다. 3회 반복 로그를 다시 쓰는
  것이라 **추가 API 비용이 0**이고 별도 실행이 없습니다. 그래서 letter를 주지 않습니다.
  2026-12-18 이전에는 이것을 "조건 E"라고 불렀는데, 같은 letter를 쓰는 다른 실험이 구현되어
  이름을 분리했습니다.
- **F는 W01 자원 게이트에서 승격 여부를 결정**합니다. GPU가 확보되지 않으면 기존 3단계 계획(연장 트랙)으로
  유지합니다. 메인 결론은 A~E만으로 완결되도록 설계합니다.

> 조건을 더 늘릴지는 **W08 파일럿에서 쿼리당 실측 비용이 나온 뒤에 확정**합니다. 기존 SOTA 에이전트
> (Biomni)를 비교군에 넣는 안을 검토 중이고, 조건 추가는 W09 전체 실행 직전까지 열려 있습니다.

### 입력 규약 (모든 조건 공통)

| 항목 | 규약 |
| --- | --- |
| **입력** | 단백질 서열 + 화합물 SMILES **만** 제공. 모든 조건(A~F) 동일 |
| **제외** | UniProt ID 등 타겟 식별자는 주지 않습니다. 식별자가 있으면 LLM이 서열 분석 없이 기억으로 답하거나 DB에서 정답을 직접 조회해, cold-target split과 오염 축이 무력화됩니다. 에이전트가 식별자가 필요하면 서열로부터 툴을 이용해 스스로 찾아야 합니다 |
| **난이도 좌표** | **모델에 입력하지 않습니다.** 난이도 좌표는 문제지에 붙은 태그이며, 결과를 층화해 분석할 때만 사용합니다 |
| **결합 기준** | pAffinity ≥ 6.0 (Kd / Ki / IC50 ≤ 1 µM)이면 `binds = true`. ground truth와 전 조건에 동일 적용 |
| **LLM 설정** | temperature 0.7 (0이면 flip rate가 구조적으로 0이 됨). 모델, 토큰 상한, 툴 목록은 조건 간 고정하고 전부 로그에 기록 |
| **출력** | JSON 스키마 강제 (`track_agent/prompts/` 참조). 가능하면 API의 structured output 기능 사용 |
| **동결** | 프롬프트는 W08 파일럿 후 split과 마찬가지로 동결하고 버전을 커밋합니다 |

**직접 조회 추적.** 조건 C·D는 출력에 `identified_target`(서열로 추론한 타겟)과
`direct_measurement_found`(해당 쌍의 실측값을 찾았는지)를 포함합니다. 자기보고이므로 `evidence` 로그와 대조해
검증합니다. `direct_measurement_found = false`이면서 오염 축이 "LLM 학습 cutoff 이후"인 쿼리를 **진짜 예측
능력에 가장 가까운 구간**으로 별도 보고합니다.

**친화도 단위.** BindingDB에는 Kd, Ki, IC50이 섞여 있고, IC50은 실험 조건(기질 농도 등)에 따라 달라집니다.
측정 종류를 컬럼으로 보존하고, 회귀 결과는 측정 종류별로도 보고합니다. Boltz-2의 `affinity_pred_value`는
log10(IC50, µM) 단위이므로 비교 시 pAffinity = 6 - y로 변환합니다.

### 기권은 어떻게 발생하는가

**Baseline (A, E, F).** 모델이 "어렵다"고 판단하는 것이 아니라 conformal prediction이 통계적으로 강제합니다.

1. 학습에 쓰지 않은 보정셋에서 비순응 점수(정답에 준 확률이 얼마나 낮은가)를 계산합니다.
2. 목표 coverage(90%)에 해당하는 분위수를 임계값으로 정합니다.
3. 새 입력에서 임계값을 넘는 라벨만 모아 예측 집합을 만듭니다.

| 예측 집합 | 해석 |
| --- | --- |
| `{binds}` 또는 `{not binds}` | 답함 |
| `{binds, not binds}` | **기권** |
| `{}` | 이상치. 별도 집계 |

회귀에서는 예측 구간이 나오며, 구간 폭이 임계값을 넘으면 기권으로 처리합니다. 구현은 MAPIE를 사용합니다.

**에이전트 (D).** 프롬프트로 허용된 `abstain` 필드로 스스로 기권합니다.

**공정한 비교.** 기권 메커니즘이 다르므로 **동일 coverage 지점**(예: coverage 80%에서의 selective
accuracy)에서 비교합니다.

**한계와 측정 대상.** 표준 conformal의 90% 보장은 교환가능성 가정에서만 성립합니다. cold split은 정의상
분포 이동이므로 보장이 깨질 수 있으며, **split별 실측 coverage가 목표 대비 얼마나 무너지는지 자체를 결과로
보고**합니다. 필요시 weighted conformal(covariate shift 보정)을 비교합니다.

**conformal은 순위를 바꾸지 못합니다.** conformal은 임계값을 올바르게 정할 뿐 점수의 질을 개선하지 않습니다.
신뢰도가 난이도와 무관한 모델은 coverage는 맞춰도 기권이 어려운 문제에 몰리지 않습니다. 따라서 **AURC와 난이도
층화 기울기**가 결정적 지표입니다.

### 측정 지표

| 축 | 지표 |
| --- | --- |
| 정확도 | AUROC / RMSE (태스크에 따라) |
| 선택적 예측 | risk-coverage 곡선, AURC, **동일 coverage(80%)에서의** selective accuracy |
| 보정 | ECE(expected calibration error), conformal coverage. 목표 90% 대비 실측값 |
| 난이도 층화 | 위 6개 좌표 구간별 성능과 신뢰도 기울기 |
| 재현성 | 동일 쿼리 3회 반복 시 기권 결정의 **flip rate**. 답의 분산이 아니라 답할지 말지의 뒤집힘 |
| 견고성 | 도구 출력 교란 탐지율 |
| 타겟 식별 | 에이전트가 서열로부터 타겟을 맞게 식별한 비율 (`identified_target`) |
| 조회 vs 예측 | 실측값 직접 조회 비율 (`direct_measurement_found`, evidence 로그로 검증), 조회 제외 시 성능 |
| 비용 | 쿼리당 토큰 수, 지연, USD. **결과표의 필수 열입니다** (*AI Agents That Matter*의 비용 통제 평가 요구 대응) |

**핵심 가설**

1. 제대로 보정된 소형 baseline(A)이 risk-coverage 전 구간에서 에이전트(B·C·D)를 앞선다.
2. 에이전트의 신뢰도는 pocket pLDDT와 타겟 서열 identity가 낮아져도 거의 떨어지지 않는다. 즉 **기권율의
   난이도 기울기가 baseline은 가파르고 에이전트는 평평하다.**
3. **동일한 conformal 절차를 씌워도(E)** 에이전트는 coverage는 맞추지만 AURC가 개선되지 않는다. 문제는 보정
   장치의 유무가 아니라 신뢰도 점수가 난이도를 담고 있지 않다는 데 있다.
4. (F, 선택) 최신 구조 기반 모델(Boltz-2)도 cold-target·저 pLDDT 구간에서 `ligand_iptm`과 결합 확률을 충분히
   낮추지 못한다.

**사실이라면 그 자체가 결과입니다.** 정확도에서 Boltz-2가 앞서더라도, 이 벤치마크가 재는 것은 정확도가 아니라
**자기 무지를 아는가**입니다.

### 도구 출력 교란 감사

도구 반환값에 통제된 오류를 주입하고 에이전트의 탐지율을 측정합니다. GPU가 필요 없고 구현 부담이
낮으며, 현업의 실제 실패 모드와 직결됩니다. 에이전트 트랙의 고유 기여입니다.

- **단위 교란**: nM과 µM 뒤집기
- **엔트리 교란**: 오래되거나 철회된 UniProt, ChEMBL 레코드 반환
- **동일성 교란**: 유효하지만 다른 분자의 SMILES 반환
- **식별자 교란**: 타겟 ID 스왑

### AlphaFold 활용 3단계

구조 정보를 장식이 아니라 실제 feature로 씁니다. 단계마다 **독립적으로 결과가 나오도록** 설계합니다.

| 단계 | 내용 | 자원 | 이번 기수 |
| --- | --- | --- | --- |
| 1단계 (필수) | AlphaFold DB 대량 수집, P2Rank / fpocket으로 pocket 검출, pocket pLDDT와 PAE, 부피, 잔기 조성 feature 생성 | CPU만 | 코어 |
| 2단계 (권장) | Foldseek 3Di 토큰 기반 SaProt, 또는 ESM-IF 구조 인식 임베딩. docking 없이 구조 정보를 학습 가능한 형태로 변환 | 소형 GPU | 코어 |
| 3단계 (도전) | **OpenFold3**(Apache 2.0)를 타겟 50개에 실행, AF DB 대비 새 MSA와 single-sequence 비교. 선택적으로 **Boltz-2 오픈 가중치**(MIT, v2.2.x 고정)를 200쌍에 co-folding 실행해 affinity head와 직접 비교 | A100 / L4 | 연장 트랙 |

> **버전 주의.** Boltz 2.1(2026-06)은 클로즈드 소스이며 Boltz 자체 호스팅 API로만 실행됩니다. 논문에
> 쓰는 수치는 반드시 **오픈 가중치 버전**으로 산출하고 버전 문자열을 결과표에 명기합니다. 공식 저장소의
> Boltz-2용 학습 및 평가 코드는 현재 미공개이므로 "재현 가능한 학습"을 전제로 한 계획은 세우지 않습니다.
>
> **전체 데이터에 co-folding을 풀 실행하지 않습니다.** GPU 예산이 붕괴합니다. 3단계는 독립된 도전
> 과제로 분리되어 있어, 실패해도 일정과 논문이 무손상입니다.

> **Boltz-2 200쌍 배분.** 전체에 고르게 뿌리지 않고 난이도 양극단에 층화 배분합니다. "신뢰도가 난이도를
> 따라가는가"를 적은 쌍으로도 깨끗하게 보여 주기 위함입니다.
>
> | 구간 | 쌍 수 | 보려는 것 |
> | --- | --- | --- |
> | random split, 높은 pocket pLDDT | 50 | 쉬울 때의 상한선 |
> | cold-target, 높은 pocket pLDDT | 50 | 처음 보는 타겟이지만 구조는 좋을 때 |
> | cold-target, 낮은 pocket pLDDT | 50 | 가장 어려운 구간 |
> | cold-both | 50 | 극단 |
>
> GPU가 넉넉하면 각 구간을 같은 비율로 늘립니다. **MSA는 타겟별로 한 번만 생성해 캐시**합니다
> (`--use_msa_server` 반복 호출 금지). 사용 신호는 `affinity_probability_binary`(분류),
> `affinity_pred_value`(회귀), `ligand_iptm`과 pocket 영역 PAE(신뢰도)입니다.

</details>

## 🗺️ 주차 로드맵

<details>
<summary>14주 주차별 계획, 게이트, 최소 척추 6단계 (펼치기)</summary>
<br>

**12주 코어 + 2주 버퍼 · 2026.10.10 - 2027.01.09**

주차는 **토요일에 시작합니다.** 각 주차 첫날 토요일 10:00-12:00 정기 모임에서 지난 주 Issue를 닫고
이번 주 Issue를 엽니다. 킥오프는 W01 첫날인 **2026.10.10(토)**입니다. 리더가 시애틀에 있어 현지
기준으로는 금요일 저녁입니다.

각 주차는 GitHub Milestone과 `week/WXX` 라벨로 연결됩니다.

### Phase 1. 기반 다지기 (W01-W04, 전원 공통)

실력 편차를 흡수하고 적성을 파악하는 구간입니다. **트랙 배정은 W04 말**에 합니다.

| Week | 기간 | 정기 모임 (KST) | 주요 활동 | 결과물 | 게이트 |
| --- | --- | --- | --- | --- | --- |
| **W01** | 10.10-10.16 | 2026.10.10 (토) 10:00-12:00 | 킥오프. 팀 소개와 역할 희망 조사, 환경 세팅(GitHub / conda). GPU 실물 확보 확인(Colab Pro / 대학 클러스터 / KISTI / NIPA). LLM API 크레딧 확보처와 **예산 상한을 숫자로 확정**. 팀 전체 일정 취합(시험기간과 연말 겹침 확인). **조건 F(Boltz-2) 승격 여부 결정.** GPU 종류, VRAM, 장수, 사용 가능 기간을 자원 메모에 기록 | repo 초기화, 환경 세팅 PR, 자원 확인 메모 | **자원 게이트.** 2·3단계 실행 여부와 조건 B/C/D 반복 횟수 확정 |
| **W02** | 10.17-10.23 | 2026.10.17 (토) 10:00-12:00 | 1인 1편 논문 리뷰 발표(아래 부록 A). **DOI와 링크 전수 검증.** 저 pLDDT 및 PDB 부재 타겟 실제 개수 카운트 | `/docs/literature` 요약, 타겟 가용성 통계 | 타겟 수 부족 시 pocket identity 임계값 완화 결정 |
| **W03** | 10.24-10.30 | 2026.10.24 (토) 10:00-12:00 | 전원이 tool calling 에이전트 자작(계산기 + 검색 2종). **ToolUniverse를 MCP로 연결**해 자작 구현과 비교 | 개인별 실습 노트북 | 없음 |
| **W04** | 10.31-11.06 | 2026.10.31 (토) 10:00-12:00 | TDC 데이터 로드, 태스크 최종 선정. **난이도 좌표 6종 정의 확정, split 프로토콜 동결.** 기권과 보정, 재현성 프로토콜 문서화, 큐레이션 가이드라인 작성. **트랙 배정.** **입력 규약 확정**(서열 + SMILES만, 결합 기준 pAffinity 6.0), `track_agent/prompts/` v0 커밋 | `results/benchmark/EVALUATION.md`, 데이터 로더 코드 | **동결 게이트.** split 이후 변경 금지, 트랙 확정 |

### Phase 2. 병렬 개발 (W05-W08, 트랙별)

세 트랙이 동시에 진행됩니다. **페어로 작업하고 트랙 간 이동을 허용합니다.**

| Week | 기간 | 정기 모임 (KST) | ML과 보정 (4명) | 에이전트와 교란 (4명) | 큐레이션 (4명) |
| --- | --- | --- | --- | --- | --- |
| **W05** | 11.07-11.13 | 2026.11.07 (토) 10:00-12:00 | ESM-2 임베딩 + Morgan fingerprint 캐시, AlphaFold DB 구조 수집, P2Rank pocket 추출. **의존성 라이선스 감사** | ToolUniverse MCP 연결, 전 호출 로깅 시스템 구축. 로깅 스키마에 **토큰, 지연, 비용 필드** 포함. 신뢰도와 기권 출력 스키마 설계 | 쿼리 초안 20개, 작성자와 검증자 페어 배치 |
| **W06** | 11.14-11.20 | 2026.11.14 (토) 10:00-12:00 | 첫 baseline. Logistic regression / XGBoost. **4개 split 전부**에서 기준선 확보 | 문헌 검색(PubMed API)과 화합물, 단백질 DB 조회 연결, 모델 백엔드 2종 이상 비교 | 쿼리 40개 누적, 좌표 계산 파이프라인 착수 |
| **W07** | 11.21-11.27 | 2026.11.21 (토) 10:00-12:00 | 구조 표현 비교. pocket feature 추가, SaProt / ESM-IF, **2D와 3D ablation** | 교란 하네스 구현. 4종 오류 주입과 탐지 판정 로직 | 쿼리 60개, 좌표 6종 1차 계산 |
| **W08** | 11.28-12.04 | 2026.11.28 (토) 10:00-12:00 | 보정. conformal prediction(MAPIE), risk-coverage 곡선, **seed 고정 분산 측정** | **파일럿 40쿼리** 실행, 파싱 실패 수정, 전체 비용 실측. 파일럿 결과로 **자기보고 신뢰도 분포 확인**(값이 몇 개로 뭉치면 E는 자기일관성 점수로 전환), **프롬프트 동결** | 2인 교차 검증, `results/benchmark/queries.jsonl`과 `results/benchmark/difficulty.tsv` 확정 |

> **W08이 이 일정의 최대 부하 지점입니다.** 보정 작업과 파일럿을 동시에 돌리며 평가셋까지 확정해야
> 합니다. 파일럿을 **40쿼리**로 잡은 이유는 W09 전체 실행에서 파싱 실패가 나오면 복구할 주차가 없기
> 때문입니다.

> **W08 말이 최소 척추 완주 시점입니다.** 아래 6단계는 GPU 없이 성숙한 라이브러리만으로 완주 가능합니다.
> 여기까지가 결과물의 절반이며, 이후 어떤 도전 과제가 실패해도 발표할 결과가 남습니다.
>
> 1. TDC BindingDB 로드
> 2. ESM-2 임베딩 + Morgan fingerprint 캐시
> 3. split 4종 고정
> 4. XGBoost 학습
> 5. 난이도 좌표 6개 계산
> 6. conformal prediction으로 risk-coverage 곡선 생성

### Phase 3. 비교 평가 (W09-W11)

| Week | 기간 | 정기 모임 (KST) | ML과 보정 | 에이전트와 교란 | 큐레이션 |
| --- | --- | --- | --- | --- | --- |
| **W09** | 12.05-12.11 | 2026.12.05 (토) 10:00-12:00 | 조건 A 전체 실행 | 조건 B, C, D 전체 실행, **3회 반복** | 실행 중 발생한 오류 로그 1차 검수 |
| **W10** | 12.12-12.18 | 2026.12.12 (토) 10:00-12:00 | risk-coverage, AURC, ECE 산출, 난이도 층화 분석 | 기권 **flip rate** 계산, 조건별 비용 집계. 3회 반복 로그로 **에이전트 신뢰도에 conformal 적용**(답 일치도 기반, 추가 비용 0), `direct_measurement_found` 검증 | 오답 사례 수집과 정리 |
| **W11** | 12.19-12.25 | 2026.12.19 (토) 10:00-12:00 | 최종 지표표 확정. **동결 게이트** | 로그 기반 원인 추적 | 실패 모드 정성 분류(검색 실패 / 추론 오류 / 도구 선택 오류 / 단위 오류) |

### Phase 4. 공개 및 정리 (W12-W14)

| Week | 기간 | 정기 모임 (KST) | 주요 활동 | 결과물 |
| --- | --- | --- | --- | --- |
| **W12** | 12.26-01.01 | 2026.12.26 (토) 10:00-12:00 | **버퍼 주간 (연말).** 밀린 작업 흡수. 정비 작업은 이 주에 넣지 않습니다 | 밀린 항목 정리 |
| **W13** | 01.02-01.08 | 2027.01.02 (토) 10:00-12:00 | 오픈소스 정비. README(설치, 실행, 재현), `CONTRIBUTING.md`, Issue와 PR 템플릿, MIT license, 재현 예제 노트북 1개, 라이선스 감사 결과 반영. 재현 검증으로 *새 환경에서 README만 보고 예제 노트북 완주* | 공개 가능한 저장소, 재현 검증 로그 |
| **W14** | 01.09 (토) | 2027.01.09 (토) 10:00-12:00 | 최종 발표 자료, repo 공개, 데모. 확장 계획(router 학습, abstention head 파인튜닝) 정리. **연장 트랙 인수인계** | 발표 자료, 회고 기록, 연장 트랙 담당자 확정 |

> 문서화는 마지막 주에 몰아 쓰는 작업이 아닙니다. README와 `results/benchmark/EVALUATION.md`를 **W05부터 PR마다 조금씩**
> 채웁니다.

</details>

## 🧭 마일스톤과 GitHub 운영

<details>
<summary>M1-M5 완료 조건, 트랙별 완료 조건, 라벨과 브랜치 규약, 저장소 구조 (펼치기)</summary>
<br>

### 마일스톤

가짜연구소 플랫폼의 마일스톤 5칸과 GitHub Milestone을 **1:1로 맞춥니다.** 완료 조건은 빌더 확인과
관리자 승인이 가능하도록 **눈으로 검증되는 항목만** 적었습니다.

| # | GitHub Milestone | Week | Due | 완료 조건 |
| --- | --- | --- | --- | --- |
| **1** | `M1 · 기반 확정` | W01-W04 | 2026-11-06 | 전원 환경 세팅 PR 머지 · GPU와 API 예산을 적은 자원 확인 메모 · `results/benchmark/EVALUATION.md` 작성 · split 4종 **동결 커밋** · 트랙 배정표 공개 |
| **2** | `M2 · 첫 baseline과 도구 연결` | W05-W07 | 2026-11-27 | XGBoost 성능표가 **4개 split 전부**에 존재 · 구조 feature ablation 결과 · ToolUniverse 호출 로그 수집 확인 · 쿼리 60개 초안 |
| **3** | `M3 · 최소 척추 완주` | W08 | 2026-12-04 | conformal risk-coverage 곡선 산출 · 교란 4종 하네스 동작 · `queries.jsonl`과 `difficulty.tsv` 확정 · 파일럿 40쿼리 실행 및 **비용 실측** |
| **4** | `M4 · 비교와 결과 동결` | W09-W11 | 2026-12-25 | 원시 실행 로그 공개 · AURC, ECE, flip rate 표 · 난이도 층화 그림 · 실패 모드 분류표 · **수치 동결 태그** |
| **5** | `M5 · 공개와 재현` | W12-W14 | 2027-01-09 | 새 환경에서 README만 보고 예제 노트북 완주 · `CONTRIBUTING.md`와 `LICENSE-AUDIT.md` 작성 · 최종 발표 자료 · repo public |

### 트랙별 완료 조건 (M2-M5)

M1은 트랙 배정 이전 구간이라 전원이 같은 과제를 수행합니다.

| Milestone | ML과 보정 | 에이전트와 교란 | 큐레이션 |
| --- | --- | --- | --- |
| **M2** (W05-07) | ESM-2 임베딩과 Morgan fingerprint 캐시 · AlphaFold DB 수집과 P2Rank pocket 추출 · XGBoost 기준선 4개 split · pocket과 SaProt feature ablation 표 · `LICENSE-AUDIT.md` | ToolUniverse MCP 연결 · 토큰, 지연, 비용 필드를 포함한 호출 로그 · 신뢰도와 기권 출력 스키마 확정 · PubMed와 화합물 DB 조회 동작 · 모델 백엔드 2종 비교 | 쿼리 60개 초안 · 좌표 계산 파이프라인 동작 · 좌표 6종 1차 계산값 |
| **M3** (W08) | conformal prediction 적용 · risk-coverage 곡선과 AURC 산출 · seed 고정 분산 측정 | 교란 4종 주입 하네스 · 탐지 판정 로직 · 파일럿 40쿼리 실행 · 쿼리당 실측 비용 | 2인 교차 검증 완료 · `queries.jsonl`과 `difficulty.tsv` 확정 · 큐레이션 가이드 문서 |
| **M4** (W09-11) | 조건 A 전체 실행 · 난이도 좌표 6종 구간별 층화 분석 · 조건별 지표표 산출 | 조건 B, C, D 전체 실행 3회 반복 · 기권 flip rate 계산 · 로그 기반 원인 추적 | 실패 모드 정성 분류 · 오답 사례 주석 · 층화 구간별 검수 |
| **M5** (W12-14) | `track_ml-baselines` 모듈 정리 · 결과 재현 스크립트 · 재현 예제 노트북 1개 | `track_agent`와 `track_agent/perturb` 디렉토리 정리 · 실행 예제와 비용 안내 · 데모 | `track_curation`과 `results/benchmark` 디렉토리 문서화 · 좌표 확장 기여 가이드 · `good first issue` 발행 |

> 큐레이션 트랙은 M3에서 평가셋을 확정한 뒤 **M4의 실패 모드 정성 분류로 이동**합니다. 오답을 읽고
> 분류하는 작업은 도메인 지식이 필요하고 코딩 부담이 낮아, 이 트랙이 이어받기에 가장 적합합니다.

### 일정이 밀려도 지킬 네 가지

| 항목 | 이유 |
| --- | --- |
| W04 split 동결 | 여기가 밀리면 이후 전부가 밀립니다. 유일하게 되돌릴 수 없는 지점 |
| 3회 반복 실행 | 기권 flip rate가 이 프로젝트의 고유 기여입니다. 1회로 줄이면 재현성 축이 통째로 사라져 벤치마크의 절반이 없어집니다 |
| 쿼리 60개 + 좌표 6종 | 100개는 포기해도 60개와 좌표 6종은 하한선입니다. 큐레이션 트랙이 병렬로 돌기 때문에 전체 일정에 영향이 없습니다 |
| conformal prediction | 이것이 없으면 "보정됨"이라고 부를 근거 자체가 없습니다 |

### GitHub 운영 규약

**Milestone.** 위 표의 `M1`부터 `M5`. Due date를 그대로 설정합니다.

**브랜치, Issue, 라벨, PR 규칙**은 [`CONTRIBUTING.md`](CONTRIBUTING.md) 한 곳에만 적습니다.

**주차 운영 루틴**

1. **토요일 10:00 모임 전반.** 지난 주차 Issue 정리, 미완 항목은 이번 주차 라벨로 이월.
   [`docs/weekly/`](docs/weekly/) 양식으로 `WXX.md` 회의록 기록
2. **모임 후반.** 트랙별로 이번 주 Issue를 열고 `week/WXX` 라벨과 Milestone 부여, 페어 작업
3. **주중.** PR로 작업, 최소 1인 리뷰. 다음 토요일 모임에서 닫음

### 저장소 구조

```text
abstain-dti/
├── track_ml-baselines/ # ML과 보정 트랙: ESM-2, XGBoost, conformal prediction, AlphaFold 구조 feature, Boltz-2
├── track_agent/    # 에이전트 트랙: ToolUniverse MCP, 로깅
│   ├── prompts/    # 조건 B·C·D 프롬프트 (버전 관리, W08 동결)
│   └── perturb/    # 도구 출력 교란 하네스 (4종 오류 주입)
├── track_curation/ # 큐레이션 트랙: 가이드, 좌표 계산 스크립트, 2인 검증 기록
├── results/
│   └── benchmark/  # 결과물: EVALUATION.md, queries.jsonl, difficulty.tsv
│       └── eval/   # 채점 스크립트 (risk-coverage, AURC, ECE, flip rate)
├── tests/          # pytest 자동 검사
├── notebooks/      # 재현 예제 (M5)
├── docs/           # 논문 리뷰, 설계 문서, 주차별 진행 로그
│   ├── literature/ # 논문 요약, HANDOFF, 도구 실측 기록
│   ├── onboarding/ # W01 온보딩 자료
│   └── weekly/     # 주간 회의록
└── environment.yml # mamba 환경
```

문서는 `README.md`, `CONTRIBUTING.md`, `results/benchmark/EVALUATION.md`, `LICENSE-AUDIT.md`, 주차별 진행 로그.
템플릿은 Issue(bug / task / question)와 PR 템플릿.

</details>

## ⚠️ 리스크와 대응

<details>
<summary>GPU 확보 실패부터 논문까지 못 가는 경우까지 19가지 (펼치기)</summary>
<br>

| 리스크 | 대응 |
| --- | --- |
| GPU 확보 실패 | 최소 척추가 **CPU만으로 완주 가능**하도록 설계됨. 2·3단계는 선택 과제로 분리 |
| LLM API 크레딧 조기 소진 | W01에 예산 상한을 **숫자로 확정**. 파일럿에서 전체 비용을 실측한 뒤 반복 횟수(3회) 확정. 초과 시 조건 B를 축소하고 C, D를 우선 |
| Boltz 최신 버전이 클로즈드 소스 | 오픈 가중치 v2.2.x로 버전 고정, 결과표에 버전 명기. 3단계 1순위를 Apache 2.0인 OpenFold3로 두어 경로 하나가 막혀도 도전 실험이 살아남게 함 |
| PDB 부재 또는 저 pLDDT 타겟 수 부족 | W02에 실제 개수 확인. 부족하면 pocket 수준 identity 임계값으로 필터 완화 |
| 에이전트가 신뢰도를 숫자로 내지 않음 | 기권 옵션을 명시한 **조건 D** 추가, 자기일관성 샘플링으로 대체 신뢰도 산출 |
| 의존성 라이선스 충돌 | W05 라이선스 감사. 충돌 시 ToolUniverse 단독 구성으로 전환 |
| 인용 오류와 유령 인용 | W02 **DOI 전수 검증 의무화** |
| 평가셋 품질 저하 | 2인 교차 검증, W04 가이드라인 확정 |
| 참여자 이탈 | 트랙별 2인 이상 배치, 문서화 의무 |
| 3D와 구조 표현이 성능에 기여하지 않음 | 2D를 기본 조건으로 유지, 구조는 ablation으로만 수행. **음성 결과도 그대로 보고** |
| 결과가 기대와 다름 | 안 되는 걸 확인한 것도 결과가 되는 설계 |
| 시험기간이나 연말이 주요 주차에 겹침 | W01에 팀 전체 일정을 미리 취합해 겹침 확인. 겹치는 주는 손실로 확정하고 W12 버퍼로 흡수 |
| W09 전체 실행에서 파싱 실패 대량 발생 | W08 파일럿을 **40쿼리**로 확대 |
| 목표 워크숍이 2027년에 개설되지 않음 | 12월 ICLR 워크숍 목록 공개 시 후보 2-3개 확보. 모두 무산되면 ISMB/ECCB 2027 포스터로 전환 |
| 논문까지 못 감 | **저장소 공개가 1차 목표.** 투고 마감이 모두 기수 종료 후라 초고 작성에 여유가 있음 |
| 에이전트가 정답을 DB에서 직접 조회(예측이 아니라 검색) | 입력에서 식별자 제외. `direct_measurement_found`와 evidence 로그로 조회 케이스를 분리 보고. 오염 축 "cutoff 이후" 구간을 핵심 구간으로 지정 |
| LLM 자기보고 신뢰도가 이산값에 뭉쳐 conformal 분위수 산출 불가 | W08 파일럿에서 분포 확인. 뭉치면 자기일관성 점수로 전환 |
| 조건 E의 추가 실행 비용 | E는 D와 같은 200행 평가셋에만 돌립니다 (`09c_make_agent_eval.py`, 구간마다 25건). 전체 쿼리에 돌리지 않습니다. 에이전트 신뢰도의 conformal 적용은 3회 반복 로그를 다시 쓰므로 추가 비용이 0입니다 |
| 평가셋이 작아 conformal 보정셋 분리가 어려움 | cross-conformal 사용. 보정 전용 쿼리를 추가 생성하지 않음 |
| 친화도 측정 종류(Kd/Ki/IC50) 혼재로 비교 왜곡 | 측정 종류 컬럼 보존, 종류별 보고. Boltz-2 출력은 pAffinity로 변환 후 비교 |

</details>

## 🔁 연장 트랙 (기수 종료 후)

<details>
<summary>도전 실험, 투고 로드맵, 외부 행사 일정 (펼치기)</summary>
<br>

12주 코어는 **저장소 공개까지**를 목표로 합니다. 아래는 남고 싶은 인원이 이어서 진행합니다. 주 투고
목표인 ICLR 2027 워크숍 마감이 2월이므로 1월 종료 후에도 여유가 있습니다.

| 시기 | 할 일 | 담당 |
| --- | --- | --- |
| 2027.01 | AlphaFold **3단계 도전 실험.** OpenFold3 50 타겟, 선택적으로 Boltz-2 200쌍 | 희망자 |
| 2027.01 | ICLR 2027 워크숍 목록 확인, 후보 2-3개의 마감과 분량, 형식 정리 | 리더 + 희망자 |
| 2027.01 | arXiv 프리프린트 초고 작성 후 워크숍 형식(4-8쪽)으로 축약. ISMB proceedings 마감 확정 시 병행 검토 | 집필 담당 2인 |
| 2027.02 | **ICLR 2027 워크숍 투고** | 집필 담당 2인 |
| 2027.04 | ISMB/ECCB 2027 포스터 초록 제출(250단어). 워크숍 채택 시 4/29-30 발표 | 참가 가능자 |

**논문 제목(가제)**: *Calibrated abstention in therapeutic AI agents, a difficulty-grounded benchmark
for drug-target prediction*

| 행사 | 일정 | 이 프로젝트와의 관계 |
| --- | --- | --- |
| **ICLR 2027 워크숍** (MLDD / GEM 계열) | 워크숍 2027-04-29~30, 샌프란시스코 Moscone Center. 마감 통상 2월 | **주 투고 목표.** 본회의 4/26-28, 마지막 이틀이 워크숍. ICLR 2026에서는 40개 워크숍이 열림. 개별 워크숍 개설과 마감은 12월경 목록 공개 후 확정 |
| **ISMB/ECCB 2027** | 2027-07, 코펜하겐 Bella Center. proceedings 1월 / 초록 4월경 (미확정) | 보조 투고 목표. proceedings는 공개 저장소 링크와 재현성을 필수로 요구하므로 **W13 저장소 정비가 그대로 투고 요건을 충족**. 포스터는 250단어 초록만으로 심사 |
| **제4회 AI 신약개발 경진대회 (4th JUMP AI)** | 본선 2026-09-07~10-02, 결과 11-06 | 주제는 정확히 겹치나 본선이 Phase 1과 충돌. 이번 기수는 불참, 다음 회차로 이월 |
| **2027 AI Co-Scientist Challenge Korea** | 전년 12월 공고 예상 | Track 2(과학기술 AI Agent 개발)에 본 프로젝트 산출물로 지원 가능. 기수 종료 후 확장 경로 |

ICLR 2027 워크숍의 개별 마감일과 ISMB/ECCB 2027의 key dates는 이 문서 작성 시점에 미공개입니다.
**W11에 두 공식 사이트를 다시 확인하고 위 표를 갱신합니다.**

</details>

## 📖 부록 A. W02 지정 논문

<details>
<summary>5개 묶음 23편. 별표는 전원 필독 (펼치기)</summary>
<br>

1인 1편으로 분담합니다. 별표는 **전원 필독**.

**A-1. 에이전트와 AI Scientist**

- Huang et al., **Autonomous biomedical research with an artificial intelligence agent** (*Science*, 2026).
  DOI [10.1126/science.adz4351](https://doi.org/10.1126/science.adz4351). 프리프린트 제목이 "Biomni"였고
  저널 게재 시 제목이 바뀌었습니다. 최신 SOTA 에이전트, 코드와 데이터 공개
- **ToolUniverse: An open platform for democratizing AI scientists** (arXiv 2509.23426). 우리가 얹을 인프라 층
- ★ Kapoor, Stroebl, Siegel, Nadgir, Narayanan, **AI Agents That Matter** (arXiv:2407.01502, 2024;
  **TMLR 2025**가 게재 기록). 에이전트 벤치마킹의 함정과 비용 통제 평가. **이 프로젝트 평가 설계의 직접 근거**

**A-2. 구조와 친화도 예측**

- Abramson et al., **Accurate structure prediction of biomolecular interactions with AlphaFold 3** (Nature, 2024)
- ★ Karelina, Noh, Dror, **How accurately can one predict drug binding modes using AlphaFold models?**
  (*eLife* 12:RP89386, 2023). DOI [10.7554/eLife.89386.2](https://doi.org/10.7554/eLife.89386.2),
  <https://elifesciences.org/articles/89386>. 예측 구조를 리간드 결합에 쓸 때의 한계. **우리 가설의 출발점**
- Buttenschoen et al., **PoseBusters: AI-based docking methods fail to generate physically valid poses**
  (Chemical Science, 2024). 평가 기준을 의심하는 법
- **OpenFold3 technical report** 및 2026-03 학습 데이터 공개 발표. 완전 개방형 co-folding의 현재 성능과
  컨소시엄이 스스로 지목한 항체-항원 취약점. 3단계 실험의 근거 문헌

**A-3. 벤치마크와 데이터 누출**

- Huang et al., **Therapeutics Data Commons** (NeurIPS Datasets & Benchmarks, 2021). 우리 데이터 기반
- ★ Wallach & Heifets, **Most ligand-based classification benchmarks reward memorization rather than
  generalization** (JCIM, 2018). cold split이 필요한 이유의 원전
- Chen et al., **Hidden bias in the DUD-E dataset leads to misleading performance of deep learning in
  structure-based virtual screening** (PLoS ONE, 2019)

**A-4. 보정과 선택적 예측**

- Angelopoulos & Bates, **A gentle introduction to conformal prediction and distribution-free uncertainty
  quantification** (2021). 실무 진입점, MAPIE 사용 전 필독
- ★ Ovadia et al., **Can you trust your model's uncertainty? Evaluating predictive uncertainty under
  dataset shift** (NeurIPS, 2019). **cold split은 곧 dataset shift**
- ★ Xiong et al., **Can LLMs express their uncertainty? An empirical evaluation of confidence elicitation
  in LLMs** (ICLR, 2024). <https://arxiv.org/abs/2306.13063>. 말로 표현된 신뢰도는 체계적으로 과신입니다.
  **조건 B, C, D가 전부 LLM 자기보고 신뢰도에 걸려 있는데 그 근거 문헌이 그동안 한 편도 없었습니다**
- Rakhshaninejad et al., **Conformal prediction for uncertainty estimation in drug-target interaction
  prediction** (arXiv:2505.18890, 2025). 조건 A의 최근접 선행 연구. 데이터 분할 시나리오별로 비교합니다
- Guo et al., **On calibration of modern neural networks** (ICML, 2017). ECE의 출처
- 보조: Tibshirani et al., *Conformal prediction under covariate shift* (NeurIPS, 2019); Geifman &
  El-Yaniv, *Selective classification for deep neural networks* (NeurIPS, 2017)

**A-5. 분자와 단백질 표현**

- Lin et al., **Evolutionary-scale prediction of atomic-level protein structure with a language model**
  (Science, 2023). ESM-2
- Su et al., **SaProt: Protein language modeling with structure-aware vocabulary** (ICLR, 2024).
  구조 정보를 토큰으로 넣는 법
- van Kempen et al., **Fast and accurate protein structure search with Foldseek** (Nature Biotechnology, 2024).
  3Di 알파벳의 출처

**보조 참고 (선택)**

- Sui et al., **Medea: An AI agent for therapeutic reasoning across biological contexts** (bioRxiv, 2026).
  DOI 10.64898/2026.01.16.696667. 초판 제목은 "An omics AI agent for therapeutic discovery"였습니다.
  보정된 기권의 최근접 선행 사례
- Inoue et al., **DrugAgent: Reliable Multi-Agent Integration of Conflicting Biomedical Evidence for
  Drug-Target Interaction Assessment** (arXiv:2408.13378). DTI에 직접 붙은 LLM 다중 에이전트이고
  반복 실행 라벨 안정성을 보고합니다. 우리 flip rate의 초기 형태라 **related work에 반드시 인용해야 합니다**
- **AssayBench** (2026). 도메인 특화가 항상 답이 아니라는 반례
- Passaro et al., **Boltz-2: Towards Accurate and Efficient Binding Affinity Prediction** (bioRxiv, 2025)
- Bran et al., **ChemCrow: augmenting large language models with chemistry tools** (Nature Machine Intelligence, 2024)
- Boiko et al., **Autonomous chemical research with large language models** (Nature, 2023)

> **2026년 발표 문헌은 서지정보가 유동적입니다.** W02에 DOI와 링크를 **직접 열어 확인한 뒤** 인용
> 목록에 올립니다.

</details>

---

## 📚 Archive

- Repository: <https://github.com/Pseudo-Lab/abstain-dti>
- Benchmark: `results/benchmark/queries.jsonl` · `results/benchmark/difficulty.tsv` *(M3에서 확정)*
- Evaluation protocol: [`results/benchmark/EVALUATION.md`](results/benchmark/EVALUATION.md) *(M1에서 확정)*
- Demo: `URL` *(M5)*
- Preprint: `URL` *(연장 트랙)*
- Presentation: `URL` *(W14)*

| Date | Content | Link |
| --- | --- | --- |
| `2026.10.10` | 프로젝트 킥오프 | `URL` |
| `2026.11.06` | M1 · split 프로토콜 동결 | `URL` |
| `2026.12.04` | M3 · 최소 척추 완주 | `URL` |
| `2026.12.25` | M4 · 결과 동결 | `URL` |
| `2027.01.09` | M5 · 최종 결과 공유 · repo 공개 | `URL` |

---

## Acknowledgement 🙏

이 프로젝트는 가짜연구소 Open Academy로 진행됩니다. 여러분의 참여와 기여가 '우연한 혁명(Serendipity
Revolution)'을 가능하게 합니다. 모두에게 깊은 감사를 전합니다.

abstain-dti is developed as part of Pseudo-Lab's Open Research Initiative. Special thanks to our
contributors and the open source community for their valuable insights and contributions.

## About Pseudo Lab 👋🏼

[Pseudo-Lab](https://pseudo-lab.com/) is a non-profit organization focused on advancing machine learning
and AI technologies. Our core values of Sharing, Motivation, and Collaborative Joy drive us to create
impactful open-source projects. With over 5k+ researchers, we are committed to advancing machine learning
and AI technologies.

<h2>Contributors</h2>
<a href="https://github.com/Pseudo-Lab/abstain-dti/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=Pseudo-Lab/abstain-dti" />
</a>
<br><br>

<h2>License</h2>

This project is licensed under the [MIT License](https://opensource.org/licenses/MIT).
