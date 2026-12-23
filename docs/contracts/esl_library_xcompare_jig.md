# 계약: 라이브러리 종합분석 v2 — 하중 × 설계안 비교에 지그 출처(지그 스프링 ESL) 넣기 (XJ, v0.25.4)

- 상태: **초안**(2026-12-16). 가정 2개(§16 Q-1·Q-2)로 진행 가능. 이 문서가 원본.
- 기준: `release/v0.25.4` = main d3cc5d9f(v0.25.3), 읽기만 감사. 아래 줄 번호는 d3cc5d9f 기준.
- 결정 기록: `docs/decisions.md` 2026-12-16 D-0.25.4-1~22. 충돌하면 이 계약이 우선.
- 앞 계약: `esl_library_analysis_v2.md`(LA2 — §3.2 출처 표·§14 Q-1) · `esl_jig_case.md`(지그 3방식·§3.7 고정 규칙·§3.8 지표·§9 `source_load`) · `esl_jig_grid_map.md`(격자 지그) · `esl_tstar_manual_jig_force.md` §3(강제 부여). 이 계약은 그 위에 **새 파일·새 키만** 더한다.

### 사용자 결정 (원문, 변경 금지 — 2026-12-16)

> v0.25.3 Q-1 "지그 스프링 출처도 넣을까요?" → **"출처 넣어."**
> v0.25.3 Q-2 "설계안 = 라이브러리 등록 버전만?" → **"등록된 버전으로 두자"**

현장 맥락(2026-11-24 ④ 출처별 결과): 지그 변위 MAC 0.994 · umax −6.6 %, 지그 스프링 MAC 0.994 · umax −5.7 % — 낙하 변형 재현은 지그 쪽이 전 노드 ESL 보다 맞다. 지그 스프링 경계(확정): tie 노드 면내 1·2 자유, 법선 3 = 스프링 k(α × 자기 강성)로 가상 받침에 연결, 가상 받침 = 법선 g 지정 변위, 3-2-1 은 면내 행만(강체 모드 제거 — 반력 ≈ 0, 정보 `JIG_AUX_REACTION`). 다른 메시 = 3 mm 격자 지그 매핑(`grid_map`) + 강제 부여(v0.25.2 `tie_force`).

---

## 0. 감사 (d3cc5d9f, 읽기만)

### 0.1 라이브러리 항목이 가진 것

| 자료 | 있나 | 위치 |
|---|---|---|
| 메시 · 전 노드 ESL `f` · `u_rel` · 3-2-1(`support_node_id`·`support_dof`) | 있음 | `esl/library/entry.py:33 RAW_KEYS` → `raw.npz` |
| 지그 tie 노드 · 구속 방향 · 바닥 g · 스프링 k · 지그 맞춤 하중 | **없음** — `RAW_KEYS`·`SUMMARY_KEYS`·`entry.json` 어디에도 없다 | `entry.py:33·35·242` |
| Case 폴더 위치 | 있음 — `meta.source{case_dir, run_id, snapshot_dir, files{경로·sha256}}` | `entry.py:244` |
| 항목 수정 | 불가(`ENTRY_EXISTS` — 정정 = 새 등록 + retire) · `raw.npz` sha256 기록 | `entry.py:290·304` |

### 0.2 Case 가 가진 것 · 이미 있는 읽기 경로

| 자료 | 위치 |
|---|---|
| 지그 스프링 결과 `04_esl/jig_spring.npz`(`f` 맞춤 하중 · `u_val` · 구속 `bc_node·bc_dir·bc_val·bc_kind` · 스프링 `sp_node·sp_dir·sp_k·sp_g`) + `jig_spring.json`(`status`·`tie_dofs`·`spring{k_mode, alpha, k_value}`·`fit`·`recon`·`energy{C_mix, E}`·`warnings`) | `esl/view3d_src.py:36 CASE_PLAN`, `esl/pipeline.py:1860` |
| **읽기 전용 찾기 함수** `source_load.find(key, meta, raw) -> (dir, doc, f, bc, why)` — 항목 스냅샷 `04_esl` → 같은 Case `runs/*/04_esl`(최근순) → Case `04_esl`, 후보 조건 = `u_rel.npz` 노드 ID 같음 · 값 1e-9 상대 같음, `bc` = 구속 배열(노드 **ID**), 없음 = 사유 문자열 | `esl/library/source_load.py:117`(강성 스터디 `_ns_find`·`_jg_prep`, 비드 최적화 OPT_LOAD 가 이미 씀 — esl_jig_case §9) |
| 격자 지그 재료 = 항목 raw(메시 · `u_rel` · 3-2-1) + 위 `f`·`bc` | `esl/doe/stages.py:6912 _jg_prep` |

### 0.3 지그 계산 코드가 묶인 곳

| 계산 | 지금 | 묶임 |
|---|---|---|
| 방식 표 · 구속/스프링 행 · 분해 · 응답 · 지표(C_mix · E) | `esl/mech/jig_bc.py`(`METHODS`:28 · `factorize`:466 · `respond`:647 · `per_esl_C`:584) | 독립 순수 모듈 — 그대로 호출 가능 |
| 격자(복셀 변위장 · tie 골격) · 잡기(band · snap · force) · 형상 BC · 공용 실행기 | `esl/mech/grid_map.py`(`build_group`:239 · `capture`:389 · `run_shape`:1120 · `force_diag`:992) | 독립 순수 모듈 — 그대로 호출 가능 |
| **원천 묶음 만들기**(항목별 find 결과 → (메시 · tie 집합 · tie_dofs · 스프링 파라미터) 묶음 · 같은 묶음 sp_k 일치 확인 · 프레임 변위 · `f_<src>` 배열) | `stages._jg_prep`:6912~7075 | **`Ctx`·파일 쓰기와 섞임** |
| **형상 1개 실행 어댑터**(배치 → ŷ·R · 셀 전달 하중 · 강제 부여 구멍 가장자리 · `run_shape` · 묶음 합치기) | `stages._jg_shape`:7153~7271, `_jg_merge_map`:7102 | **`Ctx`·`_plan_loads`·캐시와 섞임** |
| 강제 부여 경고 문구 자리 값 | `stages._jg_force_fields`:7424 · `_jg_shift_fields`:7464 · `_jg_fmt`:7420 | stages 안 순수 함수 |
| 같은 노드 지그(안 = 기준 BC 를 노드 ID 로 옮겨 K_d 분해) | `stages._jig_design_multi`:4543 — 알맹이는 `jig_bc.factorize`·`respond` 3줄 | 옮길 것 없음(호출만) |

### 0.4 후속 2건(v0.25.3 Verifier N1·N2)의 원인

| # | 원인 | 위치 |
|---|---|---|
| N1 | `final_sound` 가 **마지막 글자 1개**를 글자 이름으로 읽는다 — "Corner" 의 r → 알(ㄹ 받침) → "Corner**이**". 낱말은 "코너"(받침 없음) | `esl/library/narrate.py:129`·`_LATIN_FINAL`:106 |
| N2 | 쌍 그림 하중 범례 단위가 화면 리터럴 `unit="N"` · 보고서 범례는 단위 없음. 모델 단위계가 kg·mm·ms 이면 힘 = kN | `frontend/src/pages/library/xcompare/XcompareView.tsx:227`, `esl/library/report_analysis.py`(쌍 그림 `legend_label="F_n"`) |

### 0.5 결론 — 지그 자료 얻는 방식 (최소 해석)

| 방식 | 판단 | 근거 |
|---|---|---|
| (a) 등록 때 지그 자료를 항목에 새로 저장 | **이번에 안 함**(후속 R-1) | 항목은 수정 불가·`RAW_KEYS` 고정이라 새 항목에만 생김 → 지금 등록된 항목 전부가 옛 항목이 됨. 등록 흐름·항목 스키마·등록 화면 변경 없이 되는 (b) 가 이미 있다 |
| **(b) Case 폴더에서 읽기 전용으로 다시 준비** | **채택** | `source_load.find` 가 그 일을 이미 하고 스터디·비드 최적화가 같은 경로를 쓴다(새 읽기 규칙 0). `u_rel` 대조로 "그 항목의 ESL 과 같은 계산의 지그 결과" 만 받는다. 쓰기 0(SPDM·입력·Case·항목 폴더) |
| **(c) 지그 자료 없는 항목 = 전 노드 출처에서 봄 + 문장** | **채택**(§5) | Case 가 지워졌거나 v0.24.4 이전 ESL(지그 파일 없음)이거나 Case 를 다른 t* 로 다시 계산한 항목 — 지그 출처 행렬에서 그 하중 행만 비우고 알린다. 전 노드 행렬은 지금처럼 전부 나온다. 한 행렬 안에 두 출처 값을 섞지 않는다(Q-2) |

---

## 1. 범위 · 비범위 · 용어

### 1.1 범위

- **A 지그 스프링 출처** — 하중 × 설계안 행렬 · 등가하중/변형 모드 비교 · 요약 문장을 지그 스프링 ESL 로 한 벌 더 만든다(§4). 전 노드 출처는 그대로 계산·표시.
- **B 출처 전환** — 화면 토글 1개 · 기본 출처 = 지그 스프링 · 출처끼리 판정이 다르면 알리는 문장(§6·§8).
- **C 공용 모듈** — stages 의 격자 지그 준비·실행 어댑터를 모드 무관 모듈로 꺼냄(§3.1, 스터디 결과 바이트 불변).
- **D 작은 후속** — N1 조사(로마자 낱말) · N2 힘 단위(§11).
- v0.25.3 Q-2 확정: 설계안 = 등록된 모델 버전만(LA2 §14 갱신, 코드 변경 없음).

### 1.2 비범위

- **지그 변위(`jig_disp`)를 기본으로 계산** — 같은 코드 경로라 구현은 거의 공짜지만 계산은 공짜가 아니다: 스프링과 구속 패턴이 달라 설계안 × 원천 묶음마다 분해 +1(§9.2 — 지그 비용이 다시 2배), tie 변위를 강제하므로 umax 가 설계에 둔감하고 한계 `JIG_DISP_FROM_TARGET` 이 붙는다(esl_jig_case §3.8-4·§3.9). → 출처 표에 **`opt` 행**(설정 `xcompare.sources` 에 넣으면 계산, 기본 끔 — D-0.25.4-4). 화면·문장·시험은 출처 키에 일반이라 추가 코드 없음.
- 지그 고정(`jig`) · 경계력 · 내력 출처 — 표에 `later` 행만(LA2 와 같음).
- 등록 때 지그 자료 저장(R-1) · 격자 크기 수렴 진단(`conv_mm`) · 3D 지지 표식 · 지그 보기 — 스터디 화면의 몫.
- 출처를 섞은 한 행렬(§0.5 c) · 덱/비드 최적화의 지그 출처(esl_jig_case §9 그대로) · 옛 분석 다시 만들기.
- 라이브러리에 없는 메시·STEP 을 설계안으로(Q-2 확정 — 강성 스터디 ④ 의 몫).

### 1.3 용어 (LA2 §1.3 위에 더함)

| 말 | 뜻 (이 계약에서 고정) |
|---|---|
| **출처** | 하중 + 경계를 만든 방법. 키 = `esl.view3d_src.KEYS`. 이름 = `esl.val_src.LABEL`("지그 스프링" · "전 노드 ESL") — 새 이름을 만들지 않는다 |
| **지그 하중** | Case `<src>.npz f`(지그 맞춤 하중 — 그 항목 낙하 변형을 지그 경계에서 재현하도록 맞춘 힘) |
| **지그 경계** | Case `<src>.npz` 구속·스프링 행 = `jig_bc.build_bc` 결과(tie 법선 스프링 k · 바닥 g, 3-2-1 면내 행) |
| **원천 묶음** | (하중 항목 메시 · tie 집합 · tie_dofs · 스프링 파라미터)가 같은 하중들 — esl_jig_grid_map §1.2 정의 그대로 |
| **강성 지표(지그)** | `C` = E_기준 + (C_mix − C_mix,기준) — 스터디 지그 순위 지표 `jig_bc.per_esl_C` 그대로(esl_jig_case §3.8). 기준 = 같은 하중 행의 기준 설계안 칸. **작을수록 강함**(같은 뜻) |
| **변형 지표(지그)** | 평가 영역 최대 변위 `umax` = 지그 응답 u 의 max‖u‖ — 스터디 `umax_<pe>_ev` 와 같은 정의 |
| **참고 칸** | 격자 지그 매핑에서 체결부를 강제로 붙였거나 못 붙인 비율이 한도를 넘은 칸(`grid_map.force_diag` 의 `ref` — v0.25.2 "참고용" 규칙 그대로) |
| **기본 출처** | 화면·보고서·요약이 먼저 보여 주는 출처(§6.2) |

---

## 2. 사용자 결정 해석 (최소 해석 + 근거)

| 원문·요구 | 해석 | 근거 |
|---|---|---|
| "출처 넣어." | 지그 스프링 출처를 **더한다**(전 노드 출처를 대체하지 않음) | 질문이 "지그 스프링 출처**도**" — 옛 항목·옛 분석·덱은 전 노드 하중을 쓴다 (D-0.25.4-2) |
| 지그 자료의 출처 | Case 폴더 읽기 전용(`source_load.find`) | §0.5 (D-0.25.4-1) |
| 강성·변형 지표 | 스터디 지그 순위와 같은 지표·같은 함수 | LA2 D-0.25.3-4 "스터디와 값이 달라질 길을 없앤다" 의 지그판 (D-0.25.4-6) |
| 기본 출처 | 지그 스프링(자료가 있을 때) | 현장 결론 "낙하 변형 재현은 지그 쪽이 맞다", 스터디 기본 `rank.metric = jig` (D-0.25.4-9, Q-1) |
| "등록된 버전으로 두자" | 설계안 = 분석 항목의 메시 — 변경 없음 | LA2 Q-2 가정 확정 (D-0.25.4-21) |

---

## 3. 공용 모듈 · 계획 표 · 독립성 (AGENTS.md D-0.20.0-CODE)

### 3.1 꺼낼 범위 — 새 모드 무관 모듈 `esl/doe/jig_grid.py`

격자 지그의 "준비 → 형상 실행" 풀이 틀을 두 번째 호출자(라이브러리 비교)가 쓰므로 stages 밖으로 옮긴다. **본문 이동 + 인수화만**(식·순서·합 순서·동률 규칙 불변).

| 새 함수 | 옮기는 본문 | 인수(파일 IO·설정 해석·`Ctx` 없음) |
|---|---|---|
| `index_bc(bc_ids, node_id) -> bc_idx` | `_jg_prep` 의 구속 노드 ID → 인덱스(밖이면 `MODEL_MISMATCH`) | 구속 사전 · 노드 ID |
| `frame_disp(raw, P, frames) -> {frame: u}` | `_jg_U`:6873 | raw · tie 노드 · `METHODS.frame` 값 |
| `source_groups(items, methods) -> (groups, dropped)` | `_jg_prep` 묶음 키 · 같은 묶음 sp_k 일치(1e-9) 확인 | items = `[{entry_id, raw, frame, found{src: {doc, f, bc_idx}}}]` — **찾기는 호출자 몫** |
| `build(group, cell_mm, methods) -> (G, arrays, gdoc)` | `_jg_prep` 의 `gm.build_group` · `f_<src>`·`cellF_<src>`·`cellM_<src>`·`ok_<src>` 배열 | 묶음 · 칸 크기 · 방식 |
| `run_group(mesh_S, sup_idx, G, arrays, eids, *, methods, placement, frame_A, frame_dst, load_fn, jig_params, cfg, solver_cfg, omega, ev_mask, keep_u, values, marks_max) -> res` | `_jg_shape` 묶음 1개 몸통(ŷ·R · 출처별 하중 = `load_fn(src_loads, variant)` · 구멍 가장자리 · `gm.run_shape`) | 하중 전달은 **호출자가 준 함수**(스터디 = `_plan_loads`, 라이브러리 = `load_transfer.run_transfer_plan`) |
| `merge(results, cfg) -> out` | `_jg_shape` 의 묶음 합치기 + `_jg_merge_map`:7102 | 묶음 결과 목록 |
| `force_slots(tt, far_default)` · `shift_slots(sh)` · `fmt(v)` | `_jg_force_fields`·`_jg_shift_fields`·`_jg_fmt` | 진단 사전 → 문구 자리 값 |

stages 에 남는 것: `Ctx` 읽기·`prep/jig_grid.json`·`g<k>.npz` 쓰기 · 계획 `_jg_kind`·`_jg_cfg`(설정 검증) · 수렴 진단 값 목록(`values` — 만들어서 넘김) · d000 재현(`recon`) · 순위·경고 문구·3D. `_jg_prep`·`_jg_shape` 는 위 함수를 부르는 얇은 껍데기가 된다.

**바이트 불변**: `prep/jig_grid.json`·`prep/jig_grid/g*.npz`·`run/designs/*/jig_grid.json`·`result.json`·`ranking.csv`·보고서 — 기존 골든(`tests/doe/test_jig_grid_golden.py`·`test_jig_grid_e2e.py`·`test_jig_stages.py`) + 옮기기 전(d3cc5d9f) 코드로 떠 둔 지문 골든(V-0254-24).

### 3.2 출처 표 `xcompare.SOURCES` — 열을 더한다(모든 칸 채움, 빈 칸 = `CONFIG_INVALID`)

| 키 | `state` | `solve` | `load` | `method` | `limit` |
|---|---|---|---|---|---|
| `full` | `on` | `sup321` | `entry` | `none` | `LIMIT_FULL` |
| `jig_spring` | **`on`** | `jig` | `case` | `spring` | `LIMIT_JIG_SPRING` |
| `jig_disp` | **`opt`** | `jig` | `case` | `prescribed` | `LIMIT_JIG_DISP` |
| `jig` | `later` | `jig` | `case` | `fixed` | `LIMIT_JIG` |
| `bforce` · `fint` | `later` | `sup321` | `case` | `none` | `LIMIT_FULL` |

- `state`: `on` = 켤 수 있고 기본 설정에 들어감 · `opt` = 설정 `xcompare.sources` 에 적을 때만 · `later` = 설정에 적으면 `CONFIG_INVALID`.
- `solve`: `sup321` = 3-2-1 지지 + `evaluate.evaluate`(지금 경로) · `jig` = 지그 경계 + `jig_bc`. `load`: `entry` = 항목 raw `f` · `case` = `source_load.find` 의 `f`(+ `bc`). `method` = `jig_bc.METHODS` 키. `limit` = S-LIMIT 문구 코드.
- `check_plan` 추가 검사: 키 = `view3d_src.KEYS` · `solve = jig` 행의 `method` 는 `METHODS[method].src == 키` · `load = entry` ⇔ `source_load.SOURCES[키].accept == "raw"`.
- 실행기는 **열만 읽는다** — `if source == "jig_spring"` 같은 이름 분기 금지(V-0254-20).

### 3.3 계획 표 `xcompare.XPLAN` — 새 열 `jig`(지그 경계를 설계안에 놓는 법)

| 관계 | 판정(불변) | `load`·`sup`·`disp`·칸 종류(불변) | **`jig`** | 뜻 |
|---|---|---|---|---|
| `self` | `mesh_sha256` 같음 | raw · entry · I · 낙하 그대로 | **`case`** | Case 지그 경계·지그 하중 그대로(노드 ID → 인덱스). Case 결과와 같은 값(V-0254-1) |
| `topo` | `topo_sha256` 같음 | node · node · I · 같은 하중 | **`node`** | 같은 노드 ID 에 같은 지그 경계(방향·g·k 고정)·같은 하중 — esl_jig_case §3.7 "기준 고정" 규칙(스터디 같은 메시 지그) |
| `cross` | 크기 비 ≤ `size_tol` | work · xfer · interp · 같은 하중 | **`grid`** | `cell_mm` 격자 지그 매핑(`jig_grid.run_group`) — tie 잡기 band → snap → **강제 부여**, 하중 = 셀 전달, 3-2-1 = `sup` 열 결과(다른 출처와 같은 지지) |
| `size` | 그 밖 | none · none · none · 비움 | **`none`** | 비움 `XC_SIZE_MISMATCH` |

칸 함수 = 표 `(SOURCES.solve, XPLAN 열 값)` 로 고른다: `sup321` → 지금의 `load`·`sup` 열 함수, `jig` → `jig` 열 함수(`case`·`node`·`grid`). `XPLAN_VALUES["jig"] = ("case", "node", "grid", "none")`.

### 3.4 독립성 · import 금지

| 모듈 | 허용 | 금지 |
|---|---|---|
| `esl/doe/jig_grid.py`(새) | numpy · `esl.errors` · `esl.mech.{grid_map, jig, jig_bc}` · `esl.doe.load_transfer` · `esl.library.normalize` | `esl.doe.stages`·`scenario`·`esl.doe`(DEFAULTS·settings) · `esl.library.{source_load, xcompare}` · `esl.pipeline` · `esl_platform` · `esl_worker` · 파일 IO · 설정 해석 · 시나리오/계획 이름 |
| `esl/library/xcompare.py` | LA2 목록 + `esl.doe.jig_grid` · `esl.mech.{jig_bc, grid_map}` · `esl.library.source_load` | `esl.doe.stages`(그대로) · 출처 이름 분기 |
| `esl/library/narrate.py`·`pattern.py` | 그대로(numpy·표준 라이브러리) | `esl.doe`·`esl.mech`·`esl.pipeline` |
| `esl/mech/grid_map.py`·`jig_bc.py` | **수정 없음**(호출만) | — |

---

## 4. 지그 출처 칸 계산 (정의 — 새 식 0)

### 4.1 하중 · 경계 얻기 (하중 항목마다 1회)

`source_load.find(키, meta, raw)` → `f`(항목 노드 순서) · `bc`(노드 ID) · 진단 문서 `jd`. 받는 조건 = 그 함수 그대로(`status == "ok"` · `u_rel` 대조). 못 찾음 = §5.

### 4.2 관계별 계산

| `jig` 열 | 분해 | 응답 | 근거 함수 |
|---|---|---|---|
| `case` | 구속 패턴(`jig_bc.pattern_sha`)이 같은 하중끼리 1회 `jig_bc.factorize(sm_d, BC)` | 하중마다 `jig_bc.respond(h, F, BC_k)`(값·바닥은 하중마다) | Case `pipeline._jig_method` 재현 풀이와 같은 호출 |
| `node` | 같음(BC·F 를 노드 ID 로 설계안 인덱스에 옮김 — 방향·g·k·F 고정) | 같음 | `stages._jig_design_multi` 와 같은 호출 |
| `grid` | 원천 묶음마다 1회(스프링 패턴) | `jig_grid.run_group` → `grid_map.run_shape` | esl_jig_grid_map §1.3 — 하중 = 셀 전달(`cell_mm`, 합력·모멘트 보존), g = 골격 보간, k = 묶음 합 보존, 3-2-1 면내 = 설계안 3-2-1(LA2 `xfer`) |

- 분해 수 = 설계안마다 (그 설계안에 닿는 원천 묶음 수). 상한·순서 = §9.3.
- 설계안 메모리 확인 = 전 노드 단계가 한 판정(`_memory_ok`)을 그대로 따른다(전 노드에서 비운 설계안은 지그도 `XC_MEMORY`). 지그 분해 메모리 ≤ 3-2-1 분해(esl_jig_grid_map §8).

### 4.3 칸 값

| 키 | 지그 출처에서의 값 |
|---|---|
| `C` | `jig_bc.per_esl_C(C_mix, C_mix,ref, E_ref)`. ref = 같은 하중 행의 **기준 설계안 칸**, 그 칸이 비면 설계안 순서 첫 채운 칸(이때 `rel_C` = null — LA2 규칙 그대로). ref 칸 자신 = E_ref |
| `umax` · `umax_at` | 응답 u 의 평가 영역 max‖u‖ · 그 위치(`cfield.umax_pin`) |
| `rel_C` · `rel_u` · `rows` · `cols` · `own` | LA2 §4.1 식 그대로(`C`·`umax` 만 위 정의). `rel_C` = (C_mix − C_mix,기준)/E_기준 = 스터디 점수 s − 1 |
| `mode` · MAC · `grid_u` | u 에 `stiffness_metric.remove_rigid` 뒤 LA2 와 같은 함수 |
| `grid_F` · 하중 패턴(cos · 중심 · 집중도) · `sum_abs_f` | **지그 하중** 기준(기준 설계안에 못 올린 하중 = `source_load.summary_for_mapping(entry, f)`) |
| `reaction_rel` | 3-2-1 면내 반력비 `aux_reaction_rel`(정보 — 스프링 반력은 지지력이라 0 이 아님) |
| **`jig`**(새) | `{C_mix, E, W_F, W_g, R_sum, ref(설계안 id), pattern_sha, via: case\|node\|grid}` |
| **`jig_map`**(새, `grid` 칸만) | `{n_clusters, n_band, n_snap, n_force, n_miss, n_far, dist_max_mm, area_ratio_min, area_ratio_max, load_dF_rel, load_dM_rel, shift_mm?, ref: bool, codes[]}` — `run_shape` 의 `map.tie`·하중 행에서 그대로 |
| `transfer` | `grid` 칸 = 셀 전달 진단(`dF_rel`·`dM_rel`·`small_frac`·`placement`), `case`·`node` = null |

하중 행 새 키 `loads[].jig = {status: ok|missing, code?, reason?, fit_mac, recon_mac, umax_err, warnings[], npz_sha256}`(Case 진단 문서 값 그대로 — 경로는 적지 않음).

주의(문장에 반영 없음, 표만): 변위 제어가 지배하는 아주 강한 설계안은 `rel_C < −100 %` 가능(esl_jig_case §3.8-5) — 정렬·판정은 유효.

---

## 5. 지그 자료 없음 · 대체 규칙

| 상황 | 지그 출처 문서 | 전 노드 문서 | 알림 |
|---|---|---|---|
| 하중 일부만 지그 자료 없음 | 그 하중 **행 전체 비움**(칸 `skipped.code = XC_JIG_NO_SOURCE`, 사유 = `find` 의 사유 코드별 자원 문구) · 열 집계(`cols`)·쌍 비교에서 뺌 | 그대로(전부) | 문장 `S-SRCMISS`(§6.3) — 수 · 이름 |
| 모든 하중이 없음 | `status: "skipped"`, `reason.code = XC_JIG_NO_SOURCE` | 그대로 | 기본 출처 = 전 노드로 내려감 + 문장 `SRC_FALLBACK` |
| 설계안의 대표 항목(대상 항목)만 있고 하중이 아님 | 영향 없음(설계안은 메시만 씀) | — | — |
| 원천 묶음 안 sp_k 불일치 · 구속 노드가 메시 밖 | 그 하중만 비움(`XC_JIG_NO_SOURCE`, 사유 = 원문) | 그대로 | `S-SRCMISS` 에 포함 |
| 지그 풀이 실패(`JIG_SUPPORT_DEGENERATE` · tie 못 붙임 비율 > `tie_miss_frac_max` 등) | 그 칸 `XC_JIG_FAILED`(detail = 코드) | 그대로 | 빈 칸 사유 툴팁 + `S-TRUST` 아님(값이 없으므로) |
| 지그 단계 전체 예외 | `status: "failed"` + 사유 | **영향 없음**(먼저 저장) | 전 노드로 내려감 + `SRC_FALLBACK` |

사유 코드(자원 `REASON_*`): `XC_JIG_NO_SOURCE`(자식 사유 `JIG_NOT_FOUND` = Case 에 결과 없음 / `JIG_NO_DATA`·그 밖 = Case 진단 문서의 code) · `XC_JIG_FAILED` · `XC_JIG_BUDGET`(§9.3). 문구 예: "이 하중의 Case 에 지그 스프링 결과가 없습니다 — Case ③ ESL 을 다시 계산하면 생깁니다." 문구에는 코드를 넣지 않는다(코드 = `loads[].jig.code`·`skipped.detail` — v0.26.0).

원칙: **지그 출처가 어떻게 되든 전 노드 `xcompare.json` 은 먼저 쓰이고 바뀌지 않는다**(V-0254-21·22).

---

## 6. 출처별 결과 구조

### 6.1 파일 (분석 폴더 — 새 파일만)

| 파일 | 내용 | 스키마 |
|---|---|---|
| `xcompare.json` · `xcompare.npz` | **전 노드 출처 — 이름·키·바이트 그대로**(§10) | `esl/xcompare/1` |
| `xcompare_<키>.json` · `xcompare_<키>.npz` | 그 출처 문서 — 같은 스키마·같은 키 + 새 키(`cells[].jig`·`jig_map` · `loads[].jig` · `inputs.jig{cell_mm, tie_force, methods}` · `source_compare`) · `source = 키` | `esl/xcompare/1` |
| `xcompare_sources.json` | 출처 색인(아래) — 전 노드만 계산한 분석에는 **없음** | `esl/xcompare_sources/1` |

```
xcompare_sources.json
{schema, created_at, default, effective, order[키…],
 items[{key, label, short, status: ok|skipped|failed, reason?: {code, text}, file, npz,
        n_loads, n_loads_ok, n_cells_ok, n_cells_ref}],
 agree[{a, b, verdict: same|partial|diff|na, best_a, best_b, rows_n, rows_flip[{load, best_a, best_b}]}],
 sentence: {id: "S-SRC", level, code, text, refs} | null,
 stats{seconds, n_factorizations}}
```

읽기·쓰기 = `xcompare.save(doc, arrays, out_dir, writer, source=None)` · `load(out_dir, source=None)` · `save_sources`·`load_sources` 넷만. `source=None` = 지금 파일(전 노드).

### 6.2 기본 출처

- `default` = 설정 `xcompare.default_source`(기본 **`jig_spring`**). `effective` = `order`(= default → 나머지 설정 순)에서 `status == "ok"` 이고 기준 설계안 열에 채운 칸이 1개 이상인 첫 출처(D-0.25.2-15 "주 출처가 비면 다음 출처를 기본으로" 와 같은 규칙).
- 근거: 현장 결론(낙하 변형 재현 = 지그 쪽) · 스터디 기본 지표 = 지그. 전 노드는 옛 항목·덱 하중과 맞대어 보는 용도로 남긴다(Q-1).
- `AnalysisOut.result.xcompare.headline`·보고서 첫 구성 = `effective` 출처.

### 6.3 문장 규칙 (LA2 §6.1 표에 행을 더함 — 상한 `max_sentences` 8 유지)

| ID | 낼 조건 | 수준 | 문구 코드 | 자리 |
|---|---|---|---|---|
| **S-SRC** | 문서에 `source_compare` 가 있음(= 출처 ≥ 2 계산) | 아래 표 | `SRC_AGREE` · `SRC_PARTIAL` · `SRC_DIFF` · `SRC_NA` · `SRC_FALLBACK` (+ 덧붙임 `ADD_SRC_ROWS`) | S-SCOPE·S-MEM **다음** |
| **S-SRCMISS** | 지그 자료 없는 하중 ≥ 1(§5) | warn | `SRC_MISSING_LOADS` | S-SRC 다음 |
| S-TRUST(확장) | 기존 + **참고 칸**(`jig_map.ref`) · Case 지그 진단 경고(`loads[].jig.warnings` — `JIG_FIT_POOR`·`JIG_LOAD_CANCEL` 등) | warn | 기존 `TRUST_TRANSFER` + 새 `TRUST_JIG_MAP`(참고 칸 수 · 가장 먼 강제 거리) | 그대로 |
| S-CUT(확장) | 기존 + 분해 예산으로 비운 칸(§9.3) | info | 새 `CUT_JIG_BUDGET` | 그대로 |
| S-LIMIT | 항상 | muted | `SOURCES[출처].limit` — `LIMIT_FULL`(불변) · `LIMIT_JIG_SPRING` · `LIMIT_JIG_DISP` | 맨 끝(상한 밖) |

출처 일치 판정(`effective` 출처 a 와 다른 `ok` 출처 b — 전 노드가 a 면 b = 설정 순 첫 지그):

| 판정 | 조건(§LA2 4.2 "가장 유리한 설계안" 을 출처마다 구해 견줌) | 수준 | 문구 뜻 |
|---|---|---|---|
| `same` | 두 출처의 가장 유리한 설계안이 같음(둘 다 "비슷" 포함) | info | "지그 스프링과 전 노드 출처 모두 {design} 이 유리합니다." |
| `partial` | 한쪽만 유리한 설계안을 정하고 다른 쪽은 "비슷"(또는 엇갈림) | info | "{a} 에서는 {design} 이 유리하지만 {b} 에서는 차이가 작습니다." |
| `diff` | 두 출처가 **서로 다른** 설계안을 유리하다고 하거나, 같은 설계안을 한쪽은 유리(≤ −sig) 다른 쪽은 불리(≥ +sig) | **warn** | "하중 출처에 따라 판정이 다릅니다 — {a} 에서는 {design_a}, {b} 에서는 {design_b} 이 유리합니다." |
| `na` | 설계안 1개 · 한쪽 열 집계 없음 | — | 문장 없음(`SRC_NA` 는 색인 기록용) |
| (덧붙임) | 공통 하중 행 중 `rows.best` 가 출처마다 다르고 두 출처 모두 1·2위 차이 ≥ sig 인 행 ≥ 1 | — | `ADD_SRC_ROWS` "하중 {n}개에서는 유리한 설계안이 출처마다 다릅니다." |

- 문구 원본 = `resources/lib_summary_messages.json`(코드에 한국어 문장 없음). 출처 이름 = 자원 낱말 `SRC_<키>`(값 = `val_src.LABEL` 과 같은 글자 — 시험 대조). 문장당 숫자 ≤ 2 · 조사 꼴 규칙 그대로.
- **한 곳에서 만든 글자**: S-SRC 문장 = `xcompare_sources.json sentence`. `effective` 출처 문서(전 노드가 아니면)의 `summary.sentences` 에 같은 객체가 들어가 상한 8 안에 센다. 전 노드 문서는 건드리지 않으므로, 화면·보고서가 **S-SRC 가 없는 출처를 보여 줄 때는** 색인 문장을 문장 목록 위 꼬리표 1줄로 붙인다(목록 밖 — S-LIMIT 과 같은 취급, 목록은 그 문서의 ≤ 8 그대로).
- `SRC_FALLBACK`(warn): `default != effective` — "지그 스프링 자료가 없어 전 노드 ESL 출처로 보여 줍니다."(사유는 색인 `items[].reason` — v0.26.0)
- `narrate.build` 는 순수 그대로: `doc.source_compare`·`doc.source` 만 읽는다. 전 노드 문서에는 두 키가 지금과 같아(`source_compare` 없음) 새 규칙이 문장을 내지 않는다 → 전 노드 문장 불변.

### 6.4 한계 문구 (뜻 고정 — 확정 문구 = 자원)

- `LIMIT_JIG_SPRING`: "지그 스프링 등가하중(낙하 변형을 체결부 스프링 경계에서 재현하도록 맞춘 힘)을 같은 크기·같은 받침 조건으로 준 선형 정적 비교입니다 — 순위를 보는 용도이며 값 자체는 낙하 결과가 아닙니다. 메시가 다른 설계안에는 체결부를 격자로 옮겨 붙였습니다. 설계안은 메시로 구분하므로 두께·재료만 다른 버전은 한 설계안으로 묶입니다."
- `LIMIT_JIG_DISP`: 위 + "체결부 변위를 낙하 결과 그대로 강제하므로 최대 변위는 설계 차이에 둔합니다."
- `ADD_LIMIT_MERGED`(LA2) 그대로.

---

## 7. 설계안 간 지그 매핑 — 경고 반영

| 관계 | 지그 경계 | 칸 표시 | 문장 |
|---|---|---|---|
| `self` | Case 그대로 | 표시 없음 | — |
| `topo` | 같은 노드 — 방향·g·k 는 하중 항목 형상 기준 고정 | 표시 없음 | — (한계 문장에 "같은 받침 조건") |
| `cross` | 격자 매핑 | `jig_map.ref` 참 = 칸 오른쪽 위 작은 꼬리표 **"참고"**(스터디 순위표 "참고" 와 같은 낱말) · 툴팁 = 경고 문구 | `S-TRUST TRUST_JIG_MAP` |
| `size` | 없음 | 회색 + 사유(지금 그대로) | `S-CUT SKIP_SIZE`(지금 그대로) |

`cross` 칸 경고(`warnings[]` — `{code, load, design, text, detail?}`, 문구 = 자원 `WARN_<code>`, 자리 값 = `jig_grid.force_slots`·`shift_slots` — 스터디 경고와 같은 숫자):

| 코드(스터디와 같은 이름) | 조건(스터디와 같은 임계 — env `jig_grid`) | 참고 칸 | S-TRUST |
|---|---|---|---|
| `JIG_GRID_TIE_FORCED` | 강제로 붙인 체결부 ≥ 1(수/전체 · % · 옮긴 거리 최소·중앙·최대) | (강제 + 못 붙임) 비율 > `tie_miss_frac_max` 일 때 | 참고 칸만 |
| `JIG_GRID_TIE_FAR` | 옮긴 거리 > `tie_force_far_warn_mm` ≥ 1곳 | **항상** | 예 |
| `JIG_GRID_TIE_UNPLACED` | 못 붙임 ≥ 1 | 비율 규칙 | 참고 칸만 |
| `JIG_GRID_TIE_SHIFT` | 구멍 가장자리 통째 어긋남 > 임계 | 항상 | 예 |
| `JIG_GRID_TIE_SNAP` | 노드 1개로만 잡은 체결부 ≥ 1 | 아니오(정보) | 아니오 |
| `JIG_GRID_LOAD_RESID` | 지그 하중 셀 전달 뒤 합력·모멘트 오차 > `load_resid_warn` | 아니오 | 예 |
| `JIG_GRID_AREA_RATIO` · `JIG_GRID_FRAME_SHIFT` · `JIG_GRID_OUTSIDE` · `JIG_AUX_REACTION` | 스터디 정보 코드 그대로 | 아니오 | 아니오(목록·툴팁만) |

- 참고 칸 판정 = `grid_map.force_diag` 의 `ref` **한 곳**(새 판정 식 없음).
- 판정 보수 규칙(D-0.25.2-INT-10 과 같은 눈): **가장 유리한 설계안**(§LA2 4.2)을 정할 때, 그 설계안 열의 최악 하중 칸이 참고 칸이면 `S-BEST` 대신 `BEST_REF`(warn — "가장 유리하게 나오지만 체결부를 강제로 붙인 참고 값입니다")로 바꾼다. 순위 값·`rows`·`cols` 는 바꾸지 않는다.
- 한계 문장(§6.4)의 "격자로 옮겨 붙였습니다" 는 `cross` 칸이 1개 이상일 때만 붙는 덧붙임 `ADD_LIMIT_GRID` 로 둔다.

---

## 8. API · 화면 · 보고서

### 8.1 작업 · 단계

`LIB_ANALYZE` 단계 `lib_xcompare` **안에서** 출처를 차례로: 전 노드(지금 그대로 저장) → 설정 순 지그 출처 → 색인. 코어 진입점 = `cli.xcompare_stage` 한 곳(인수 불변, 반환 = 전 노드 문서 — 지금과 같음; 새 `cli.xcompare_sources_stage` 를 그 안에서 부름). 진행 문구 "출처 i/n · 설계안 j/D". 작업 종류·DB 변경 없음(마이그레이션 없음).

### 8.2 API (고정 필드명 — `backend/esl_platform/api/schemas.py` ↔ `frontend/src/api/types.ts`, `check:api`)

| 항목 | 변경 |
|---|---|
| `AnalysisOptions` | **새 필드 없음**(출처는 설정으로만 — 만들기 화면 변화 0) |
| `AnalysisOut.result.xcompare` | 새 키 2개(색인이 있을 때만): `source`(= `effective`) · `sources[{key, label, status}]`(색인 `items` 순서). 기존 키 `status·n_loads·n_designs·base_design·headline` — `headline` 은 `effective` 출처 문서의 **대표 문장**(`narrate.headline` — §17.3, D-0.25.4-23). 색인 없는 분석 = 키 없음(응답 바이트 불변) |
| `GET /library/analyses/{id}/xcompare` | 새 선택 쿼리 `source`: 없음 = `xcompare.json`(**지금과 같은 응답**) · 키 = 그 출처 파일. 모르는 키·`later` = 422 `XC_SOURCE_UNAVAILABLE`, 파일 없음 = 404 `XC_NOT_AVAILABLE` |
| `GET …/xcompare/fields` | 같은 선택 쿼리 `source` |
| **새** `GET …/xcompare/sources` → `XcompareSourcesOut` | `xcompare_sources.json` 그대로. 없음 = 404 `XC_NOT_AVAILABLE`(화면 = 출처 1개로 취급) |
| `XcompareOut` | 새 선택 최상위 키 `source_compare: dict \| None`. 안쪽 원소(칸·하중의 새 키)는 코어 dict 그대로(지금 규칙) |
| 묶음 zip | "csv" += `xcompare_*.json` · `xcompare_sources.json`, "raw" += `xcompare_*.npz` |

### 8.3 화면 (`AnalysisDetail.tsx` · `xcompare/XcompareView.tsx`)

- **새 조작 1개**: "하중 × 설계안" 카드 머리, 기존 [강성 C | 변형 umax] **왼쪽**에 출처 토글 [지그 스프링 | 전 노드 ESL](글자 = `sources[].label`). 같은 `xc-toggle` 컴포넌트·같은 모양. 출처가 1개면(옛 분석 · 전 노드만) **보이지 않음** — 그때 화면은 v0.25.3 과 같은 DOM.
- 토글 1개가 **요약 카드 · 행렬 · 쌍 그림**을 함께 바꾼다(상태 1개). 처음 값 = `result.xcompare.source`. 고른 칸은 출처를 바꿔도 유지(그 출처에서 빈 칸이면 선택만 해제).
- `status != ok` 출처 = 토글 칸 비활성 + 사유 툴팁(`items[].reason.text`).
- 요약 카드: 그 출처 문서의 문장. S-SRC 가 그 문서에 없으면 색인 문장을 목록 위 꼬리표 1줄(warn 이면 warn 띠).
- 행렬 칸: 참고 칸 꼬리표 "참고"(§7) · 지그 자료 없는 하중 행 = 회색 행 + 사유 툴팁. 강성 토글 툴팁은 출처별 자원 문구(전 노드 "컴플라이언스 — 작을수록 강함" / 지그 "지그 경계 컴플라이언스(받침 일 포함) — 작을수록 강함").
- 쌍 그림 하중 범례 단위 = `inputs.force_unit`(§11.2).
- 2560 × 1440 한 화면·카드 안 스크롤 규칙 그대로. 새 버튼·카드·접힘 0.

### 8.4 보고서 (`report_analysis.write(..., xc=None, xc_sources=None)`)

- `xc_sources=None`(전 노드만·옛 분석) = **v0.25.3 과 같은 바이트**(N1·N2 영향 칸만 예외 — §10).
- 있으면: 요약 = `effective` 출처 문장(위 꼬리표 규칙 같음) → 1. 하중 × 설계안 비교 = `effective` 출처 표(C · umax, 참고 칸 꼬리표) + 닫힌 `<details>` "다른 하중 출처 — {이름}" 에 나머지 출처의 같은 표 → 2. 쌍 그림 = `effective` 출처만 → 상세 → 한계(그 출처 `limit`).
- 문장은 다시 만들지 않는다(파일 글자 그대로 — LA2 V-0253-25 규칙).

---

## 9. 설정 · 계산 비용 · 상한

### 9.1 새 설정 — `library.yaml` `xcompare` 블록 (3곳 같은 이름·값: `esl/library/settings.py` SCHEMA · 새 상수 `XCOMPARE_SRC_DEFAULTS` · `config/library.example.yaml`; 워커 대체값 = `core_adapter.xcompare_defaults()` 가 코어 상수를 읽음)

| 키 | 기본 | 뜻 |
|---|---|---|
| `sources` | `["full", "jig_spring"]` | 계산할 출처(순서 = 표시 순). `full` 필수 · `state` 가 `on`·`opt` 인 키만(그 밖 `CONFIG_INVALID`) · 중복 금지. `["full"]` = v0.25.3 동작 |
| `default_source` | `"jig_spring"` | 기본 출처. `sources` 에 없으면 `full` |
| `jig.max_factorizations` | 12 | 지그 출처 1개의 분해 수 상한(§9.3 — 임시값) |

- 설치본 `library.yaml` 에 키가 없으면 위 기본으로 채운다(LA2 §8.1 과 같은 방식) → **업데이트한 설치본은 새 분석부터 지그 출처가 켜진다**.
- `XCOMPARE_DEFAULTS`(판정 임계)는 **건드리지 않는다**. `settings.xcompare_thresholds` 는 새 키 3개를 빼고 돌려준다(전 노드 문서 `thresholds`·`cfg_sha256` 불변). 새 함수 `settings.xcompare_sources(cfg) -> {sources, default_source, jig}`.
- **그대로 받는 값**(복제 금지 — 작업 params `xcompare_env`, 스터디 생성과 같은 읽기 경로): `rank.jig` 의 `normal_kink_deg`·`aux321_dup_deg`·`aux_reaction_warn`(env `jig`) · `rank.jig_grid` 블록 전부(env `jig_grid` — `cell_mm` 3.0 · 잡기 한도 · `tie_miss_frac_max` · **`tie_force`** · `tie_force_far_warn_mm` · `load_resid_warn` 등, 새 스냅샷과 같은 채움 = 강제 부여 켬). `cli.xcompare_env` 키 집합 = API env 키 집합(LA2 V-0253-31 규칙 그대로).
- 전 노드 문서의 `cfg_sha256` 은 v0.25.3 과 같은 env 키 집합으로(새 env 키 `jig`·`jig_grid` 제외), 지그 문서는 포함해서 계산.

### 9.2 계산 비용 (추정 — C1 이 실측해 §17 에)

기호: D = 설계안 수(≤ 4), K = 하중 수(≤ 12), G = 원천 묶음 수(보통 = 하중을 가진 설계안 수 ≤ D).

| 항목 | 전 노드(지금) | + 지그 스프링 | + 지그 변위(`opt`) |
|---|---|---|---|
| 분해 | D(지지 집합이 갈리면 ≤ D·G) | **+ D·G**(설계안마다: 자기 묶음 1 + 다른 메시 묶음마다 1) | + D·G 더 |
| 풀이 | ≤ K·D | + ≤ K·D | + ≤ K·D |
| 준비 | 전달 W · 변위 보간 | Case 읽기 K 회 · 격자(묶음마다 복셀장·골격 5~20 s) · 셀 전달(W 캐시는 전 노드 단계와 같은 키면 재사용) | 공유 |
| 메모리 피크 | 분해 1개 | 같음(차례로 · 분해를 놓고 다음) | 같음 |

- **D 2 · K 12 · G 2(두 버전에 하중이 다 있음)**: 분해 2 → **6**, 풀이 24 → 48. 추정 3~6 분 → **8~16 분(약 2.5~3배)**. "약 2배" 는 하중이 한 버전에만 있을 때(G 1: 분해 2 → 4).
- 22만 노드 분해 1회 ≈ 150 s(esl_jig_grid_map §8 외삽 N^1.5) — D 4 · G 4 최악 = 지그 분해 16 ≈ 40 분 → 상한(§9.3).
- 실측 계획: C1 = 3만 노드 · D 2 · K 12 합성(LA2 §15.2 와 같은 조건 — 그때 69.7 s · 2.95 GB)에서 출처별 시간·분해 수·최대 RSS, 현장 = E-0254-6.
- `stats`(지그 문서) = `{n_factorizations, n_solves, seconds, n_groups}` · 색인 `stats.seconds` = 전체.

### 9.3 상한 · 비움 규칙

| 규칙 | 내용 |
|---|---|
| 행렬 크기 | `max_loads` 12 · `max_designs` 4 — **전 노드 단계가 고른 하중·설계안·기준을 지그 출처가 그대로 쓴다**(다시 고르지 않음 — 같은 행·열) |
| 메모리 | LA2 `XC_MEMORY` 규칙 재사용 — 전 노드 단계가 비운 설계안은 지그도 같은 열을 `XC_MEMORY` 로(판정 1회), 문장 `S-MEM` 그대로 |
| 분해 예산 | (설계안, 원천 묶음) 쌍을 순서대로 `jig.max_factorizations` 까지만: ① 기준 설계안 × 묶음(하중 많은 순) ② 각 설계안의 자기 묶음(`self` — 설계안 순) ③ 나머지(설계안 순 · 하중 많은 순, 동률 = 묶음 번호). 넘친 쌍의 칸 = `XC_JIG_BUDGET` + 문장 `CUT_JIG_BUDGET`(수). 결정적 |
| 실패 격리 | 지그 출처의 예외·건너뜀은 분석도 전 노드 비교도 실패시키지 않는다(§5) |

---

## 10. 하위 호환

| 대상 | 규칙 |
|---|---|
| v0.25.3 분석 폴더(`xcompare.json` 만) | 읽기만. API 응답 그대로, 화면 = 출처 토글 없음 · v0.25.3 DOM, 힘 범례 단위 없음(§11.2) |
| 옛 분석(`xcompare.json` 없음) | LA2 §9 그대로 |
| 새 분석의 `xcompare.json`·`xcompare.npz` | 지그 출처를 켜든 끄든 **같은 입력이면 v0.25.3 과 같은 바이트**(`created_at`·`seconds` 제외). 예외 2가지뿐: 새 키 `inputs.force_unit`(N2) · 로마자 낱말로 끝나는 라벨 뒤 조사 글자(N1) — V-0254-21 이 차이가 이 둘뿐임을 확인 |
| `xcompare.sources = ["full"]` 인 분석 | 위 + `xcompare_*`·색인 파일 **없음** · `result.xcompare` 키 불변 · 보고서 = v0.25.3 바이트(위 예외 칸만) · 묶음 zip 목록 불변 |
| `analysis.json`·`mapped_loads.npz`·`envelope.csv`·`representatives.csv`·`opt/**`·`compare.json` | 바이트 불변(LA2 §9 목록 그대로) |
| 강성 스터디 산출물 | 바이트 불변(§3.1 — 꺼내기는 본문 이동만). `grid_map`·`jig_bc`·`source_load`·`evaluate`·`load_transfer` 수정 없음 |
| 라이브러리 항목 · 등록 · DB · 작업 종류 | 변경 없음. 쓰는 곳 = 분석 폴더뿐(Case·항목·SPDM·입력 폴더 읽기만 — V-0254-23) |
| API | 기존 요청·응답 형식 불변, 선택 쿼리 1 · 새 경로 1 · 결과 요약 새 키 2 |

---

## 11. 같이 넣는 작은 후속 2건

### 11.1 N1 — 조사: 로마자로 끝나는 라벨 (`narrate.final_sound`)

규칙 표는 자원 `lib_summary_messages.json` 새 구역 **`josa_latin`**(`letters`·`endings`·`words` — 코드 상수 `_LATIN_FINAL` 을 여기로 옮김). 끝 괄호 덧말·공백·기호를 건너뛴 뒤 **연속한 로마자 열(끝 토큰)** 로 판정, 위에서부터 첫 일치:

| 순서 | 조건 | 읽기 | 예 |
|---|---|---|---|
| 1 | 토큰(소문자)이 `words` 에 있음 | 표 값("" · "L" · "Y") | corner "" · edge "" · face "" · top "Y" · back "Y" |
| 2 | 길이 1 · 전부 대문자(약어) · 바로 앞 글자가 숫자 | 글자 이름(`letters` — l "L" · m "Y" · n "Y" · r "L", 그 밖 "") — **지금 규칙** | "S" → 에스(가) · "LED" → 디(가) · "v2r" → 알(이) |
| 3 | 그 밖(낱말로 읽음) | `endings` 긴 접미사 우선: `ng` "Y" · `m`·`me` "Y" · `n`·`ne` "Y" · `l`·`le` "L" · 그 밖 "" | "Corner" → 코너(**가**) · "Scene" → 씬(이) · "Panel" → 패널(이/**로**) · "Neo" → 네오(가) |

- 값 뜻은 지금과 같다: "L" = ㄹ 받침(으로/로 → 로) · "Y" = 그 밖 받침 · "" = 받침 없음.
- 숫자·한글로 끝나는 라벨은 **불변**(V-0253-44 그대로 통과 — v001 → 일, 146 → 육).
- 자원 검사(`check_rules`): `josa_latin` 세 표의 값 ∈ ("", "L", "Y"), 키 소문자 로마자.
- 씨앗 낱말(`words`): 낙하 유형 Corner · Edge · Face(자원 `DROP_*` 가 없을 때 그대로 나오는 값) + 방향 Top · Bottom · Front · Back · Rear · Left · Right. 더하기 = 자원만 고침.

### 11.2 N2 — 쌍 그림 하중 범례의 힘 단위

- 새 순수 함수 `narrate.force_unit(units_label, table) -> str | None`, 표 = 자원 새 구역 **`force_units`**: `mass_scales_kg`(대소문자 구분 — `Mg` 1e3 · `t`·`ton` 1e3 · `kg` 1 · `g` 1e-3 · `mg` 1e-6) · `time_scales_s`(`s` 1 · `ms` 1e-3 · `us`·`µs` 1e-6) · `scales_N`(`N` 1 · `kN` 1e3 · `MN` 1e6 · `mN` 1e-3 · `µN` 1e-6) · `scale_rtol`. 길이 = 기존 `length_units.scales_m`.
- 규칙: `units_label` 이 공백 3칸("질량 길이 시간")일 때만 — 각 칸 = 낱말 표 또는 숫자(SI 배율). 힘 배율 = 질량 × 길이 / 시간² → `scales_N` 에서 `scale_rtol` 안의 단위. 못 정하면 **None(단위 없이 숫자만 — 단위계 문자열을 쓰지 않는다)**.

| `units_label` | 힘 |
|---|---|
| `Mg mm s` | N |
| `kg mm ms` | kN |
| `g mm ms` | N |
| `kg m s` | N |
| `kg mm s` | mN |

- 저장: 모든 출처 문서 `inputs.force_unit`. 화면 `FigLegend kind="load" unit={doc.inputs.force_unit}`(리터럴 `"N"` 삭제 — lint 시험), 보고서 쌍 그림 범례 "F_n ({단위})"(단위 없으면 지금 글자).
- 옛 문서(키 없음) = 단위 없이 표시(전에는 "N" 고정 — 틀릴 수 있는 글자를 지움).

---

## 12. 시험 (V-0254-n)

**원칙**: 합성 자료만 쓰는 시험은 단위계·형식 결함을 놓쳤다(v0.25.3 Major 2). ★ 표 = **실제 파이프라인 산출물**(코어 `pipeline` 으로 지그 포함 Case 를 만들고 → `entry.build` 등록 → `analysis.run` → `cli.xcompare_stage`) 기반 필수. 합성 항목 꼴도 실제 꼴(단위계 "Mg mm s" · Case 폴더 구조)을 따른다.

### 12.1 코어 · 물리

| # | 내용 |
|---|---|
| 1 ★ | `self` 칸(지그 스프링): `jig.C_mix`·`jig.E` = 그 Case `jig_spring.json energy` 와 상대 1e-9, 응답 u(파트 Kabsch 제거) = `jig_spring.npz u_val` 과 MAC ≥ 1 − 1e-9 · 최대차 ≤ 1e-9·umax |
| 2 | `self`·기준 칸 `C` = E(자기), `rel_C` = 0. 다른 칸 `rel_C` = `jig_bc.score(C_mix_d, C_mix_0, E_0) − 1` 과 == (같은 함수) |
| 3 | 단조성: `topo` 설계안(두께 2배 판) → `rel_C < 0` → 판정 "유리"(esl_jig_case §3.8 정리) |
| 4 ★ | `topo` 칸 = 같은 입력의 강성 스터디(같은 메시 지그 · 출처 jig_spring) `per_esl C_js`·`umax_js_ev` 와 상대 1e-9 |
| 5 ★ | `cross` 칸 = 같은 입력의 강성 스터디 ④(격자 지그) `run/designs/<did>/jig_grid.json` 행 `C_mix`·`E`·`umax_ev` 와 상대 1e-9(같은 `run_group`) |
| 6 | 항등: 하중 항목 메시를 다른 `mesh_sha` 로 다시 저장(같은 좌표)해 `cross` 로 풀면 `self` 칸과 \|ΔC_mix\|/E ≤ 1e-2 · MAC ≥ 0.999(esl_jig_grid_map §4.1 허용) |
| 7 | 다른 메시(요소 크기 2배 · 구멍 고리 다른 분할): 강제 부여 0 · `jig_map.ref` 거짓 · `load_dF_rel`·`load_dM_rel` ≤ 1e-6 |
| 8 | 체결부 자리가 없는 설계안(구멍 메움): `n_force ≥ 1` → 경고 `JIG_GRID_TIE_FORCED`, 먼 강제 → `JIG_GRID_TIE_FAR` + 참고 칸 + `TRUST_JIG_MAP` + 가장 유리 판정이 `BEST_REF` |
| 9 | 지그 자료 없는 하중 1개(Case 에 `jig_spring.npz` 없음 · `status != ok` · `u_rel` 다름 3가지): 지그 행 비움 `XC_JIG_NO_SOURCE`, 전 노드 행 그대로, `S-SRCMISS` 수·이름 |
| 10 | 모든 하중 없음: 지그 문서 `skipped`, `effective = full`, 색인 문장 `SRC_FALLBACK` |
| 11 | 출처 일치 판정 4가지(same · partial · diff · na) + `ADD_SRC_ROWS`: 가짜 문서 쌍으로 참·거짓, 경계값(정확히 sig) 쪽 고정 |
| 12 | S-SRC 글자: 색인 `sentence.text` == `effective` 문서 안 S-SRC `text`. 전 노드 문서 문장에 S-SRC·S-SRCMISS 없음 |
| 13 | 문장 상한: 조건 전부 참인 지그 문서 → 8문장 + 한계, 순서 = 표 순서(S-SCOPE · S-MEM · S-SRC · S-SRCMISS · …) |
| 14 | 분해 예산: `max_factorizations` 2 · D 2 · G 2 → 순서 ①②대로 2쌍만, 나머지 `XC_JIG_BUDGET` + `CUT_JIG_BUDGET`, 두 번 실행 같은 목록 |
| 15 | 메모리: 전 노드가 `XC_MEMORY` 로 비운 설계안 → 지그 문서도 같은 열 `XC_MEMORY`, 분해 시도 0 |
| 16 | `jig_disp`: 설정에 넣으면 문서·토글 3칸·한계 `LIMIT_JIG_DISP`, 빼면 파일 없음. `sources` 에 `jig`·`bforce` = `CONFIG_INVALID` |
| 17 | 결정성: 같은 입력 두 번 = `xcompare_jig_spring.json`(`created_at`·`seconds` 제외)·npz·색인 바이트 같음 |
| 18 | 표 검사: `SOURCES` 모든 열·알려진 값 · `XPLAN.jig` 값 · `method`↔`METHODS.src` · `load`↔`source_load.accept` · 자원 문구 코드·자리 표시자 = 규칙 `slots`(LA2 V-0253-17 확장: `SRC_*`·`LIMIT_JIG_*`·`TRUST_JIG_MAP`·`BEST_REF`·`CUT_JIG_BUDGET`·`WARN_JIG_*`·`REASON_XC_JIG_*`) |
| 19 | 설정: 새 키 없는 yaml → 기본 채움 · `xcompare_thresholds` 에 새 키 없음 · `rank.jig`·`rank.jig_grid` 값이 `xcompare` 블록에 **없음** · `cli.xcompare_env` 키 집합 |
| 20 | import 그래프·이름 분기: `jig_grid` 가 §3.4 금지 모듈을 import 하지 않음 · `xcompare` 가 `esl.doe.stages` 를 import 하지 않음 · `xcompare.py`·`jig_grid.py` 본문에 출처 키 문자열 비교(`== "jig_spring"` 꼴) 0(표 정의 줄 제외 — 정적 검사) |

### 12.2 회귀 · 하위 호환

| # | 내용 |
|---|---|
| 21 | `xcompare.json`·`xcompare.npz`: `sources` 를 `["full"]` / 기본으로 각각 실행 → 두 결과 바이트 같음, v0.25.3 골든과 차이 = `inputs.force_unit` 키 + N1 조사 글자뿐(차이 목록을 시험이 열거) |
| 22 | 지그 단계 가짜 예외 → 분석 SUCCEEDED · `xcompare.json` 정상 · 지그 문서 `failed` · `effective = full` |
| 23 ★ | 쓰기 금지: 실행 전후 Case 폴더·항목 폴더 전체 파일 목록·mtime·sha256 같음(쓰는 곳 = 분석 폴더뿐) |
| 24 | 스터디 골든: `tests/doe` 지그 격자 골든·e2e·stages 전부 통과 + d3cc5d9f 코드로 뜬 `prep/jig_grid.json`·`g*.npz`·`run/designs/*/jig_grid.json`·`result.json`·`ranking.csv` 지문과 같음 |
| 25 | LA2 시험 V-0253-1~47 전부 통과(골든은 21번 예외 반영분만 갱신) |
| 26 | `report_analysis.write(xc, xc_sources=None)` = v0.25.3 골든(예외 칸만) · `xc_sources` 있음 = 문장 글자 == 파일, "다른 하중 출처" `<details>` 닫힘 |

### 12.3 N1 · N2

| # | 내용 |
|---|---|
| 27 | 조사: Corner 가/는/를/와/로 · Edge · Face · Scene 이 · Panel 로 · "S" 가 · "LED" 가 · "v2r" 이 · 끝 괄호 덧말 "Corner (v001)" → Corner 기준 · V-0253-44 표 전부 그대로 |
| 28 | `josa_latin` 자원 검사(값 집합 · 소문자 키) · 코드에 로마자 받침 표 리터럴 없음 |
| 29 | `force_unit`: §11.2 표 5행 + 숫자 칸("1e3 1e-3 1" → N) + 모름(2칸 · 표에 없는 낱말) → None |
| 30 ★ | 실제 파이프라인 항목(/BEGIN "Mg mm s") → `inputs.force_unit == "N"`, 단위계를 "kg mm ms" 로 바꾼 실제 덱 → "kN", 보고서 범례 글자 포함 |

### 12.4 백엔드 · 워커

| # | 내용 |
|---|---|
| 31 | `GET …/xcompare`: 쿼리 없음 = v0.25.3 응답과 같은 본문 · `source=jig_spring` 200 · `source=jig` 422 `XC_SOURCE_UNAVAILABLE` · 파일 없음 404 · 다른 프로젝트 403 |
| 32 | `GET …/xcompare/sources`: 새 분석 200(스키마) · v0.25.3 분석 404 `XC_NOT_AVAILABLE` |
| 33 | `fields?source=`: 출처별 다른 배열 · 그 출처에서 빈 칸 404 |
| 34 | `result.xcompare.source`·`sources` · `headline` = `effective` 출처 대표 문장(§17.3) · 색인 없는 분석 응답에 새 키 없음 |
| 35 ★ | 워커 실제 경로(코어 자식 실행)로 만든 응답 = 프런트 fixture(`make_fixture.py` 바이트 복사 — LA2 V-0253-30 방식) · env 키 집합 = `cli.xcompare_env()` |
| 36 | 묶음 zip 목록(새 파일 포함 · `["full"]` 분석은 불변) · 진행 문구 "출처 i/n" |

### 12.5 프런트 · e2e

| # | 내용 |
|---|---|
| 37 | 출처 토글: 색인 fixture → 2칸 · 처음 = `result.xcompare.source` · 누르면 요약·행렬·쌍 그림이 그 출처 문서로 · `status != ok` 칸 비활성 + 사유 |
| 38 | 색인 없는 fixture(v0.25.3) → 토글 없음 · DOM 스냅샷 = v0.25.3 |
| 39 | S-SRC 꼬리표: 전 노드 보기에서 색인 문장 1줄(목록 밖) · 지그 보기에서는 목록 안 1번만(중복 없음) |
| 40 | 참고 칸 꼬리표 · 지그 자료 없는 행 회색 + 사유 · 강성 토글 툴팁 출처별 |
| 41 | 힘 범례 단위 = `inputs.force_unit` · 키 없으면 단위 없음 · 소스에 `unit="N"` 리터럴 없음(lint) |
| 42 | `check:api` · 2560 × 1440 한 화면(토글 2개가 카드 머리 한 줄) · 새 버튼 0 |
| 43 ★ | e2e: 같은 모델 2버전(같은 크기 · 다른 메시 = cross) · 각 버전 Case 에 지그 스프링 결과 → 분석 → 화면 기본 = 지그 스프링, 토글 전환, 보고서 문장 = 파일 |

---

## 13. 구현 분할 (파일 소유 겹침 0)

| 묶음 | 모델 | 소유 파일 |
|---|---|---|
| **C1 코어** | opus | 새 `esl/doe/jig_grid.py` · `esl/doe/stages.py`(§3.1 의 `_jg_prep`·`_jg_shape`·`_jg_merge_map`·`_jg_U`·`_jg_force_fields`·`_jg_shift_fields`·`_jg_fmt` 를 호출로 바꾸는 줄만) · `esl/library/xcompare.py`·`narrate.py`·`cli.py`·`settings.py`·`report_analysis.py` · `resources/lib_summary_messages.json` · `config/library.example.yaml` · `tests/library/**`·`tests/doe/**`(V-1~30) |
| **B1 백엔드·워커** | sonnet | `backend/esl_platform/api/routers/library.py`·`services/library.py`·`services/bundle.py`·`schemas.py` · `worker/esl_worker/core_adapter.py`·`register.py`·`executor.py` · `backend/tests/**`·`worker/tests/**`(V-31~36) |
| **F1 프런트** | sonnet | `frontend/src/pages/library/AnalysisDetail.tsx` · `pages/library/xcompare/**` · `api/types.ts`·`endpoints.ts` · `mock/**` · `__tests__/**`·e2e(V-37~43) |

**접점(C1 이 첫 커밋에 껍데기로 고정 — B1·F1 은 그 커밋에서 시작)**:

1. 파일 이름 규칙 `xcompare_<키>.json/.npz` · 색인 스키마 `esl/xcompare_sources/1`(§6.1 키 전부, 예시 fixture 1벌 = 전 노드 + 지그 스프링 + 색인).
2. `xcompare.load(out_dir, source=None)` · `load_sources(out_dir)` · `fields(doc, arrays, cells, max_cells)`(불변) 시그니처.
3. 문서 새 키: `cells[].jig`·`jig_map` · `loads[].jig` · `inputs.force_unit`·`inputs.jig` · `source_compare` · `summary` 안 S-SRC·S-SRCMISS 문장 꼴.
4. `cli.xcompare_stage` 인수·반환 불변 + `cli.xcompare_env` 새 키(`jig`·`jig_grid`) · `settings.xcompare_sources` · `XCOMPARE_SRC_DEFAULTS`.
5. 오류·사유 코드: `XC_JIG_NO_SOURCE` · `XC_JIG_FAILED` · `XC_JIG_BUDGET`(+ 기존 `XC_SOURCE_UNAVAILABLE`·`XC_NOT_AVAILABLE`).

순서: C1 껍데기 커밋 → C1·B1·F1 병렬 → 통합(실제 코어 산출물로 fixture 교체) → Verifier(opus — V 전부 + 실제 파이프라인 2버전 수동 확인 + 스터디 골든).

---

## 14. 현장 확인표 (E-0254-n — 배포 뒤 `docs/e2e-checklist.md` 로)

| # | 확인 |
|---|---|
| 1 | 11-24 검증에 쓴 Case 의 항목으로 분석 → 지그 스프링 `self` 칸 변형 그림·umax 가 그 Case ④ 지그 스프링 결과와 같은가 |
| 2 | d030·d013 처럼 재낙하로 순서를 아는 두 버전 → 지그 스프링 요약의 유리한 설계안이 재낙하 순서와 같은가, 전 노드와 다르면 S-SRC 문장이 그 사실을 말하는가 |
| 3 | 같은 항목들의 강성 스터디(출처 지그 스프링) 순위·값과 행렬이 같은가 |
| 4 | 등록된 항목 중 지그 자료를 못 찾는 비율(옛 ESL · Case 삭제/재계산) — 높으면 R-1(등록 때 저장)을 올림 |
| 5 | 메시가 다른 버전 사이에서 강제 부여·참고 칸이 나오는 빈도와 옮긴 거리 — "참고" 꼬리표가 체감과 맞는가 |
| 6 | 22만 노드 · 설계안 2 · 하중 12 의 비교 단계 시간·메모리(추정 8~16 분) · `jig.max_factorizations` 12 가 적당한가 |
| 7 | 출처 토글 위치·이름이 헷갈리지 않는가, 기본이 지그 스프링인 것이 기대와 맞는가(Q-1) |
| 8 | 영문으로 끝나는 라벨 조사 · kg-mm-ms 모델의 힘 단위(kN) |
| 9 | v0.25.3 때 만든 분석을 열면 그때 화면 그대로인가 |

---

## 15. 결정 근거 (요약 — 전문 `docs/decisions.md` 2026-12-16 D-0.25.4-1~22)

1. Case 폴더 읽기 전용 — 이미 스터디·최적화가 쓰는 `source_load.find` 그대로. 항목 스키마·등록 흐름을 바꾸지 않고 지금 등록된 항목에도 된다.
2. 출처를 섞지 않는다 — 지그 지표(C_mix 기반)와 전 노드 지표(F·u)는 경계가 달라 한 열 집계(최악 하중)에 함께 넣을 수 없다. 자료 없는 하중은 지그 행을 비우고 전 노드에서 보게 한다.
3. 지표·풀이·격자·강제 부여 전부 기존 함수 — 스터디 지그 순위와 같은 값(시험 4·5 가 == 로 확인). 새 식 0.
4. 전 노드 문서는 이름·바이트 그대로, 지그는 새 파일 — v0.25.3 읽기 코드·옛 분석·골든이 그대로 산다.
5. 기본 = 지그 스프링 — 현장 결론과 스터디 기본 지표. 자료가 없으면 전 노드로 내려가고 그 사실을 문장으로.
6. 출처 불일치는 warn 문장 1개로 — 두 출처가 다른 설계안을 가리킬 때 사용자가 토글을 눌러 보지 않아도 알게.
7. 지그 변위는 기본 끔 — 분해가 다시 2배, umax 둔감·정보량 한계. 표 행과 설정으로 열어 둔다.
8. 격자 지그 어댑터를 stages 밖으로 — 두 번째 호출자가 생겼으므로 AGENTS.md 대로. 본문 이동만, 스터디 바이트 불변을 골든으로.
9. 분해 예산 — 설계안 × 원천 묶음으로 분해가 늘어 최악 40 분. 기준 열 → 낙하 그대로 → 나머지 순으로 쓰고 넘치면 비우고 알린다.

---

## 16. 사용자 확인 (가정대로 진행 — 답이 다르면 해당 절만 개정)

- **Q-1 기본 출처**: 화면·보고서·요약이 먼저 보여 주는 출처를 **지그 스프링**으로 가정(전 노드는 토글로). 전 노드를 기본으로 두고 지그를 토글로 보길 원하면 설정 `default_source` 한 줄(§6.2).
- **Q-2 지그 자료 없는 옛 항목**: 그 하중은 **지그 행렬에서 행을 비우고**(전 노드 행렬에서 봄) 문장으로 알린다고 가정. 비우지 않고 그 행만 전 노드 값으로 채워 한 행렬에 섞어 보길 원하면 §5·§4.3 개정(이 경우 "최악 하중 기준" 집계에 두 출처 값이 섞여 판정 문장이 달라진다).

그 밖은 가정으로 진행: 지그 변위 기본 끔(§1.2) · 분해 예산 12(§9.3) · 참고 칸이면 "가장 유리" 를 `BEST_REF` 로(§7) · 만들기 화면에 출처 선택 없음(§8.2).

## 17. 후속 · 구현 메모

- **R-1** 등록 때 지그 자료(`jig_spring.npz` 사본)를 항목에 저장 — Case 삭제·재계산 뒤에도 지그 비교가 되게. E-0254-4 결과로 판단.
- **R-2** 지그 변위 기본 켬 여부 — 현장에서 두 지그 방식의 순위 일치율을 본 뒤.
- **R-3** 메모리 추정 낙관·cgroup 한도(LA2 §15.3 보류분) — 지그 분해 포함해 E-0254-6 실측 뒤.
- **R-4** 격자 크기 수렴(`conv_mm`) 진단을 비교 화면에 — 스터디 d000 진단과 같은 값.

### 17.1 구현 사실 (C1 — 계약과 다르게·더한 점)

- `jig_grid.run_group(mesh_S, sup_idx, G, arrays, eids, *, raws, methods, cell_mm, placement, frame_A, frame_dst, load_fn, tie_dofs,
  jig_params, cfg, solver_cfg, omega=None, ev_mask=None, keep_u=False, values=None, marks_max=None)` — §3.1 보다 인수 `tie_dofs`·
  `cell_mm`·`raws` 가 더 있다. `values` = 목록 또는 "하중 전달 뒤 부르는 함수"(스터디 전달 캐시 순서 그대로 — 스터디 바이트 불변).
  `merge(results, cfg, srcs, *, keep_u=False, recon=None)` — d000 재현 `recon` 은 호출자(stages·xcompare)가 묶음마다 만들어 넘김.
  두 호출자(`esl/doe/stages.py`·`esl/library/xcompare.py`) 모두 키워드 인수로 부르고 워커·백엔드는 직접 부르지 않는다.
- 지그 출처 문서 `stats` 에 `n_budget_cut`(분해 예산으로 비운 (설계안, 묶음) 쌍 수)을 더함.
- 모든 하중에 지그 자료가 없으면 지그 문서 = `status: "skipped"`(`XC_JIG_NO_SOURCE`) · 배열 없음(npz 없음 — 색인 `npz: null`).
- 출처 일치 `same` 인데 두 출처 모두 "비슷"(유리한 설계안 없음) = 새 문구 **`SRC_AGREE_SAME`**(§6.3 표에 없던 경우 — "{a}와 {b} 출처 모두
  설계안끼리 차이가 작습니다").
- S-TRUST 문구 우선 = `TRUST_VERDICT` → `TRUST_JIG_MAP` → `TRUST_TRANSFER`. S-CUT 우선 = `CUT_LOADS` → `CUT_DESIGNS` →
  `CUT_JIG_BUDGET` → `SKIP_SIZE`.
- 하중 자료 없음 사유 코드 = `source_load.find` 사유 그대로(npz 없고 json 만 = `JIG_NO_DATA`, Case 없음 = `JIG_NOT_FOUND`, Case 진단
  code, sp_k 불일치 = `JIG_SPRING_MISMATCH`). 문구 = `REASON_JIG_NOT_FOUND` | `REASON_JIG_OTHER`.
- 보고서: 참고 칸 꼬리표·출처 꼬리표·다른 출처 접힘 CSS 는 색인이 있을 때만 덧붙인다(v0.25.3 바이트 유지). 보고서·워커가 쓰는
  `xc_sources` 묶음 = `cli.sources_view(out_dir)` 한 곳(워커 `core_adapter._xcompare_sources_for_report` 가 그대로 부름).
- 색인 `items[]` 는 코어가 모든 키를 채운다(`npz` 만 status ≠ ok 일 때 null) — 응답 스키마 `XcompareSourceItem`·`XcompareSourcesOut.default·
  effective` 도 그 꼴(null 불허)로 맞춤(`check:api`).

### 17.2 시험 보정

- **V-0254-4**(topo 칸 = 스터디 같은 메시 지그): 스터디는 자기 d000 맞춤 하중을 쓰므로(Case 지그 하중 아님) 값이 같을 수 없다 → 같은 호출
  (`jig_bc.factorize(sm_d, BC 노드 ID 이동)`·`respond`) 구조로만 확인. V-0254-1 이 그 함수 = Case 재현임을 실제 파이프라인으로 확인.
- **V-0254-5**(cross 칸 = 스터디 ④): 같은 배치를 주면 상대차 0.0. 라이브러리 기본 auto 배치(frame 판정)는 스터디 ④ 계획 배치(global)와
  달라 값이 다르다(PR #100 독립 검증에서 C 상대차 약 5e-3, 이 시험의 합성 판에서는 ≤ 3e-8) → 시험은 스터디 배치를 비교 배치로 준다.
- **V-0254-35**(★): 워커 자식 프로세스(`esl_worker.child.run_core` → `run_library_stage` → `cli.xcompare_stage`)로 make_fixture 세계를
  실제 항목 폴더에서 돌린 결과 = 코어 fixture = 프런트 목 바이트(`make_fixture.py --full --mock`). 차이는 `created_at`·`stats.seconds`·
  `inputs.cfg_sha256` 뿐(해시 = env 전체 — 워커 env 는 코어 기본 위에 params 를 덮으므로 스터디 키가 더 들어감, 값은 같은 기본).
- 통합 시험(2026-12-16, release/v0.25.4): core 2195 passed · 192 skipped(허용 실패 3 = `test_large_model_cad_share` ·
  `test_v0160_bytes_skip_policy[h8]`·`[h5open]`) · backend 1384 · worker 457 · 6 skipped · vitest 1082(86 파일) · `check:api` · `tsc` 통과.
  시간 의존 실패 0.

### 17.3 통합 결정 (D-0.25.4-23~29)

- **대표 문장**(`result.xcompare.headline`): 코어 `narrate.headline(sentences)` 한 곳 — `HEADLINE_IDS`(S-BEST → S-SAME → S-WORSE, 표
  순서) 중 첫 문장, 없으면 `HEADLINE_SKIP`(S-SCOPE · S-SRC · S-SRCMISS)을 뺀 첫 문장, 없으면 첫 문장. 지그 문서는 S-SRC 가 범위 문장
  바로 다음이라 v0.25.3 규칙(범위 다음 첫 문장)이면 대표 문장이 출처 비교 문장이 됐다. 출처 문장은 토글·색인 꼬리표가 따로 보여 준다.
  v0.25.3 문서와 다른 경우 = S-MEM 이 있을 때뿐(전에는 S-MEM, 이제 판정 문장). 워커 `register` 는 코어 함수를, 프런트 목은 같은 표를
  쓴다(목 시험이 `narrate.py` 표와 대조).
- **진행 문구**: 출처가 2개 이상이면 `cli._src_progress` 가 코어 진행 문구에 "출처 i/n · " 를 붙임(전 노드 = 1/n, 지그 = 2/n …) — 워커
  % = (i − 1 + j/D)/n. 출처 = `["full"]` 이면 v0.25.3 문구("설계안 j/D") 그대로.
- **워커 대체값**: `core_adapter.xcompare_defaults()` = `XCOMPARE_DEFAULTS` + `XCOMPARE_SRC_DEFAULTS`(코어 상수 읽기 — 리터럴 0). 작업
  params `xcompare_env.jig` 키 = `cli.XC_ENV_JIG_KEYS`, 전 노드 출처 키 = `xcompare.FULL_SOURCE`(백엔드도 코어에서 읽음).
- **이전 출처 파일 치우기**(워커가 건너뜀·실패 전체 문서를 쓸 때): 대상 = 그 분석 폴더(`<esl_root>/_analysis/<id>/`) **바로 안**의
  `xcompare_<키>.json|npz`(`xcompare_sources.json` 포함) 이름 꼴인 파일·링크 자신뿐 — 하위·위·형제 폴더, 폴더 항목, 링크 대상, 전 노드
  `xcompare.json/.npz` 는 건드리지 않는다(시험 고정).
- **첫 요청**: 화면은 `GET …/xcompare?source=<result.xcompare.source>`(색인 있을 때) — `source=full` = `xcompare.json` 과 같은 바이트,
  `source` 없음(옛 분석) = v0.25.3 요청·응답 그대로.
- **화면 높이**: V-0253-36 규칙 = 1~3단(요약 · 행렬 · 쌍 그림)이 2560 × 1440 한 화면, 접힘 3개(4단)는 아래 스크롤 허용. 실제 코어
  산출물 목으로 잰 값: 1~3단 아래 끝 1412 px ≤ 1440 · 페이지 1638 px(= v0.25.3 같은 자료 1638 px — 접힘 3개) · 1280 × 900 = 847 ≤ 900.
  F1 보고 1677 px 는 계약 예시 목의 경고 목록 1줄(1~3단 아래) 몫이라 규칙 안 → 바꾸지 않음. 경고가 많은 실제 분석에서도 목록은 1~3단
  아래에 붙는다.

### 17.4 실측 (C1 — §9.2 추정 대비)

3만 노드(A 30 351 · B 29 156) · 설계안 2 · 하중 12 · 원천 묶음 2, backend auto, 2코어: **전 노드 57.4 s**(분해 2 · 풀이 24 · RSS 최고
2.94 GB) / **지그 스프링 45.7 s**(분해 4 = D·G · 풀이 24 · RSS 최고 2.47 GB) → 비교 단계 합 **1.8배**(추정 2.5~3배보다 작음 — 지그 분해는
D·G = 4, 격자 준비가 추정보다 쌈). 메모리 최고 = 지그 ≤ 전 노드 → 최고 **2.94 GB**(전 노드 단계). 22만 노드는 E-0254-6
(`docs/manual/field_check_v0254.md`).
