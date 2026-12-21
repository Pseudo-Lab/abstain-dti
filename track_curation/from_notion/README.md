# Notion 페이지에서 받은 스크립트

이 폴더의 파일은 **다른 경로로 돌아간 큐레이션 프로토콜**입니다. 참고 자료이고 정본이 아닙니다.
정본은 `track_curation/benchmark/03_standardize_ligands.py` 입니다.

## curate_ligands.py

- 출처: Notion `BindingDB Structural Data Curation` 페이지의 첨부 파일
- 받은 날: 2026-12-05
- 크기: 681 줄
- sha256: `61446e92a974954cee38a5b5c1963c3a724a9ca38b226b726c66a20fa97642c3`
- 내용을 수정하지 않았습니다. 받은 그대로입니다.

## 왜 정본이 아닌가

| | 이 스크립트 (Notion) | `03_standardize_ligands.py` (정본) |
| --- | --- | --- |
| 입력 | TDC 경로 | raw BindingDB 202610 |
| 행 | 208,626 | 722,656 측정 |
| 고유 SMILES | 99,772 | 280,017 |
| `Uncharger` | 없음 | 있음. 변경원 1 위 (2,853 건) |
| RDKit 판본 | 기록 없음 | 2026.03.6 |

규모가 3.5 배 작고 판본이 기록돼 있지 않으며, 전하 중성화가 없어 같은 약을 전하 유무로 두 번 셉니다.
결정 근거는 `.scratch/iclr2027-paper/decisions.md` D5 입니다.

## 정본으로 흡수할 부분 두 가지

1. 금속·라디칼·다성분 **review 큐** (사유 14 종)
2. **보조 counterion 규칙** - lactate, besylate, tosylate

아직 흡수하지 않았습니다. `.scratch/iclr2027-paper/open.md` O11 에서 다룹니다.
