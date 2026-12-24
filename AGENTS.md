# 작업 지침 (esl-platform)

계약 원본은 `docs/contracts/*.md`, 결정 기록은 `docs/decisions.md`. 충돌하면 계약이 우선한다.

## 코드 구조 원칙 (D-0.20.0-CODE, 2026-11-13)

- **둘 이상 모드(①②③④)가 쓰는 계산은 모드 무관 독립 모듈**로 둔다. 모듈은 `esl.doe` 를 import 하지 않고 파일 IO·설정 해석을 하지 않으며, 필요한 값은 인수로 받는다(예: `esl/doe/load_transfer.py`, `esl/doe/stiffness_metric.py`).
- **모드 차이는 선언형 계획 표 한 곳**에 열로 적는다(예: `esl/doe/transfer_plan.py` 의 `PLANS` — `reuse`·`mask`·`sm_ref`·`sm_rank` …). 호출하는 쪽(`stages.py`·`stage_*.py`)은 계획 열만 읽고 시나리오 이름으로 분기하지 않는다. 새 계획 행은 모든 열을 채운다(빈 칸 = `CONFIG_INVALID`).
- 모드마다 다른 동작이 필요하면 먼저 계획 표에 열을 더하고, 그 열의 값으로 공용 함수를 고른다. 진단·결과 스키마는 모드 공통 1개.
- 값은 하드코딩하지 않는다: 기본값은 `esl/doe/__init__.py` DEFAULTS 또는 backend pydantic 중 한 곳에만 적는다. 다른 쪽은 그 값을 읽고, `config/esl_platform*.example.yaml` 은 생성한다.
- 강성 스터디 단계 코드(`esl/doe/`)는 기능별 `stage_*.py` 로 나눈다(D-0.26.2-1). 새 기능은 해당 `stage_*` 파일에, `stages.py` 에는 조립만(`run_stage` 와 `bd_*`) 둔다. 표는 아래층 → 위층 순서이고, 각 파일은 표에서 자기보다 위에 적힌 줄(아래층)만 import 한다(지연 import 포함, `tests/doe/test_stage_modules.py` 가 검사).
  시험에서 이름을 바꿔 끼울 때는 `tests/doe/stage_patch.py` 의 `patch`(그 이름을 쓰는 모듈 전부에 건다)를 쓴다.

| 파일 | 맡은 기능 |
|---|---|
| `stage_common.py` | 실행 맥락 Ctx, 스냅샷 선택값 읽기, 폴더·문서·이름, 문구 틀, 결과 모으기 |
| `stage_input.py` | 기준 메시·물성·④ 입력 준비 |
| `stage_load.py` | 하중 전달, 지지점, 경계 매핑 |
| `stage_stiffness.py` | 강성 지표(기준 풀이·C_solve·1차 섭동) |
| `stage_region.py` | 평가 영역 마스크 |
| `stage_jig.py` | 지그 기본: tie 노드·표면·모드·기준, 옛 지그 고정 |
| `stage_sources.py` | 하중 출처 표(RANK_SOURCES·NODAL_SOURCES)와 켜짐·준비 판정 |
| `stage_select.py` | 비드 선택 결과 사용: 안 설계 벡터·격자 미리보기·최적안 rad |
| `stage_pos_u.py` | 위치 변수 U: 하중 따라가기 준비·지그 tie 노드·진단 표 |
| `stage_select_prep.py` | 비드 선택 준비: 입력·하중·자동 제안·그래프·선택 확정 |
| `stage_jig_methods.py` | 지그 3방식(고정·변위·스프링) 평가 |
| `stage_jig_grid.py` | 격자 지그(메시가 다른 형상) |
| `stage_nodal.py` | 노드 힘 출처(경계력·내력) 준비·평가 |
| `stage_rank.py` | 순위 지표 선택과 경고 |
| `stage_design.py` | 안 1개의 메시와 이어하기 해시 |
| `stage_scene.py` | 낙하 씬별 3D, 기여도·차이·umax 핀 |
| `stage_jig_view.py` | 지그 3D·진단 뷰·출처별 순위 보기·3D 다시 만들기 |
| `stage_nodal_view.py` | 노드 힘 출처의 보기·3D |
| `stage_jig_post.py` | 지그 응답 적용·BD_POST 지그 블록·지그 CSV |
| `stage_solve.py` | 안 풀이와 하중 전달 진단 |
| `stage_pos_u_eval.py` | 위치 변수 U 기준 안 평가 |
| `stage_compare_load.py` | ④ 형상 비교의 하중 준비 |
| `stage_mesh_ladder.py` | 형상 1개 메시 만들기(사다리·시도 기록) |
| `stage_mesh.py` | ④ 형상 비교의 메시 단계 |
| `stage_post.py` | 순위 CSV·안 3D·최적안 묶음·정리 |
| `stage_compare_post.py` | ④ 형상 비교의 후처리 |
| `stages.py` | 진입점: 단계 목록, `run_stage`, 단계별 조립 |

## 작업 절차 (D-0.26.1-1, 2026-12-23 사용자 확정)

| 구분 | 해당 | 절차 |
|---|---|---|
| 큰 변경 | 계산·판정·저장 형식(파일·DB·API 응답)·파일 쓰기·삭제 중 하나라도 바뀜 | 계약 → 구현 → 통합 → 독립 검증 → 전체 시험 → PR |
| 작은 변경 | 그 밖(화면 배치·문구·도구·문서·내부 정리) | 구현 → 독립 검증 → 관련 시험 → PR. 계약 없음 |

- 어느 쪽인지 애매하면 큰 변경으로 본다.
- 계약은 100줄 이내: 바뀌는 것, 바꾸지 않는 것, 완료 기준만. 구현 메모·과정은 적지 않는다.
- 관련 시험 = `python scripts/test_affected.py`(바뀐 파일 → 영역 표 `tests/areas.yaml` + 바뀐 모듈을 직접·간접으로 쓰는 코드의 시험). 표에 없는 파일이 바뀌면 전체 시험. `esl/doe/*.py` 가 바뀌면 `tests/doe` 는 그 모듈을 실제로 실행한 시험 파일만 고른다(실행 기록 `tests/doe_modules.json`. 큰 변경 뒤나 도구가 "다시 만들기"를 안내하면 `python scripts/doe_test_map.py`). 전체 시험(`scripts/test-all`)은 큰 변경과 서버 배포 전에 한다.
- 옛 결과 동일 원칙은 그대로다. 확인은 저장된 바이트 기록이 아니라 `python scripts/compare_runs.py`(같은 환경에서 main 과 현재를 각각 실행해 산출물 비교)로 한다. PR 판정은 사례를 고르지 않은 전체 실행 결과로 한다. 저장된 기록 시험(`recorded_golden` 표식)은 지우지 않지만 환경에 따라 실패할 수 있어 PR 판정에는 쓰지 않는다. 표식은 기록과의 비교만 담은 시험에 단다(동작 단언은 표식 없는 시험으로 나눈다).
- 손으로 고치지 않는 파일: `frontend/src/api/generated.ts`(API 명세에서 생성), `config/esl_platform*.example.yaml`(틀 + 코드 기본값에서 생성), `docs/contracts/openapi_p1b.json`. 버전은 `VERSION` 과 CHANGELOG 제목만 고친다.
