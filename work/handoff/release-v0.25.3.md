# release/v0.25.3 이어받기 (통합 INT — C1·B1·F1)

## 통합 진행 (INT, /tmp/int253/ 로그·env.sh)
- [x] 1 병합: b1(28a84fc3)·f1(19d13854) → 58d84c47 (충돌 없음)
- [x] 2a 워커 = `cli.xcompare_stage` 한 곳(env = `cli.xcompare_env()` 기본 위에 작업 params `xcompare_env`, API env 에
  `memory_margin` 추가). executor 끔 = 코어 자식 없이 skipped(문구 = 코어 자원 REASON_XC_DISABLED). 오류 코드 XC_NOT_AVAILABLE 하나.
- [x] 3 라벨(코어): 하중 = 씬 라벨(DROP_*·LOAD_LABEL*), 중복이면 LABEL_SRC "(버전)", 설계안 = 버전(모델 다르면 "모델 · 버전"),
  칸 라벨 cells[].label(CELL_LABEL). BEST·WORSE·DMODE = "컴플라이언스가 가장 큰 하중", WORST_LOAD = "최대 변위가 가장 큰 하중".
- [x] 4 `xcompare.mapping_cons_warn` 1e-3(3곳) → warnings MAPPING_CONSERVATION → S-TRUST TRUST_TRANSFER.
- [x] 5 LIMIT_FULL 에 두께·재료 한계 + designs[].versions ≥ 2 이면 ADD_LIMIT_MERGED.
- [x] 2b 프런트 = 코어 꼴(refs 배열·객체, limit·warnings 객체, cells.label, outline 선분, mode.label·zone_label, 판정 코드 →
  낱말), 목 = 실제 fixture(make_fixture.py 가 frontend/src/mock/fixtures/ 로 복사), V-0253-30 프런트 시험, check:api 통과
  (schemas XcompareSummary.limit = XcompareSentence|None). e2e XCOMPARE = SUCCEEDED·ok(3버전). **발견**: 워커 _lib_report 가
  xc 를 안 넘겨 보고서가 옛 구성이었음 → xcompare.load 로 넘김.
- [x] 6 bundle csv 에 xcompare.json(raw 에 xcompare.npz) — test_p3_ux::test_analysis_bundle
- [x] 8 스크린샷 work/screens/v0253_lib_xcompare_real_{2560,1280}.png (스크립트 /home/claude/int253_scripts/xcshot.mjs, 목 빌드
  /home/claude/dist-mock-int-0253). 문장 모순 없음(BEST = C 최대 하중, WLOAD = umax 최대 하중 — 문장에 정의 적음)
- [x] 9 문서: CHANGELOG·VERSION 0.25.3·버전 시험 2곳·user.md·admin.md §4.13·field_check_v0253·계약 §15.2·D-0.25.3-21~24
- [ ] 7 시험 전체: `nohup /tmp/int253/run_all.sh`(STEPS="core backend worker vitest checkapi tsc", 진행 /tmp/int253/progress.txt,
  로그 /tmp/int253/<step>.log) → 끝나면 이 메모·wip-*.md 삭제 커밋


## 접점 껍데기 커밋 (B1·F1 은 이 해시부터)

- 접점 커밋: **dc18e375** (push 완료). 그 뒤 실제 구현 커밋들(아래 "끝난 일").
- `esl/library/xcompare.py` — `SCHEMA`·`DOC_KEYS`·`*_KEYS`·`NPZ_KEYS`·`OUTLINE_PREFIX`·`REASONS`·`XPLAN`·`SOURCES`·
  `run(entries, target, opts, env) -> (doc, arrays)`·`empty_doc(status, code, text, …)`(skipped·failed 문서)·
  `fields(doc, arrays, cells, max_cells)`(= `GET …/xcompare/fields` 응답 본문, 없는 칸 = EslError `XC_NOT_AVAILABLE`, 상한 초과 =
  `INPUT_INVALID`)·`save(doc, arrays, out_dir, writer)`·`load(out_dir) -> (doc, arrays|None) | None`·`source_ok(source)`
  (아니면 422 `XC_SOURCE_UNAVAILABLE`)·`thresholds_of(th)`.
- `esl/library/narrate.py` — `build(doc, messages, cfg)`·`RULES`·`SLOTS`·`MESSAGES_PATH`.
- `esl/library/report_analysis.py` — `write(..., xc=None)`, xc = `{"doc": xcompare 문서, "arrays": npz | None}`.
- `esl/library/cli.py` — **B1 이 그대로 부를 함수**: `xcompare_stage(out_dir, writer, entries, target, analysis_res, cfg, env,
  base_design=None, enabled=None, echo)`(끔 = skipped, 예외 = failed 문서 저장 · 예외를 밖으로 내지 않음 → 분석 SUCCEEDED),
  `xcompare_env(doe_cfg=None, opt_cfg=None)`(스터디 설정 → env, 인수 없으면 코어 DEFAULTS). CLI `python -m esl.library xcompare
  --root R --analysis AID [--base-design EID] [--off]`, `report` 는 xcompare.json 이 있으면 새 구성.
- `esl/library/settings.py` — `xcompare` 블록(SCHEMA + DEFAULTS 채움), `XCOMPARE_DEFAULTS`, `xcompare_thresholds(cfg)`
  (= 블록 + `cos_min` ← convergence.cos_min). backend 기본값(B1)은 `XCOMPARE_DEFAULTS` 와 같은 이름·값.
- `resources/lib_summary_messages.json` — 문구 원본. **설치·묶음 스크립트 자원 목록에 추가 필요(B1 — deploy/install-common.ps1·
  collect-offline.sh·collect-offline.ps1)**.
- fixture: `tests/library/fixtures/xcompare/xcompare.json`·`xcompare.npz`·`fields_example.json` — **220ff866 부터 실제 코어
  산출물**(하중 3 × 설계안 2, `make_fixture.py` 로 다시 만듦). dc18e375 의 손으로 만든 예시와 키는 같고 값만 다름.

### §7.1 에 더한 키(계약 보정 — 계약 §15 에 적음)
- `designs[].is_base`, `loads[].drop_class`, `own[].a`·`own[].b`(비교한 두 설계안), `cells[].umax_at.zone_label`,
  `cells[].mode.label`, `cells[].transfer.{fail_frac, placement, strategy, warnings, support}`, `inputs.units_label`.
- `summary.limit` = S-LIMIT 문장 객체(목록 `sentences` 에는 안 넣음). `PAIR_{패턴}_none` 3문구(크기 달라 MAC 없음).
- 설계안 id = `D1`…(버전 자연 정렬 순), 하중 id = 항목 ID. `refs.cells` = `[[load, design], …]`,
  `refs.pairs` = `[{kind: "load", a, b} | {kind: "design", load, a, b}]`. `warnings[]` = `{code, design?, load?, text}`.
- `cut.designs` = 잘린 설계안의 mesh_sha256 목록.

### env(작업 params `xcompare_env`) — B1
`cli.xcompare_env(doe_cfg, opt_cfg)` 가 만드는 키: `solver`(opt solver)·`reaction_warn`(solve)·`eval_region{mode, free_edge_mm, boxes}`
(rank)·`load_transfer`(스터디 load_transfer 절 — `support_tol_mm` 있으면 지지 이전 거리)·`mode`(opt_run.mode)·
`frame{frame_min_holes, frame_match_mm, frame_resid_mm, hole_min_perimeter_mm}`·`memory_margin`(run). 실행 때만
`raw_of(entry_id) -> raw dict`(raw 없는 항목 — 고른 하중·설계안만 읽음), `progress(text)`("설계안 n/D — 이름"), `messages`(선택).
opts = `{"base_design": 항목 ID|None, "source": "full", "thresholds": settings.xcompare_thresholds(cfg), "analysis": analysis.json
결과, "grid": {nx, ny}|None}` — `xcompare_stage` 가 채움.

## 끝난 일
- dc18e375 접점 껍데기 · c7a6bd6d pattern(특징 이동)·step_graph.placement_of·run·narrate · 177f8e3b 보고서·cli·V-1~14 ·
  220ff866 V-15~25·CLI e2e·fixture(실제 산출물).
- 배치 판정 꺼내기: `esl/doe/step_graph.py` `placement_of(fc)` 새 순수 함수, `stages._lt_decide_placement` 가 부름(동작 동일).

## 시험 상태 (C1 완료)
- `tests/library` + `tests/report` 135 passed(23 s). V-0253-1~25 = test_xcompare_core(1~14)·test_narrate(15~20)·
  test_xcompare_regress(21~25)·test_library_e2e::test_v0253_xcompare_cli_stage(실제 등록 항목 CLI).
- 골든: `tests/library/golden/v0252_digest.json` = 062dfd7c 코드(`git worktree /tmp/wt_0252`)로 만든 64 지문 — 새 코드 결과와 같음.
- V-26 스터디 골든: tests/doe test_v0252_golden·test_pos_u_golden·test_jig_grid_golden·test_vbead_golden·
  test_depth_section_golden + tests/test_view3d_golden **40 passed**(313 s). placement 꺼낸 뒤 test_lt_modes·test_load_transfer·
  test_step_graph_fixed·test_transfer_plan 115 passed, test_step_graph·test_view3d_src 19 passed.
- 실측(SuperLU, 2코어): 3만 노드 · 설계안 2 · 하중 12(cross 포함) = 69.7 s(분해 2 · 풀이 24), 최대 RSS 2.95 GB.
  6만 노드는 이 머신 cgroup 한도(≈5.7 GB)에서 OOM — 22만 노드 SuperLU 추정 15.5 GB(현장 cholmod/pardiso 로 E-0253-5).

## 결정·발견
- 3-2-1 은 하중 항목 것(XPLAN sup 열) → 설계안 안에서 지지 집합별로 분해(같은 메시 항목은 보통 같은 3-2-1 → 분해 = D).
- `mesh_sha256` 에 두께가 안 들어가므로 두께만 다른 버전은 한 설계안으로 묶인다(계약 정의 그대로 — 시험 합성 항목은 두께를 넣음).
- 이 머신 솔버 = SuperLU 만(cholmod 없음): 22만 노드 추정 15.5 GB > 가용 7 GB → `memory_margin` 이 있으면 그 설계안 칸
  `XC_MEMORY`. 실측은 6만 노드로(아래).
- S-TRUST 의 "매핑 보존 오차 임계 초과" 조건은 임계 키가 §8.1 에 없어 넣지 않음(검증 판정·전달 far_frac·반력·지지 fallback 만).

## 남은 일 (C1 범위 밖 / 미해결)
- B1: 설치·묶음 스크립트 자원 목록에 `resources/lib_summary_messages.json`, backend 기본값 = `XCOMPARE_DEFAULTS`,
  워커 단계 `lib_xcompare` = `cli.xcompare_stage` 호출(env = `cli.xcompare_env(스터디 doe cfg, opt cfg)` + `raw_of`).
- S-TRUST "매핑 보존 오차 임계 초과" — §8.1 에 키 없음(메인 결정 필요).
- Q-1·Q-2 답이 바뀌면 `xcompare.SOURCES`·XPLAN 행만 개정.

## 다음 명령
```
cd /home/claude/wt_v0253 && export PYTHONPATH=$PWD:$PWD/packages/beadgraph/src
/tmp/rdvenv/bin/python -m pytest -q tests/library
nohup /tmp/rdvenv/bin/python -m pytest -q tests/doe/test_v0252_golden.py tests/doe/test_pos_u_golden.py \
  tests/doe/test_jig_grid_golden.py tests/doe/test_vbead_golden.py tests/doe/test_depth_section_golden.py \
  tests/test_view3d_golden.py > /tmp/c1_v26.log 2>&1 &
```
