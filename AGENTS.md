# 작업 지침 (esl-platform)

계약 원본은 `docs/contracts/*.md`, 결정 기록은 `docs/decisions.md`. 충돌하면 계약이 우선한다.

## 코드 구조 원칙 (D-0.20.0-CODE, 2026-11-13)

- **둘 이상 모드(①②③④)가 쓰는 계산은 모드 무관 독립 모듈**로 둔다. 모듈은 `esl.doe` 를 import 하지 않고 파일 IO·설정 해석을 하지 않으며, 필요한 값은 인수로 받는다(예: `esl/doe/load_transfer.py`, `esl/doe/stiffness_metric.py`).
- **모드 차이는 선언형 계획 표 한 곳**에 열로 적는다(예: `esl/doe/transfer_plan.py` 의 `PLANS` — `reuse`·`mask`·`sm_ref`·`sm_rank` …). 호출하는 쪽(`stages.py`)은 계획 열만 읽고 시나리오 이름으로 분기하지 않는다. 새 계획 행은 모든 열을 채운다(빈 칸 = `CONFIG_INVALID`).
- 모드마다 다른 동작이 필요하면 먼저 계획 표에 열을 더하고, 그 열의 값으로 공용 함수를 고른다. 진단·결과 스키마는 모드 공통 1개.
- 값은 하드코딩하지 않는다: 기본값은 `esl/doe/__init__.py` DEFAULTS 또는 backend pydantic 중 한 곳에만 적는다. 다른 쪽은 그 값을 읽고, `config/esl_platform*.example.yaml` 은 생성한다.

## 작업 절차 (D-0.26.1-1, 2026-12-23 사용자 확정)

| 구분 | 해당 | 절차 |
|---|---|---|
| 큰 변경 | 계산·판정·저장 형식(파일·DB·API 응답)·파일 쓰기·삭제 중 하나라도 바뀜 | 계약 → 구현 → 통합 → 독립 검증 → 전체 시험 → PR |
| 작은 변경 | 그 밖(화면 배치·문구·도구·문서·내부 정리) | 구현 → 독립 검증 → 관련 시험 → PR. 계약 없음 |

- 어느 쪽인지 애매하면 큰 변경으로 본다.
- 계약은 100줄 이내: 바뀌는 것, 바꾸지 않는 것, 완료 기준만. 구현 메모·과정은 적지 않는다.
- 관련 시험 = `python scripts/test_affected.py`(바뀐 파일 → 영역 표 `tests/areas.yaml` + 바뀐 모듈을 직접·간접으로 쓰는 코드의 시험). 표에 없는 파일이 바뀌면 전체 시험. 전체 시험(`scripts/test-all`)은 큰 변경과 서버 배포 전에 한다.
- 옛 결과 동일 원칙은 그대로다. 확인은 저장된 바이트 기록이 아니라 `python scripts/compare_runs.py`(같은 환경에서 main 과 현재를 각각 실행해 산출물 비교)로 한다. PR 판정은 사례를 고르지 않은 전체 실행 결과로 한다. 저장된 기록 시험(`recorded_golden` 표식)은 지우지 않지만 환경에 따라 실패할 수 있어 PR 판정에는 쓰지 않는다. 표식은 기록과의 비교만 담은 시험에 단다(동작 단언은 표식 없는 시험으로 나눈다).
- 손으로 고치지 않는 파일: `frontend/src/api/generated.ts`(API 명세에서 생성), `config/esl_platform*.example.yaml`(틀 + 코드 기본값에서 생성), `docs/contracts/openapi_p1b.json`. 버전은 `VERSION` 과 CHANGELOG 제목만 고친다.
