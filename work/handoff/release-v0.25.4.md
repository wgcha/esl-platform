# release/v0.25.4 핸드오프 (C1 코어)

**접점 껍데기 커밋 = `444a10f9`** (B1·F1 은 이 커밋에서 시작 — 서명·스키마는 커밋 메시지에)

## C1 진행

| 단계 | 상태 | 커밋 |
|---|---|---|
| 1. 접점 껍데기 5개 + fixture(자리 값) | 완료 | 444a10f9 |
| 2. esl/doe/jig_grid.py 꺼내기 + d3cc5d9f 지문 골든(tests/doe/golden_v0254_c1 — 4세계, 새 코드 바이트 같음) | 완료 | 770c2d69 |
| 3. 지그 출처 칸 계산(run_source) · 출처별 파일 · 색인(finish_sources) | 완료 | 770c2d69·95e87b4e |
| 4. 문장 S-SRC·SRC_FALLBACK · N1 josa_latin · N2 force_units · 보고서 xc_sources | 완료 | 95e87b4e |
| 5. fixture = 실제 코어 산출물(xcompare_jig_spring.json/.npz·_fields.json·xcompare_sources.json) · 실측 | 완료 | 38ef0826 + 마지막 |

## 메모

- 시험 환경: /tmp/c1v254/env.sh (= /tmp/int253/env.sh, REPO_ROOT = 이 worktree).
- fixture: `tests/library/fixtures/xcompare/xcompare_jig_spring.json/.npz`·`xcompare_sources.json` = 껍데기(전 노드 문서에서 키 꼴만 —
  숫자 뜻 없음). 전 노드 `xcompare.json` fixture 는 아직 v0.25.3 바이트(새 코드로 다시 만들면 `inputs.force_unit` 키가 생김 — 통합 때).
  `make_fixture.py --mock` 일 때만 frontend/src/mock/fixtures 에 복사(F1 소유).
- 색인 문장 규칙: 기본 ≠ 실제 → `SRC_FALLBACK`, 아니면 (실제 a, 주 b — a 가 지그면 full, full 이면 첫 ok 지그) 판정. 둘 다 "비슷" 이면
  새 코드 `SRC_AGREE_SAME`(계약 §6.3 표에 없는 문구 — 같음 판정인데 유리한 설계안이 없는 경우).

## 구현 사실(계약과 다르게·더한 점 — 메인이 계약 §17 에 옮길 것)

- `jig_grid.run_group(..., tie_dofs=, cell_mm=, raws=)` 인수 추가, `values` 는 목록 또는 "하중 전달 뒤 부르는 함수"(스터디 전달 캐시
  순서 그대로 — 바이트 불변), `merge(results, cfg, srcs, keep_u=, recon=)`(d000 재현 recon 은 stages 가 묶음마다 만들어 넘김).
- 지그 출처 문서 `stats` 에 `n_budget_cut` 더함. 모든 하중 자료 없음 = 문서 `status: skipped`(XC_JIG_NO_SOURCE), arrays 없음.
- 같은 판정인데 둘 다 "비슷" = 새 문구 `SRC_AGREE_SAME`. S-TRUST 우선 = TRUST_VERDICT → TRUST_JIG_MAP → TRUST_TRANSFER.
  S-CUT 우선 = CUT_LOADS → CUT_DESIGNS → CUT_JIG_BUDGET → SKIP_SIZE.
- 하중 자료 없음 사유 코드 = `find` 사유 코드 그대로(npz 없고 json 만 = JIG_NO_DATA, Case 없음 = JIG_NOT_FOUND, Case 진단 code,
  sp_k 불일치 = JIG_SPRING_MISMATCH). 문구 = REASON_JIG_NOT_FOUND | REASON_JIG_OTHER.
- V-0254-5(cross = 스터디 ④): 같은 배치를 주면 상대차 0.0(완전 같음). 라이브러리 기본 auto 배치(frame 판정)는 스터디 ④ 계획
  배치(global)와 달라 1e-8 수준 차 — 시험은 스터디 배치를 비교 배치로 줌.
- V-0254-4(topo = 스터디 같은 메시 지그)는 스터디가 자기 d000 맞춤 하중을 쓰므로(Case 지그 아님) 값이 같을 수 없음 → 같은 호출
  (`jig_bc.factorize(sm_d, BC 노드 ID 이동)`·`respond`) 구조로만 확인(V-1 이 그 함수 = Case 재현임을 실제 파이프라인으로 확인).
- 보고서: 참고 칸 꼬리표·출처 꼬리표·다른 출처 접힘 CSS 는 색인 있을 때만 덧붙임(XC_CSS_SRC — v0.25.3 바이트 유지).
- `cli.sources_view(out_dir)` — 보고서·워커가 쓸 xc_sources 묶음 만들기.

## 실측(C1 — 계약 §9.2 추정 대비)

3만 노드(A 30 351 · B 29 156) · 설계안 2 · 하중 12 · 원천 묶음 2, backend auto, 2코어:
전 노드 57.4 s(분해 2 · 풀이 24 · RSS 최고 2.94 GB) / 지그 스프링 45.7 s(분해 4 = D·G · 풀이 24 · RSS 최고 2.47 GB) → 합 1.8배
(추정 2.5~3배보다 작음 — 지그 분해는 D·G = 4, 격자 준비가 추정보다 쌈). 메모리 피크 지그 ≤ 전 노드.

## 시험(마지막 실행)

- tests/library + tests/report + 스터디 지그 격자 골든(v0254 4세계 · v0252 · jig_grid_golden·e2e·stages·plan·view3d_src·view) +
  tests/mech grid_map·grid_force + opt/test_load_source + test_view3d_src: 412 passed.
- tests/doe test_v0252_c·test_v0252_int·test_view3d_scene: 50 passed.
- 새 시험: test_xcompare_jig_real.py(★ 실제 파이프라인 5) · test_xcompare_jig_core.py(20) · test_xcompare_jig_n1n2.py(25) ·
  test_xcompare_contract.py v0254 2 · tests/doe/test_v0254_jig_grid_golden.py(4).

## 미해결 · 메인 확인

- 전 노드 fixture `xcompare.json` 은 v0.25.3 바이트 그대로(새 코드로 다시 만들면 inputs.force_unit 추가) — 통합 때 `make_fixture.py --full --mock`.
- 프런트 목 복사는 `--mock`(F1 소유 폴더).
- V-0254-4 는 위 "구현 사실" 대로 스터디 같은 메시 지그와 값 대조 불가(구조 대조).

## 통합(INT) 진행 — 메인 지시: B1·F1 병합 → 접점 → 실제 산출물 왕복 → 시험 → 문서

| 단계 | 상태 |
|---|---|
| 1. 병합 b1(630dd456)·f1(1d836fa8) | 완료(충돌 0) |
| 2. 접점(env jig·jig_grid 시험 · XCOMPARE_SRC_DEFAULTS 실제 · sources_view · 진행 문구 · headline · 스키마 null · fixture 교체 · V-35) | 완료 |
| 3. 계약 §17 + D-0.25.4-23~29 | 완료 |
| 4. 화면 높이 판단 | 완료 — 위반 아님(1~3단 끝 1412 ≤ 1440, 페이지 1638 = v0.25.3 같음), D-29 |
| 5. 시험 전체(/tmp/int254/run_all.sh — STEPS=core 부터 하나씩, progress.txt) | 진행 중 |
| 6. 스크린샷 | 완료 work/screens/v0254_lib_xcompare_real_{jig_2560,jig_1280,full_2560}.png (/home/claude/int254_scripts/xcmeasure.mjs) |
| 7. VERSION·CHANGELOG·manual·field_check · 인수 메모 삭제 | 문서 완료, 메모 삭제는 마지막 |

- 접점 결정: report xc_sources = cli.sources_view 그대로(core_adapter 중복 로직 삭제) · 진행 문구 "출처 i/n · 설계안 j/D"(cli._src_progress — 출처 ≥ 2 일
  때만) · headline = narrate.headline(HEADLINE_IDS S-BEST→S-SAME→S-WORSE, 없으면 SCOPE·SRC·SRCMISS 뺀 첫 문장) · 색인 스키마 = 코어 꼴(npz 만 null)
  · backend env jig 키 = cli.XC_ENV_JIG_KEYS · 전 노드 키 = xcompare.FULL_SOURCE.
- 새 시험: worker/tests/test_v0254_int_xcompare_real.py(V-35 ★ 자식 프로세스) · tests/library/test_v0254_int_headline.py · vitest V-0254-35 3개.
