# 계약: 라이브러리 종합분석 v2 — 자연어 요약 + 하중 × 설계안 비교(강성·변형) + 등가하중·변형 모드 비교 (LA2, v0.25.3)

- 상태: **초안**(2026-12-15). 가정 2개(§14 Q-1·Q-2)로 진행 가능. 이 문서가 원본.
- 기준: `release/v0.25.3` = main 062dfd7c(v0.25.2), 읽기만 감사. 아래 줄 번호는 062dfd7c 기준.
- 결정 기록: `docs/decisions.md` 2026-12-15 D-0.25.3-1~20. 충돌하면 이 계약이 우선.
- 앞 계약: `esl_p2_library.md` §3(종합분석)·§5(보고서)·§8(통계 뷰)·§12(덱 하중·버전 비교). 이 계약은 그 위에 **새 파일·새 키만** 더한다.

### 사용자 요청 (원문, 변경 금지 — 2026-12-15, 대상 = 라이브러리 종합분석으로 확인됨)

> "종합판정 개선 요청
> - 너무 쓰잘데기없는 숫자 분석이 많고 자연어적 표현이 없어 이해가 안됌.
> - 선택한 하중 및 설계안끼리 비교해서 강성 지표와 변형 지표를 비교해
> - 얻어진 등가하중와 변형모드에데해서도 비교해바."

---

## 0. 감사 (062dfd7c, 읽기만)

### 0.1 지금 구조

| 항목 | 지금 | 위치 |
|---|---|---|
| 분석 코어 | 항목 → 대상 메시 하중(같은 메시 = 원본 F_eq, 아니면 셀 최소노름 매핑) → 셀 포락 → SVD → k-medoids 대표 → 통계 뷰 → 덱 계획 | `esl/library/analysis.py:224 run` (포락 :328, SVD :337, 군집 :366, 통계 :430, 덱 :393·:486) |
| 산출 파일 | `analysis.json`·`mapped_loads.npz`·`envelope.csv`·`representatives.csv` | `analysis.py:522 save` |
| 보고서 | 타일 6~7 + 절 1 대상·필터·설정 / 2 씬 표 / 3 포락 맵 / 4 대표 케이스 / 5 통계 뷰 / 6 비드 최적화 설정 / 7 한계 | `esl/library/report_analysis.py:474 write` (타일 :493, 절 :507·:528·:577·:586·:620·:647·:678) |
| 절 머리 설명 | 고정 도움말(`EXPLAIN` :119) — **결과에 따라 바뀌는 문장은 0개** | `report_analysis.py:119~155` |
| 화면 | 접힘 "요약·설정"(Stat 6 + 대표 표 + 포락 미니맵) · 접힘 "파일" · 보고서 iframe | `frontend/src/pages/library/AnalysisDetail.tsx:155·:230·:263` |
| 요약 응답 | `AnalysisOut.result` = 워커 `_analysis_summary` | `worker/esl_worker/register.py:438`, `backend/.../schemas.py:1134` |
| 만들기 | 대상 항목 1개(선택) + 필터 또는 라이브러리에서 고른 `filters.entry_ids` | `AnalysisNew.tsx:39`, `services/library.py:612 create_analysis`, `LibraryList.tsx:295` |
| 버전 비교 | 같은 제품·같은 씬 키의 두 버전 ESL: cos · Σ\|f\| 비 · hotspot 이동 · ε_max 비 · 대표 재군집 → CONVERGED/ITERATE | `esl/library/compare.py:350 compare`(특징 :123 `_feature`), `compare.json`, 작업 `LIB_COMPARE` |
| 항목이 가진 자료 | 자기 메시(x0·conn·t·E·ν) · 전 노드 ESL `f` · 강체 제거 변위 `u_rel` · 3-2-1 지지 · 정규화 격자 요약 · `mesh_sha256`·`topo_sha256` · `deform_mode`(굽힘·뒤틀림·덴팅 자동 분류) | `esl/library/entry.py:35 RAW_KEYS`·:242, `esl/opt/modes.py:31 classify` |

### 0.2 확인된 문제 (원문 3줄과 맞대어)

1. **자연어 판정 0** — 보고서·화면 어디에도 "어느 하중이 불리한가·어느 설계안이 나은가" 문장이 없다. `EXPLAIN` 은 읽는 법이지 결과가 아니다.
2. **강성·변형 지표 0** — 종합분석은 하중만 본다. 컴플라이언스 C·최대 변위 umax·MAC 가 분석 결과에 없다(강성 스터디 `evaluate.py:36`·Case 검증 `val_metrics.py:125` 에만).
3. **설계안끼리 비교 없음** — 대상 메시 1개에 모든 하중을 옮길 뿐, 메시(모델 버전)가 다른 항목끼리 같은 하중으로 견주지 않는다. 버전 비교(§12.2)는 하중 패턴 수렴만 본다.
4. **이름 혼동** — 씬 표 "변형 모드" 열(`report_analysis.py:430·:552`)은 하중 패턴 **군집 번호**(C1…)이고, 실제 변형 모드(`deform_mode` 굽힘·뒤틀림·덴팅)는 종합분석에 안 나온다.
5. **숫자가 먼저** — 화면 첫 줄·보고서 첫 타일이 SVD 모드 수·셀 합력·subcase 수.

### 0.3 지금 사용자에게 보이는 숫자 지표 — 전부 (52개)

분류: **유지** = 요약 문장·비교 표의 근거로 계속 보임 / **접기** = 기본 접힌 "상세"로 / **삭제** = 새 화면·새 보고서에서 표시 안 함(파일에는 그대로 있음).

화면 `AnalysisDetail.tsx` (11)

| # | 지표 | 줄 | 설계 판단에 쓰나 | 분류 |
|---|---|---|---|---|
| A1 | 항목(씬) 수 | 161·183 | 범위 확인 | 유지(요약 문장) |
| A2 | 대표 케이스 수(+최악 수) | 161·184 | 덱 구성만 | 접기 |
| A3 | 최대 셀 합력 N | 162·186 | 아니오(크기만) | 접기 |
| A4 | 최대 셀 번호 (i, j) | 186 | 아니오 — 격자 번호로는 위치를 모름 | 삭제(위치 낱말로 대체) |
| A5 | SVD 모드 수 · 누적 에너지 % | 185 | 아니오 | 접기 |
| A6 | 최적화 하중 subcase 수 · 상한 · 제외 수 | 187~206 | 덱 만들 때만 | 접기 |
| A7 | 최적화 덱 subcase · 설계 요소 수 | 208 | 덱 만들 때만 | 접기 |
| A8 | 대표 표: 군집 크기 | 97 | 아니오 | 접기 |
| A9 | 대표 표: Σ\|F\| | 98 | 간접 | 접기 |
| A10 | 필터 항목 n개 | 171 | 범위 확인 | 접기 |
| A11 | 파일 크기 | 34 | 내려받기 | 유지(지금도 접힘) |

보고서 `report_analysis.py` (41)

| # | 지표 | 줄 | 설계 판단에 쓰나 | 분류 |
|---|---|---|---|---|
| B1 | 타일 항목 수 | 493 | 범위 | 유지(요약 문장) |
| B2 | 타일 SVD 모드 r | 493 | 아니오 | 접기 |
| B3 | 타일 대표 케이스 수 | 494 | 덱 | 접기 |
| B4 | 타일 덱 subcase | 495 | 덱 | 접기 |
| B5 | 타일 셀 포락 최대 \|F\| | 495 | 아니오 | 접기 |
| B6 | 타일 PASS 비율 | 496 | 하중 신뢰 | 유지(요약 문장) |
| B7 | 타일 매핑 보존 오차 최대 | 498 | 임계 넘을 때만 | 접기(넘으면 요약 경고) |
| B8 | §1 노드·요소 수 | 511 | 아니오 | 접기 |
| B9 | §1 정규화 크기 L_ξ × L_η | 512 | 아니오 | 접기 |
| B10 | §1 격자 nx × ny | 518 | 아니오 | 삭제 |
| B11 | §1 SVD 누적 에너지 설정 | 519 | 아니오 | 접기 |
| B12 | §1 대표 수 · 거리 | 520 | 덱 | 접기 |
| B13 | §1 시드 | 520 | 아니오 | 삭제 |
| B14 | §2 씬 표 # | 541 | 아니오 | 접기 |
| B15 | §2 인치 | 543 | 범위 | 접기 |
| B16 | §2 seq · scene 번호 | 545·548 | 씬 식별 | 접기 |
| B17 | §2 합력 Σ\|F\| | 549 | 간접(비로만 의미) | 접기 |
| B18 | §2 "변형 모드" C# (= 패턴 군집 번호) | 550 | 아니오, 이름 틀림 | 접기 + 이름 "패턴 묶음" |
| B19 | §2 배율 | 552 | 정규화 none 이면 전부 1 | 삭제(none) / 접기(그 밖) |
| B20 | §2 hotspot 오차 % | 554 | 하중 신뢰 | 접기 |
| B21 | §3 셀 포락 max\|F\| 지도 | 577 | 비드 후보 위치 | 접기 |
| B22 | §3 툴팁 방향 (ξ,η,n) | 573 | 아니오 | 삭제 |
| B23 | §3 툴팁 대상 노드 수 | 574 | 아니오 | 삭제 |
| B24 | §4 SVD 누적 에너지 곡선·막대 | 588 | 아니오 | 접기 |
| B25 | §4 최소 r 문장 | 590 | 아니오 | 접기 |
| B26 | §4 클러스터 크기 | 599 | 아니오 | 접기 |
| B27 | §4 평균 거리(k-medoids) | 600 | 아니오 | 삭제 |
| B28 | §4 케이스 카드 Σ\|F\| | 613 | 간접 | 접기 |
| B29 | §4 셀 F_loc 3성분 툴팁 | 608 | 아니오 | 삭제 |
| B30 | §5 유형별 Σ\|F\| 분포 | 621 | 간접 | 접기 |
| B31 | §5 인치별 Σ\|F\| 분포 | 621 | 간접 | 접기 |
| B32 | §5 SVD 계수 산점 | 629 | 아니오 | 접기 |
| B33 | §5 검증 오차 분포 % | 633 | 하중 신뢰 | 접기 |
| B34 | §5 유형별 셀 포락 | 639 | 간접 | 접기 |
| B35 | §6 subcase 수 / 씬 수 | 454 | 덱 | 접기 |
| B36 | §6 제외 씬 수 | 456 | 덱 | 접기 |
| B37 | §6 비드 MW · ANG · BH | 655 | 덱 | 접기 |
| B38 | §6 설계 / 비설계 요소 수 | 657 | 덱 | 접기 |
| B39 | §6 subcase FORCE 수 | 663 | 아니오 | 삭제 |
| B40 | §6 기준값 POS | 663 | 덱 | 접기 |
| B41 | 매핑 문장: 보존 오차 · 병합 그룹 · 평형 보정량 | 674 | 임계 넘을 때만 | 접기 |

**합계 52 → 유지 4 · 접기 39 · 삭제 9.** 새로 생기는 숫자는 §4~§5 의 비교 지표뿐이고(칸당 % 1개), 문장에 들어가는 숫자는 문장당 2개 이하(§6.3).

---

## 1. 범위 · 비범위 · 용어

### 1.1 범위

- **A 자연어 요약** — 분석 맨 위에 규칙 기반 한국어 문장(§6). 화면·보고서 같은 문장.
- **B 하중 × 설계안 비교** — 강성 지표 C · 변형 지표 umax 행렬, 기준 대비 %, 더 나은 쪽, 순위 바뀜(§4).
- **C 등가하중 · 변형 모드 비교** — 하중끼리·설계안끼리 하중 패턴(cos · 크기 비 · 하중 중심)과 변형 모드(MAC · 굽힘/뒤틀림/덴팅 비율), 나란한 그림, 문장(§5).
- **D 재배치** — 지금 숫자(§0.3)는 기본 접힌 "상세"로. 대표 케이스(SVD·k-medoids)는 C 의 보조(패턴 묶음 꼬리표 + 하중이 많을 때 고르는 규칙).

### 1.2 비범위

- 버전 비교(`LIB_COMPARE`·`compare.json`·그 화면·보고서) — 계산·표시 불변. cos 특징 함수만 공용 모듈로 옮김(결과 바이트 불변, V-0253-21).
- 라이브러리에 없는 메시·STEP 을 설계안으로 넣기 — 강성 스터디 ④ 형상 직접 비교의 몫(Q-2).
- 지그·경계력·내력 출처로 행렬 계산 — 계획 표에 행만 두고 v0.25.3 은 `full`(전 노드 ESL)만 켬(§3.2, Q-1).
- 변위 고정 강성비(lin/ritz ρ), 변형률·응력 지표, 3D 뷰, LLM 문장 생성, 덱·비드 최적화 변경.
- 옛 분석 다시 만들기(저장된 `report.html`·`analysis.json` 은 건드리지 않음).

### 1.3 용어

| 말 | 뜻 (이 계약에서 고정) |
|---|---|
| **하중** | 분석에 들어간 라이브러리 항목 1개의 등가하중 = 그 항목 raw `f`(전 노드 ESL F_eq, 자기평형) + 3-2-1 지지. 낙하 씬 1개에 해당. 표시 이름 = 제품 · 버전 · 유형 orient · Scene 번호. |
| **설계안** | 분석 항목들이 가진 **서로 다른 메시** 1개씩(`mesh_sha256` 로 구분) — 사실상 모델 버전. 대상 항목이 있으면 그 메시도 설계안. 물성·두께는 그 메시를 가진 항목의 raw 값. 표시 이름 = 제품 · 버전(같은 이름이 둘이면 뒤에 메시 해시 앞 6자). |
| **기준 설계안** | 비교 % 의 분모. 요청 `options.base_design`(항목 ID) → 없으면 대상 항목의 메시 → 없으면 버전 자연 정렬(`compare.sort_versions`) 첫째. |
| **강성 지표** | 컴플라이언스 C = Σ F·u (병진) — 강성 스터디 `evaluate.evaluate` 의 `C` 그대로. **작을수록 강함.** |
| **변형 지표** | 평가 영역 최대 변위 umax = max_{평가 영역} ‖u‖ — 강성 스터디 `umax_ev`(`evaluate.umax_in`) 그대로, 평가 영역 = 스터디 설정 `rank.eval_region`. **작을수록 좋음.** |
| **변형 모드** | 한 칸(하중 k, 설계안 d)의 정적 변위 형상. 비교 값 = MAC(`esl.mech.bforce.mac`, v0.24.5 검증과 같은 식), 성분 = 굽힘·뒤틀림·덴팅 에너지 비율(`esl.opt.modes.classify`). |
| **하중 패턴** | 정규화 격자 셀 합력·합모멘트 특징(단위 노름) — 버전 비교·SVD 와 같은 특징. 비교 값 = cos. |
| **낙하 그대로** | 하중 k 를 자기 설계안에 준 칸(전달 없음). 같은 씬 키의 낙하 결과가 설계안마다 있으면 그 칸끼리 비교 = 실제 낙하 결과 비교. |
| **같은 하중 비교** | 하중 k 하나를 모든 설계안에 준 행 — 강성 스터디와 같은 질문("같은 하중이면 어느 쪽이 덜 휘나"). |

---

## 2. 사용자 의도 해석 (최소 해석 + 근거)

| 원문 | 해석 | 근거 |
|---|---|---|
| "쓰잘데기없는 숫자 … 자연어적 표현이 없어" | 맨 위 문장 요약 + §0.3 숫자를 접음(지우지 않음) | 숫자는 덱·검증 근거로 여전히 필요 — 기본 화면에서만 내림 (D-0.25.3-2) |
| "선택한 하중 및 설계안" | 하중 = 분석에 넣은 항목(라이브러리에서 고른 `entry_ids` 또는 필터), 설계안 = 그 항목들의 메시 | 라이브러리 항목 = (모델 버전, 씬) 한 쌍뿐이고 지금 고르는 단위가 항목 (D-0.25.3-3) |
| "강성 지표와 변형 지표" | C · umax(평가 영역) — 강성 스터디와 같은 정의·같은 함수 | 2026-11-18 결정 "주 지표 컴플라이언스, 보조 평가 영역 최대 변위" (D-0.25.3-4) |
| "끼리 비교" | 하중 × 설계안 행렬 — 설계안마다 정적 풀이 | 설계안이 다르면 저장된 `u_rel` 로는 같은 하중 비교가 안 됨 (D-0.25.3-5) |
| "얻어진 등가하중와 변형모드에 대해서도 비교" | 하중끼리·설계안끼리 하중 패턴과 변형 형상 비교(그림 + 문장) | "얻어진" = 이미 라이브러리에 있는 ESL 과 그 변형 (D-0.25.3-8) |

---

## 3. 공용 모듈 · 계획 표 · 독립성 (AGENTS.md D-0.20.0-CODE)

### 3.1 계산 → 모듈 (새로 만드는 계산식 0 — 전부 기존 함수 호출)

| 계산 | 쓰는 함수(기존) | 비고 |
|---|---|---|
| 정적 풀이 · C · umax · umax_ev | `esl.doe.evaluate.evaluate(mesh, supports, loads, solver_cfg, reaction_warn=, keep_u=, eval_nodes=)` (`evaluate.py:36`) | 설계안당 분해 1회 · 하중 전부 다중 풀이. 강성 스터디 d000 과 같은 입력이면 같은 값(V-0253-1) |
| 평가 영역 노드 | `esl.doe.eval_region.eval_mask` (`eval_region.py:28`) | 스터디 설정 값 그대로 받음(§8.1) |
| 다른 메시로 하중 전달 | `esl.doe.load_transfer.run_transfer_plan` (`load_transfer.py:661`), 방법 = 스터디 `load_transfer` 설정 | 원본 메시 × 대상 메시마다 W 1회(cache 인수) |
| 지지 이전 | `esl.doe.compare_lt.transfer_supports` (`compare_lt.py:66`) | ④ 와 같은 규칙 |
| 변위를 기준 설계안 노드로 | `esl.doe.load_transfer.build_disp` (:371) + `stiffness_metric.apply_disp` (:94) | MAC 용 보간만(에너지 계산에 쓰지 않음 — esl_stiffness_metric.md §2.1 의 왜곡은 에너지에만 해당) |
| 강체 제거 | `esl.doe.stiffness_metric.remove_rigid` (:73) | MAC·모드 비율·그림 앞에 한 번(3-2-1 위치에 따른 강체 성분 제거) |
| MAC | `esl.mech.bforce.mac` (`bforce.py:207`) | 식 복제 금지 |
| 변형 모드 성분 | `esl.opt.modes.classify` (`modes.py:31`), 기준값 = `opt_run.mode` | 굽힘·뒤틀림·잔차(덴팅) 비율 |
| umax 위치 | `esl.mech.cfield.umax_pin` (`cfield.py:77`) | 위치 낱말(§6.2)로 |
| 하중 패턴 특징 · cos | **새 공용 `esl/library/pattern.py`** 의 `feature` — `compare._feature`(:123) 본문을 옮기고 `compare.py`·`analysis.py` 가 이것을 부름 | 지금 같은 식이 두 곳(`analysis.py:308`, `compare.py:123`) — 한 곳으로. 결과 바이트 불변 |
| 하중 중심 · 집중도 | 새 `pattern.load_center`·`pattern.concentration` | 유일한 새 식(§5.1) |
| 하중 많을 때 고르기 · 패턴 묶음 | `analysis.run` 결과의 `load_cases`·`clusters` | 재계산 없음 |

새 모듈 3개 + 자원 1개:

- `esl/library/pattern.py` — 순수(numpy·`esl.library.normalize` 만). 특징·cos·하중 중심·집중도·위치 낱말 구역.
- `esl/library/xcompare.py` — 행렬·쌍 비교 실행기. 파일 IO·설정 해석 없음(값은 인수). `XPLAN` 표(§3.2)만 읽고 관계 이름으로 분기하지 않음.
- `esl/library/narrate.py` — 순수. 규칙 표 `RULES`(§6.1) + `build(doc, messages, cfg) -> sentences`. numpy·표준 라이브러리만.
- `resources/lib_summary_messages.json` — 문구 원본(§6.4). 읽기 = `esl.io.messages.messages(path)`(기존 함수, 경로 인수만).

독립성: `pattern`·`narrate` 는 `esl.doe`·`esl.pipeline`·`esl_platform`·`esl_worker` 를 import 하지 않는다. `xcompare` 는 위 표의 함수만 import 하고 `esl.doe.stages` 는 import 하지 않는다(V-0253-20).

### 3.2 계획 표 `xcompare.XPLAN` (선언형 — 모든 칸 채움, 빈 칸 = `CONFIG_INVALID`)

행 = 하중 항목의 메시와 설계안 메시의 관계(판정 순서대로 첫 일치). 열만 읽어 공용 함수를 고른다.

| 관계 | 판정 | load(하중) | sup(지지) | disp(기준 노드로) | 칸 종류 |
|---|---|---|---|---|---|
| `self` | `mesh_sha256` 같음 | `raw` — 항목 `f` 그대로 | `entry` — 항목 3-2-1 | `I` | 낙하 그대로 |
| `topo` | `topo_sha256` 같음(좌표만 다름 — 모핑 설계안) | `node` — 같은 노드 ID 에 같은 힘(스터디 `case_once` 의 `reuse once` 와 같은 뜻) | `node` — 같은 노드 ID | `I` | 같은 하중 |
| `cross` | 크기 비 \|L_d/L_src − 1\| ≤ `xcompare.size_tol`(ξ·η 둘 다) | `work` — `run_transfer_plan`(배치 = 스터디 ②③ 의 `auto` 판정) | `xfer` — `transfer_supports` | `interp` — `build_disp` | 같은 하중 |
| `size` | 그 밖(인치가 다른 모델 등) | `none` | `none` | `none` | 비움 + 사유 `XC_SIZE_MISMATCH` |

하중 출처 표 `xcompare.SOURCES`(열 `state`): `full` = `on`. `jig`·`jig_disp`·`jig_spring`·`bforce`·`fint` = `later`(행만 — 키 집합은 `esl.view3d_src.KEYS` 와 같아야 함, `check_plan`). v0.25.3 요청에 `full` 아닌 값 = 422 `XC_SOURCE_UNAVAILABLE`.

`cross` 의 배치 판정 함수가 `stages.py` 안에만 있으면 C1 이 순수 함수로 꺼내 양쪽이 부른다 — 스터디 산출물 바이트 불변을 기존 골든으로 확인하고 §15 에 적는다.

### 3.3 하중 · 설계안 고르기

- 설계안 = 분석 항목(+ 대상 항목)의 `mesh_sha256` 서로 다른 것, 버전 자연 정렬. `xcompare.max_designs`(4) 초과 = 기준 설계안 + 항목 수 많은 순으로 자르고 문장 `S-CUT`.
- 하중 = 분석 항목 전부. `xcompare.max_loads`(12) 초과 = `analysis.run` 의 `load_cases`(대표 → 최악 순) 다음 Σ\|f\| 큰 순으로 채우고 문장 `S-CUT`. 고르기는 결정적(같은 입력 = 같은 목록).
- 설계안이 1개면 행렬은 1열(하중끼리만 비교) — B 의 설계안 문장은 내지 않고 C·A 는 그대로.

---

## 4. B — 하중 × 설계안 비교

### 4.1 행렬 (칸 = 하중 k × 설계안 d)

칸마다: `C`, `umax`(= `umax_ev`), `umax_at`(정규화 좌표 ξ,η + 구역), `mode`{bend, twist, dent 비율 · 이름}, `rel_C` = C/C(k, 기준) − 1, `rel_u` 같은 식, `kind`(낙하 그대로 | 같은 하중), `relation`, `transfer`{far_frac, dF_rel, dM_rel}(전달한 칸만), `reaction_rel`.

행(하중)마다: 설계안 순위(C 오름차순, 동률 = 차이 < `sig_pct`), `best`(C 최소 설계안), `best_u`(umax 최소).
열(설계안)마다: `worst_load`(C 최대 — `evaluate.worst` 와 같은 규칙), `worst_load_u`, `C_worst`·`umax_worst`, 기준 대비 `rel_C_worst`·`rel_u_worst`.

### 4.2 판정 (값 → 낱말, 임계는 설정 §8.1)

| 판정 | 조건 |
|---|---|
| 비슷 | \|rel\| < `sig_pct`(5 %) |
| 유리 / 불리 | rel ≤ −sig_pct / rel ≥ +sig_pct |
| 가장 유리한 설계안 | `C_worst` 최소(최악 하중 기준 — 덱 목적 minmax 와 같은 눈) · 2위와 차이 < sig_pct 면 "비슷" |
| 순위 바뀜 | 서로 다른 두 하중의 `best` 가 다르고, 두 하중 모두에서 1·2위 차이 ≥ sig_pct |
| C·umax 엇갈림 | 같은 칸에서 rel_C ≤ −sig_pct 인데 rel_u ≥ +sig_pct(또는 반대). **열(최악 하중 기준)에도 같은 규칙**: rel_C_worst ≤ −sig 인데 rel_u_worst ≥ +sig(또는 반대)인 설계안은 "가장 유리"·"불리" 판정 대상에서 빼고 엇갈림 한 문장으로만(§15.3) |
| 가장 불리한 하중 | 기준 설계안 열에서 umax 최대(문장에 C 최대 하중이 다르면 함께) |

### 4.3 낙하 그대로 비교 (같은 씬 키, 설계안 ≥ 2)

씬 키 = `compare.SCENE_KEYS`(:47). 같은 키의 항목이 두 설계안 이상에 있으면 그 `self` 칸끼리 umax·C 비 — **실제 낙하 변형끼리의 비교**(전달·같은 하중 가정 없음). 문장 `S-OWN` — 순서는 §6.1 표대로 **설계안 유불리 문장(S-BEST · S-SAME · S-WORSE) 바로 다음**(같은 하중 비교의 판정 뒤에 실제 낙하 근거를 붙임 — 구현·시험 V-0253-16 과 같음, §15.3 정정. D-0.25.3-7 의 "먼저" = 근거로서의 우선이지 문장 순서가 아님). 씬이 여럿이면 |rel_u| 최대 씬 1개를 말하되, **같은 두 설계안의 다른 씬이 반대 방향(±sig 넘음)이면 숨기지 않고** `OWN_MIXED` 한 문장(가장 작아진 씬 · 가장 커진 씬)으로 말한다.

---

## 5. C — 등가하중 · 변형 모드 비교

### 5.1 하중끼리 (쌍 i, j — 기준 설계안 위에서)

| 지표 | 정의 | 출처 |
|---|---|---|
| `cos` | 기준 설계안 격자 위 셀 특징(단위 노름) 내적 | `pattern.feature`(= SVD·버전 비교와 같은 특징) |
| `force_ratio` | Σ\|f\|_j / Σ\|f\|_i — 자기평형 하중은 합력·합모멘트 벡터가 ≈ 0 이라 "합력 비" = 절점력 크기 합의 비 | `compare.py` §12.3 과 같은 정의 |
| `center_i`·`center_j`·`shift` | 하중 중심 (ξ,η) = Σ_c ‖F_c‖·중심_c / Σ_c ‖F_c‖ (셀 c), shift = 두 중심 차 | 새 `pattern.load_center` |
| `conc_i`·`conc_j` | 집중도 = ‖F_c‖ 큰 셀 상위 `conc_cell_frac`(0.1) 의 합 / 전체 합 | 새 `pattern.concentration` |
| `mac` | 두 하중의 기준 설계안 변위(강체 제거) MAC | `bforce.mac` |
| `mode_i`·`mode_j` | 굽힘·뒤틀림·덴팅 비율 | `modes.classify` |
| `cluster_same` | 같은 패턴 묶음인가 | `analysis` clusters |
| `same_scene` | 씬 키가 같은가(설계안만 다른 낙하) | `compare.scene_key` |

기준 설계안에 올릴 수 없는 하중(`size`)은 항목 자기 격자 특징으로 cos·중심·집중도만(`mac` null, 문장에 "변형 비교 제외").

### 5.2 설계안끼리 (쌍 a, b — 하중 k 마다)

같은 하중이므로 하중 패턴은 같다(전달한 칸은 `transfer` 진단만). 지표 = `mac`(b 의 변위를 `disp` 열 규칙으로 a 노드에 옮겨 비교), `mode` 비율 변화, `umax_at` 이동 거리(정규화 좌표), C·umax 비(행렬 값).

### 5.3 판정

| 판정 | 조건 |
|---|---|
| 하중 패턴 같음 / 비슷 / 다름 | cos ≥ `convergence.cos_min`(0.95, 기존 키 재사용) / ≥ `cos_diff`(0.8) / 그 밖 |
| 변형 모드 같음 / 비슷 / 다름 | MAC ≥ `mac_same`(0.9) / ≥ `mac_diff`(0.7) / 그 밖 |
| 더 집중 | conc 차 ≥ `conc_delta_min`(0.1) |
| 위치 이동 | ‖shift‖ ≥ `center_shift_min`(0.05) → 방향 낱말(§6.2) |
| 성분 증가 | 굽힘·뒤틀림·덴팅 비율 차 ≥ `mode_delta_min`(0.1) |

### 5.4 그림 (화면·보고서 같은 자료)

칸마다 정규화 격자(nx × ny) 2장: **하중** = 셀 법선 성분 F_n(발산 — + 빨강 · − 파랑) + 면내 화살표(지금 대표 케이스 카드와 같은 그림, `report_analysis.heatmap`), **변형** = 강체 제거 변위의 셀 평균 크기 ‖u‖(순차 — 높음 = 빨강) + umax 핀. 쌍 비교 = 두 칸을 나란히(하중 A | 하중 B, 그 아래 변형 A | 변형 B), **같은 색 범위**. 색 = `resources/colormaps.json` 역할 `seq`·`div`(파이썬 `esl/io/colormaps.py`, TS `lib/colormap.ts`) — 정점 리터럴 금지.

### 5.5 대표 케이스(SVD·k-medoids) 재배치

- 하중 행에 꼬리표 "패턴 묶음 C1"(옛 "변형 모드" 이름은 새 화면·새 보고서에서 안 씀).
- 문장 `S-GROUP` 1개("하중 패턴은 k 묶음").
- 누적 에너지·산점·군집 표는 "상세"(접힘).

---

## 6. A — 자연어 요약

LLM 없음. **지표 → 판정(§4.2·§5.3) → 규칙 표 → 문구 자원** 순서로만 만든다. 코드에 한국어 문장을 적지 않는다.

### 6.1 규칙 표 `narrate.RULES` (위에서 아래 = 우선순위, 문장 수 상한 `max_sentences` 8)

| ID | 낼 조건 | 수준 | 문구 코드 | 채우는 값 |
|---|---|---|---|---|
| S-SCOPE | 항상 | info | `SCOPE` / `SCOPE_1D`(설계안 1개) | 하중 수 · 설계안 수 · 기준 이름 |
| S-MEM | 메모리로 비운 설계안(칸 `XC_MEMORY`)이 있음(§15.3) | warn | `SKIP_MEMORY` | 설계안 수 · 이름 |
| S-BEST | 설계안 ≥ 2, 가장 유리한 설계안이 기준과 다르고 차이 ≥ sig, **그 설계안 열이 엇갈림 아님** | good | `BEST` | 설계안 · rel_C_worst % · rel_u_worst % · 최악 하중 |
| S-SAME | 설계안 ≥ 2, 모든 설계안 \|rel_C_worst\|·\|rel_u_worst\| < sig | info | `DESIGN_SAME` | sig % |
| S-WORSE | 기준보다 불리한 설계안이 있음(**열 엇갈림 설계안 제외**) | warn | `WORSE` | 설계안 · % · 하중 |
| S-OWN | §4.3 짝이 있음(가장 차이 큰 씬 1개, 같은 쌍 반대 방향 씬이 있으면 엇갈림) | good/warn/info | `OWN_BETTER` / `OWN_WORSE` / `OWN_SAME` / `OWN_MIXED`(warn) | 씬 · 두 설계안 · umax 비 % |
| S-FLIP | 순위 바뀜 | warn | `RANK_FLIP` | 하중 A·유리 설계안 · 하중 B·유리 설계안 |
| S-SPLIT | C·umax 엇갈림 — 열(최악 하중 기준) 먼저, 없으면 칸 | warn | `C_U_SPLIT_WORST`(열) / `C_U_SPLIT`(칸) | 설계안 · 하중 · rel_C % · rel_u % · (칸) umax 구역 |
| S-WLOAD | 항상 | info | `WORST_LOAD` / `WORST_LOAD_TIE`(2위와 < sig) | 하중 · umax(단위) · 구역 · 모드 이름 |
| S-PAIR | 하중 ≥ 2 — cos 최소 쌍 1개(+ cos ≥ 같음 기준인 쌍이 있으면 그 수) | info | `PAIR_{패턴}_{모드}`(3 × 3 = 9 문구) · MAC 없음 = `PAIR_{패턴}_none` + 뺀 까닭 `PAIR_WHY_{기준 칸 skipped 코드}`(크기 다름·메모리, 그 밖 `PAIR_WHY_OTHER`) + 덧붙임 `ADD_CONC`·`ADD_SHIFT`·`ADD_MODE` | 두 하중 · cos · MAC · 방향 낱말 · 늘어난 성분 |
| S-DMODE | 설계안 ≥ 2 — 최악 하중에서 설계안 간 MAC < `mac_same` | warn | `DESIGN_MODE_CHANGED` | 두 설계안 · MAC · 늘어난 성분 · umax 이동 구역 |
| S-GROUP | 하중 ≥ 3 | info | `GROUPS` | 묶음 수 · 가장 큰 묶음의 씬 유형 |
| S-TRUST | 조건부 PASS·확정 FAIL 하중, 전달 진단 경고(far_frac·반력), 매핑 보존 오차 임계 초과 | warn | `TRUST_VERDICT` / `TRUST_TRANSFER` | 하중 수 · 이름 |
| S-CUT | §3.3 자름, `size` 로 빠진 칸 | info | `CUT_LOADS` / `CUT_DESIGNS` / `SKIP_SIZE` | 수 |
| S-LIMIT | 항상(맨 끝, 상한에 안 셈) | muted | `LIMIT_FULL` | — |

규칙 행 열(전부 채움): `id` · `when`(판정 함수 이름 — `narrate` 안 순수 함수) · `level` · `code` · `slots` · `refs`(근거 칸·쌍 — 화면에서 문장을 누르면 그 칸·쌍으로). 같은 판정이 여러 개면 차이가 가장 큰 1개만.

### 6.2 낱말 표 (자원 파일에 — 코드에는 키만)

- 방향·구역: 정규화 좌표 3 × 3(ξ 좌·가운데·우 × η 아래·가운데·위, 경계 1/3·2/3) → `ZONE_*` 9개("오른쪽 아래" …). 보는 방향은 ξ = 가로, η = 세로, 후면 바깥에서 본 그림(§1 축 규약) — 그림 축과 같은 말.
- 변형 모드 이름: `esl.opt.modes.LABEL_KO`(기존) — 굽힘·뒤틀림·덴팅. 사용자 용어 주의: 원문의 "덴팅"은 전체가 휘청거리는 변형을 뜻하므로 `dent`(국부 잔차) 문구는 "국부 변형" 으로 적는다(자원 `MODE_dent`).
- 판정 낱말: 같음·비슷·다름, 유리·불리·비슷.

### 6.3 숫자 규칙

- 문장당 숫자 ≤ 2개(%·cos·MAC·mm 중). % 는 정수(절대값 < 1 = "1 % 미만"), cos·MAC 소수 2자리, 길이 유효 3자리 + **길이 단위**(`inputs.length_unit` = 모델 단위계 `units_label`(rad /BEGIN "질량 길이 시간", 예 "Mg mm s")에서 길이만 — `narrate.length_unit`, 표 = 자원 `lib_summary_messages.json` 의 `length_units`(낱말·m 배율). 공백 3칸이면 가운데 칸, 아니면 표에 있는 길이 낱말 1개. 모르면 단위 없이 숫자만 — 단위계 문자열을 길이 단위로 쓰지 않는다). 화면 범례·보고서 umax 표도 같은 `length_unit`(§15.3 정정 — 전에는 `units_label` 그대로라 "1.20 Mg mm s").
- 증감은 낱말로("12 % 작다") — 부호 숫자 금지. C 는 "컴플라이언스(작을수록 강함)" 를 첫 문장에서 한 번만 풀어 씀.
- 문장에 항목 ID·셀 번호·SVD·k-medoids 낱말 금지(자원 시험 V-0253-17).

### 6.4 문구 자원 `resources/lib_summary_messages.json`

`{"version": 1, "messages": {코드: 문구 틀}, "length_units": {names, scales_m, scale_rtol}}` — `doe_messages.json` 과 같은 형식·같은 읽기 함수(표는 `esl.io.messages.section`). 자리 표시자 `{이름}`, **조사 꼴 `{이름:이/가}`**(`이/가`·`은/는`·`을/를`·`와/과`·`으로/로` — 값의 끝소리로 고름: `narrate.josa`, 영숫자는 읽는 소리 — v001 → "이", v002 → "가", 끝 괄호 덧말은 건너뜀), **괄호 덧말 꼴 `{이름:paren}`**(`PAREN` "({x})", 값에 괄호가 있으면 `PAREN_ALT` " ‘{x}’" — 이중 괄호 방지). 위치 낱말 + 조사는 붙여 쓴다("왼쪽 아래에서"). 그 밖의 꼴 = `CONFIG_INVALID`(`check_rules`). 아래 예는 뜻 고정용(확정 문구 = 자원):

- `SCOPE`: "하중 {n_loads}개(낙하 씬)를 설계안 {n_designs}개에 똑같이 주고 비교했습니다. 기준은 {base} 입니다."
- `BEST`: "{design} 이 가장 유리합니다 — 가장 불리한 하중({load})에서도 기준보다 최대 변위가 {pct_u} % 작고 컴플라이언스(작을수록 강함)가 {pct_c} % 낮습니다."
- `RANK_FLIP`: "하중에 따라 순위가 바뀝니다 — {load_a} 에서는 {design_a}, {load_b} 에서는 {design_b} 가 유리합니다."
- `PAIR_similar_similar` + `ADD_CONC` + `ADD_MODE`: "{a} 와 {b} 는 하중 패턴이 비슷하지만(cos {cos}) {b} 가 {zone} 에 더 집중됩니다. 변형 모드도 비슷하고(MAC {mac}) {mode} 성분이 늘어납니다."
- `LIMIT_FULL`: "전 노드 등가하중을 같은 크기로 준 선형 정적 비교입니다 — 순위를 보는 용도이며 값 자체는 낙하 결과가 아닙니다."

설치·묶음 스크립트의 자원 목록에 이 파일을 더한다(v0.25.1 INT-3 의 교훈 — 빠지면 서버에서 `CONFIG_INVALID`).

---

## 7. 데이터 · API · 화면 · 보고서 계약

### 7.1 코어 파일 (분석 폴더 `<esl_root>/_analysis/<id>/` — 새 파일 2개)

`xcompare.json` (`schema: "esl/xcompare/1"`):

```
{schema, created_at, status: "ok"|"skipped"|"failed", reason?: {code, text},
 source: "full", base_design, inputs{entry_ids, mesh_sha256[], cfg_sha256},
 designs[{id, label, mesh_sha256, topo_sha256, entry_id, n_nodes, version, product}],
 loads[{id(=entry_id), label, scene_key, design, verdict, cluster, sum_abs_f}],
 cells[{load, design, relation, kind, C, umax, umax_at{xi, eta, zone}, mode{bend, twist, dent, name},
        rel_C, rel_u, transfer?, reaction_rel, skipped?: {code, text}}],
 rows[{load, order[design…], best, best_u}],  cols[{design, worst_load, worst_load_u, C_worst, umax_worst, rel_C_worst, rel_u_worst}],
 own[{scene_key, label, cells[{design, load, umax, C}], rel_u, rel_C}],
 pairs_load[{a, b, cos, force_ratio, center_a, center_b, shift, conc_a, conc_b, mac, cluster_same, same_scene, verdict{pattern, mode}}],
 pairs_design[{load, a, b, mac, mode_delta{…}, umax_shift, verdict{mode}}],
 summary{sentences[{id, level, code, text, refs{cells[], pairs[]}}], limit},
 thresholds{…§8.1 값 그대로}, cut{loads[], designs[]}, stats{n_factorizations, n_solves, seconds}, warnings[]}
```

`xcompare.npz`: `grid_F` (K, D, nx, ny, 3 국부 성분) · `grid_u` (K, D, nx, ny) · `load_id`·`design_id` · `outline_<d>`(설계안 외곽 선분).

(§15.3 추가 키: `inputs.length_unit`(변위 단위) · `cells[].skipped.detail?`(개발자용 원문 — `text` 는 자원 `REASON_*` 문구만) · `warnings[].detail?`(원문). `warnings[].text` = 자원 `WARN_<code>` 문구(칸·하중·설계안 라벨 포함) — 화면·보고서는 `text` 만, 코드는 `code` 키·data 속성.)

`analysis.json`·`mapped_loads.npz`·`envelope.csv`·`representatives.csv`·`opt/**` 는 키·바이트 불변(§9).

### 7.2 작업

`LIB_ANALYZE` 안에 새 단계 `lib_xcompare`(분석 → 덱 → **비교** → 보고서). 실패·건너뜀은 **분석을 실패시키지 않는다**: `xcompare.json` 에 `status`·`reason` 을 쓰고 보고서·화면은 옛 구성 + 사유 1줄. 작업 종류·DB 스키마 변경 없음(마이그레이션 없음).

### 7.3 API (고정 필드명 — `schemas.py` ↔ `api/types.ts`, `check:api`)

- `AnalysisOptions` 새 선택 필드: `base_design: str | None`(항목 ID, ≤ 64) · `xcompare: bool | None`(없으면 설정 `xcompare.enabled`).
- `AnalysisOut.result` 새 키 `xcompare`: `{status, n_loads, n_designs, base_design, headline}`(headline = 첫 판정 문장 text) — 있을 때만(옛 분석 = 키 없음).
- 새 `GET /library/analyses/{id}/xcompare` → `xcompare.json` 그대로(`XcompareOut`). 파일 없음 = 404 `XC_NOT_AVAILABLE`.
- 새 `GET /library/analyses/{id}/xcompare/fields?cells=<load>:<design>[,…]`(≤ `pair_fields_max` 4칸) → `{grid{nx, ny}, range{F, u}, cells[{load, design, F_n[][], F_xi[][], F_eta[][], u[][], pin{xi, eta}, outline[]}]}` — `range` 는 요청한 칸 공통.
- 오류 코드: `XC_NOT_AVAILABLE`(404) · `XC_SOURCE_UNAVAILABLE`(422) · `BASE_DESIGN_INVALID`(422 — 분석 항목·대상이 아닌 ID). 권한·경로 보호 = 분석 파일 API 와 같음.

### 7.4 화면 (`pages/library/AnalysisDetail.tsx` — 2560 × 1440 한 화면, 넘치면 카드 안 스크롤)

위에서 아래 4단, 새 버튼 0(주 버튼 = 지금의 "보고서 받기" 그대로):

1. **종합 요약** 카드(전체 폭, 높이 ≤ 220 px 내부 스크롤) — 문장 목록(수준별 왼쪽 띠 색: good 초록 아님 → 기존 `ok`·`warn` 톤 재사용). 문장을 누르면 그 `refs` 칸·쌍이 2·3 에 선택됨.
2. **하중 × 설계안** 카드(왼쪽 5/12) — 행 = 하중(이름 + 패턴 묶음 꼬리표 + 판정 배지), 열 = 설계안(기준 표시). 위 토글 1개 [강성 C | 변형 umax]. 칸 = 기준 대비 %(큰 글자) + 값(작은 글자), 칸 색 = 발산 ±0.5(**파랑 개선 · 빨강 악화** — D-0.25.1-VL-16 과 같은 뜻, 글자 색 = `textOn`), 행에서 가장 나은 칸에 ● , 맨 아래 줄 "최악 하중 기준". 행 ≤ 12 · 열 ≤ 4 라 스크롤 없이 들어감. 비운 칸 = 회색 + 사유 툴팁.
3. **등가하중 · 변형 모드 비교** 카드(오른쪽 7/12) — 고른 두 칸(행렬에서 칸 2개 누름, 기본 = S-PAIR 쌍). 그림 2 × 2(하중 A | B, 변형 A | B, 공통 범례 1개씩) + 그 쌍의 문장 1개 + 값 4개(cos · 크기 비 · MAC · 모드 이름). 그림은 기존 `EnvelopeMap` 틀을 일반화한 격자 그림 1개 컴포넌트.
4. 접힘 3개(기본 닫힘): **상세 숫자**(지금의 "요약·설정" 내용 그대로) · **파일** · **보고서**(지금 항상 펼쳐진 `ReportViewer` 를 접힘 안으로 — 연 뒤 높이는 지금 규칙).

`xcompare` 없는 분석(옛 분석·끔·실패): 1~3 대신 한 줄 "비교 요약 없음 — {사유}" + 지금 화면 그대로(접힘 "요약·설정" · 파일 · 보고서 펼침).

만들기 화면(`AnalysisNew.tsx`): "대상·필터" 카드에 선택 1개 **기준 설계안**(포함 항목의 모델 버전 목록, 기본 = 자동) — 설계안이 2개 이상일 때만 보임. 그 밖 변경 없음.

### 7.5 보고서 (`report_analysis.write(..., xc=None)`)

- `xc`(= xcompare 문서 + 배열)가 있으면 새 구성: **요약**(문장) → **1. 하중 × 설계안 비교**(C 표 · umax 표, 칸 색·● 화면과 같음) → **2. 등가하중 · 변형 모드 비교**(쌍 그림 — 문장 `refs` 에 나온 쌍·칸, ≤ `report_pairs` 6) → `<details>` **상세**(지금 절 1~7 을 번호 그대로 안에, 닫힘) → 한계. 타일은 상세 안으로.
- `xc=None`(옛 분석 다시 쓰기·비교 끔·실패): **v0.25.2 와 같은 바이트**(V-0253-22) + 실패면 머리 아래 사유 1줄.
- 화면과 보고서의 문장은 `xcompare.json summary.sentences[].text` 한 곳에서 — 보고서가 문장을 다시 만들지 않는다(V-0253-25).

---

## 8. 설정 · 계산 비용

### 8.1 새 설정 — `library.yaml` 최상위 블록 `xcompare`(3곳 같은 이름·값: `esl/library/settings.py` SCHEMA + DEFAULTS 채움 · `config/library.example.yaml` · 요청 옵션 pydantic 은 §7.3 의 2개만)

설치본 `library.yaml` 은 업데이트 때 덮어쓰지 않으므로 블록·키가 없으면 DEFAULTS 로 채운다(§12.3 과 같은 방식).

| 키 | 기본 | 뜻 |
|---|---|---|
| `enabled` | true | 새 분석에서 비교 단계 실행 |
| `max_loads` · `max_designs` | 12 · 4 | 행렬 크기 상한(넘으면 §3.3 으로 자름) |
| `size_tol` | 0.02 | `cross` 로 볼 크기 비 한도 |
| `sig_pct` | 5.0 | "비슷" 한도(%) — 임시값: 검증 변위 RMS PASS 5 % 와 같은 크기 |
| `cos_diff` | 0.8 | 하중 패턴 "다름" 한도("같음" = `convergence.cos_min` 재사용) |
| `mac_same` · `mac_diff` | 0.9 · 0.7 | 변형 모드 같음·다름 한도(임시값 — 현장 E-0253-6 으로 조정) |
| `center_shift_min` · `conc_cell_frac` · `conc_delta_min` · `mode_delta_min` | 0.05 · 0.1 · 0.1 · 0.1 | §5.3 |
| `max_sentences` · `report_pairs` · `pair_fields_max` | 8 · 6 · 4 | 표시 상한 |
| `transfer_far_warn` | 0.05 | 전달 far_frac 경고(S-TRUST) |
| `mapping_cons_warn` | 1.0e-3 | 분석 매핑 셀 합력·합모멘트 보존 상대오차 경고(S-TRUST) — 통합 때 추가(§15.2, 임시값) |

새로 만들지 않고 **그대로 받는 값**(B1 이 작업 params `xcompare_env` 로 — 강성 스터디 생성이 스냅샷에 넣는 것과 같은 읽기 경로): 솔버(`drill_factor`·`backend`·점검 키) · `solve.reaction_warn` · `rank.eval_region`·`eval_free_edge_mm`·`eval_boxes` · `load_transfer`(방법·work 설정) · `opt_run.mode`. 같은 값을 `xcompare` 아래에 복제하지 않는다(V-0253-19).

임계 값은 `xcompare.json thresholds` 에 기록 — 나중에 설정이 바뀌어도 저장된 문장과 어긋나지 않는다.

### 8.2 계산 비용

- 분해 = 설계안 수 D(≤ 4), 풀이 = 채운 칸 수 ≤ K × D(≤ 48) — 같은 K 라 하중 추가는 거의 공짜.
- 전달 연산자 W = (원본 메시, 설계안) 서로 다른 쌍마다 1회(`cross` 만). 변위 보간 S = (설계안, 기준) 쌍마다 1회.
- 설계안은 차례로(동시에 분해 1개), 메모리 = `evaluate.parallel_limit` 추정으로 미리 확인 — 모자라면 그 설계안 칸을 `XC_MEMORY` 로 비우고 계속.
- 추정(22만 노드 · D 2 · K 12 — 구현 때 실측해 §15 에): 분해 2회 + 풀이 24회 + W 1~2회 ≈ 3~6 분. 분석 본체(수십 초)보다 길어지므로 단계 진행 문구에 "설계안 n/D".
- `self` 칸도 풀이한다(`u_rel` 을 그대로 쓰지 않음) — 3-2-1 지지에서 umax 정의를 강성 스터디와 같게 하려면 같은 풀이여야 함. 분해를 이미 했으므로 추가 비용은 풀이 1회.

---

## 9. 하위 호환 (바이트 불변 목록)

- 옛 분석 폴더·DB 행: 읽기만. 화면은 §7.4 의 "없음" 구성.
- 새 분석에서도 `analysis.json`·`mapped_loads.npz`·`envelope.csv`·`representatives.csv`·`opt/**` = 같은 입력이면 v0.25.2 와 같은 바이트(`created_at` 제외) — V-0253-23.
- `compare.json`·버전 비교 보고서 = 불변(특징 함수 이동 뒤에도) — V-0253-21.
- `report_analysis.write(xc=None)` = v0.25.2 바이트 — V-0253-22.
- `AnalysisOut.result` 기존 키 불변, 새 키 `xcompare` 만. 기존 API 응답·요청 형식 불변.
- 강성 스터디 산출물 불변(`evaluate`·`load_transfer`·`compare_lt`·`stiffness_metric`·`modes`·`cfield`·`bforce` 는 **호출만**, 수정 없음. §3.2 의 배치 판정 꺼내기만 예외 — 기존 골든으로 확인).
- SPDM·입력 폴더·Case 폴더·라이브러리 항목 폴더에 쓰지 않는다 — 쓰는 곳은 분석 폴더뿐.

---

## 10. 시험 (V-0253-n)

### 10.1 코어 · 물리

| # | 내용 |
|---|---|
| 1 | `self` 칸 C · umax · umax_ev = 같은 메시·같은 하중·같은 지지·같은 설정으로 부른 `evaluate.evaluate` 값과 **같음**(== — 같은 함수) · 강성 스터디 d000 `per_esl` 골든과 상대 1e-12 |
| 2 | `self` 칸 C = Σ f·u_rel 과 상대 1e-6(전 노드 ESL 의 정의 — 강체 성분은 자기평형 하중과 일을 하지 않음) |
| 3 | `topo` 칸: 두께 2배 판 → C 가 굽힘 지배 해석해 비(1/8) 근처, rel_C < 0 → 판정 "유리" |
| 4 | `cross` 칸: 같은 형상을 다른 메시로(요소 크기 2배) → C 차 ≤ 2 %, MAC ≥ 0.99, 전달 진단 dF_rel·dM_rel ≤ 1e-6 |
| 5 | `size` 관계 → 칸 비움 + `XC_SIZE_MISMATCH`, 다른 칸·문장은 정상 |
| 6 | MAC = `bforce.mac` 과 같은 값(같은 배열), 자기 자신 = 1, 직교 형상 = 0, 스케일 불변 |
| 7 | cos = `pattern.feature` 내적 = 옛 `compare._feature` 내적(같은 항목 — 비트 동일), 같은 하중 × 2 = 1 |
| 8 | 하중 중심: 한 셀에만 힘 → 그 셀 중심, 좌우 대칭 하중 → ξ = 0.5, 크기 스케일 불변. 집중도: 균일 = `conc_cell_frac`, 한 셀 = 1 |
| 9 | 모드 비율 = `modes.classify` 와 같은 값. 순수 굽힘 변위 → bend ≥ 0.9, 순수 뒤틀림(s·t) → twist ≥ 0.9 |
| 10 | 순위 바뀜: 설계안 2개가 하중 2개에서 서로 유리하도록 만든 합성 예 → `rows.best` 다름 + 판정 참. 차이 < sig 면 거짓 |
| 11 | 낙하 그대로: 같은 씬 키 항목 2개(다른 메시) → `own` 1행, 씬 키 다르면 0행 |
| 12 | 상한: 하중 13개 → 12개(대표 먼저, 결정적 — 두 번 실행 같은 목록) + `cut.loads` 1 |
| 13 | 결정성: 같은 입력 두 번 = `xcompare.json`(`created_at`·`seconds` 제외)·`xcompare.npz` 바이트 같음 |
| 14 | `XPLAN`·`SOURCES` 표 검사: 빈 칸·모르는 값 = `CONFIG_INVALID`, `SOURCES` 키 = `view3d_src.KEYS` |

### 10.2 문장 규칙 (단위 시험 — 가짜 `doc` 로 규칙마다 참·거짓 1쌍 이상)

| # | 내용 |
|---|---|
| 15 | 규칙 14행 각각: 조건 참 → 그 코드 문장 1개, 거짓 → 없음. 경계값(정확히 sig_pct·mac_same·cos_min)의 쪽 고정 |
| 16 | 우선순위·상한: 조건 전부 참 → `max_sentences` 개 + S-LIMIT, 순서 = 표 순서 |
| 17 | 자원 검사: 모든 규칙 코드가 자원에 있음 · 자리 표시자 집합 = 규칙 `slots` · 문장에 남은 `{}` 없음 · 금지 낱말(SVD·medoid·entry·셀 번호 꼴) 없음 · 문장당 숫자 ≤ 2 |
| 18 | 숫자 꼴: 0.4 % → "1 % 미만", −12.3 % → "12 % 작다", cos 0.954 → "0.95" |
| 19 | 설정: `xcompare` 블록 없는 yaml → DEFAULTS 로 채움 · 모르는 키 = `CONFIG_INVALID` · 스터디에서 받는 값(솔버·평가 영역·전달)이 `xcompare` 블록에 **없음** |
| 20 | import 그래프: `pattern`·`narrate` 가 `esl.doe`·`esl.pipeline` 를 import 하지 않음, `xcompare` 가 `esl.doe.stages` 를 import 하지 않음 |

### 10.3 회귀

| # | 내용 |
|---|---|
| 21 | 버전 비교 골든: `compare.json`·보고서 v0.25.2 와 바이트 같음 |
| 22 | `report_analysis.write(xc=None)` = v0.25.2 골든 바이트 |
| 23 | 새 분석의 `analysis.json`(created_at 제외)·`mapped_loads.npz`·`envelope.csv`·`representatives.csv`·덱 = v0.25.2 골든 |
| 24 | 비교 단계 예외(가짜 실패) → 분석 SUCCEEDED, `xcompare.json status failed`, 보고서 = 옛 구성 + 사유 |
| 25 | 보고서 HTML 안 문장 = `xcompare.json` 문장과 글자 같음(순서 포함) |
| 26 | 강성 스터디 기존 골든 전부 통과(공용 함수 무변경 확인) |

### 10.4 백엔드 · 워커

| # | 내용 |
|---|---|
| 27 | `GET …/xcompare`: 새 분석 200(스키마) · 옛 분석 404 `XC_NOT_AVAILABLE` · 다른 프로젝트 403 |
| 28 | `GET …/xcompare/fields`: 칸 4개 OK · 5개 422 · 없는 칸 404 · `range` = 요청 칸 공통 최대 |
| 29 | 만들기: `base_design` 이 분석 항목 아님 = 422 `BASE_DESIGN_INVALID` · `xcompare: false` → 단계 건너뜀(status skipped) |
| 30 | `result.xcompare` 요약 키 · 옛 분석 응답에 키 없음 · 실제 코어 산출물로 만든 응답 = 프런트 fixture(v0.25.1 INT-10 교훈) |
| 31 | 작업 params `xcompare_env` 값 = 같은 설정으로 만든 강성 스터디 스냅샷의 해당 값 |

### 10.5 프런트 · e2e

| # | 내용 |
|---|---|
| 32 | 요약 카드: 문장 순서·수준 띠 · 문장 누름 → 행렬 칸·쌍 선택 |
| 33 | 행렬: 토글 C ↔ umax · ● 위치 · 칸 색 방향(개선 파랑·악화 빨강) · 비운 칸 사유 |
| 34 | 쌍 그림: 두 칸 같은 색 범위 · 범례 방향(높음 = 빨강) · 색 = `lib/colormap.ts` 역할(리터럴 없음 — lint) |
| 35 | 옛 분석 fixture: "비교 요약 없음" 1줄 + 지금 화면 그대로(스냅샷) |
| 36 | 2560 × 1440: 1~3 단이 스크롤 없이 한 화면(Playwright 뷰포트), 1920 × 1080 에서 카드 안 스크롤만 |
| 37 | `check:api`(필드명 일치) · 접힘 3개 기본 닫힘 · 주 버튼 1개 |

(§15.2·§15.3 추가: 38 라벨 · 39 S-TRUST 매핑 · 40 한계 · 41 최악 하중 정의(DESIGN_SAME 포함, "가장 불리한 하중" 문구 0) · **42** 같은 설계안에 유리·불리 판정 동시 0(열 엇갈림 = 엇갈림 한 문장, 무작위 문서 400) · **43** 길이 단위 = 단위계에서 길이만(실제 파이프라인 항목 /BEGIN "Mg mm s" → 문장·보고서 표 "mm") · **44** 조사·띄어쓰기·이중 괄호 · **45** 메모리로 비운 열 문장·변형 비교 제외 사유(코어 XC_MEMORY 경로) · **46** 완전히 같은 하중 라벨 순번 · **47** 경고·빈 칸 글자 = 사용자 문구. V-1 나머지 = 스터디 d000 per_esl 대조(`test_xcompare_study.py`), V-26 전용 = 꺼낸 배치 판정 = 062dfd7c 골든, V-36 = 렌더 DOM 구조 단언(vitest — jsdom 은 배치 계산이 없어 높이·스크롤은 css 규칙 대조 그대로).)

---

## 11. 구현 분할 (파일 소유 겹침 0)

| 묶음 | 모델 | 소유 파일 |
|---|---|---|
| **C1 코어** | opus | 새 `esl/library/pattern.py`·`xcompare.py`·`narrate.py` · `resources/lib_summary_messages.json` · `esl/library/compare.py`(특징 함수 호출로 바꿈)·`analysis.py`(같음, :308 부근만)·`report_analysis.py`·`cli.py`(단계 `xcompare`)·`settings.py` · `config/library.example.yaml` · §3.2 배치 판정 꺼내기(필요할 때 `esl/doe/**` 해당 함수만) · `tests/**`(V-1~26) |
| **B1 백엔드·워커** | sonnet | `backend/esl_platform/api/routers/library.py`·`services/library.py`·`schemas.py` · `worker/esl_worker/core_adapter.py`(단계 `lib_xcompare`)·`register.py`(`_analysis_summary` 새 키)·`executor.py`(진행 문구) · 설치·묶음 스크립트 자원 목록 · `backend/tests/**`·`worker/tests/**`(V-27~31) |
| **F1 프런트** | sonnet | `frontend/src/pages/library/AnalysisDetail.tsx`·`AnalysisNew.tsx`·`common.tsx` · 새 `pages/library/xcompare/**`(요약·행렬·쌍 그림) · `api/types.ts`·`endpoints.ts` · 목·e2e(V-32~37) |

접점(첫 커밋에 C1 이 껍데기로 고정): `xcompare.json` 스키마(§7.1) · `xcompare.npz` 키 · `xcompare.run(entries, target, opts, env) -> (doc, arrays)` · `narrate.build` · `report_analysis.write(..., xc=)`. B1·F1 은 §7.1 예시 fixture 로 시작하고 통합 때 실제 코어 산출물로 바꾼다. 통합 뒤 Verifier(opus) — V 전부 + 실제 라이브러리 항목 2버전으로 수동 확인.

---

## 12. 현장 확인표 (E-0253-n — 배포 뒤 `docs/e2e-checklist.md` 로)

| # | 확인 |
|---|---|
| 1 | d030·d013 처럼 재낙하로 순서를 아는 두 설계안의 항목을 골라 분석 → 요약의 유리한 설계안이 재낙하 순서와 같은가 |
| 2 | 같은 항목들로 강성 스터디(전 노드 출처 · 풀이 지표)를 돌린 값과 행렬 `self` 칸 C · umax 가 같은가 |
| 3 | 요약 문장만 읽고 "무엇을 비교했고 어느 쪽이 나은지" 가 이해되는가(사용자 확인 — 원문 1줄째) |
| 4 | 문장의 위치 낱말(오른쪽 아래 등)이 그림·실물 방향과 맞는가 |
| 5 | 22만 노드 · 설계안 2 · 하중 12 의 비교 단계 시간·메모리(추정 3~6 분) |
| 6 | MAC 0.9 / 0.7 · cos 0.95 / 0.8 · 5 % 한도가 체감과 맞는가(같다고 느끼는 쌍이 "다름" 으로 나오지 않는가) |
| 7 | 인치가 다른 모델을 섞었을 때 비운 칸 사유가 이해되는가 |
| 8 | 옛 분석을 열면 지금 화면 그대로인가 |

---

## 13. 결정 근거 (요약 — 전문 `docs/decisions.md` 2026-12-15 D-0.25.3-1~20)

1. 지우지 않고 접는다 — 숫자는 덱·검증 근거. 삭제 9개는 판단에 쓰인 적 없는 내부 값(시드·셀 번호·k-medoids 거리 등).
2. 설계안 = 항목의 메시 — 라이브러리가 아는 설계 단위가 그것뿐이고 새 입력 없이 지금 선택 흐름 그대로 쓸 수 있다.
3. 새로 푼다(설계안당 분해 1회) — 저장된 `u_rel` 은 자기 설계안의 낙하 변형뿐이라 "같은 하중을 다른 설계안에" 는 풀이 없이는 안 된다. 비용은 분해 D 회로 묶인다.
4. 지표·풀이·전달·MAC·모드 분류는 전부 기존 함수 — 강성 스터디와 값이 달라질 길을 없앤다. 새 식은 하중 중심·집중도 2개뿐.
5. 문장은 코어가 만들어 파일에 저장, 화면·보고서는 그 글자를 그대로 — 두 곳의 말이 달라지지 않고, 임계도 같이 저장돼 나중 설정 변경과 무관.
6. 낙하 그대로 비교를 먼저 — 가정이 가장 적은 근거(실제 낙하 결과끼리).
7. 전 노드 출처로 시작 — 항목이 스스로 가진 유일한 하중·지지라 Case 폴더 탐색·격자 지그 준비 없이 된다. 한계 문장을 항상 붙이고 출처 표에 행을 남겨 지그 출처를 뒤에 켠다(Q-1).
8. 비교 실패가 분석을 막지 않는다 — 덱·기존 보고서는 지금처럼 나와야 한다.

---

## 14. 사용자 확인 (가정대로 진행 — 답이 다르면 해당 절만 개정)

- **Q-1 하중 출처**: 행렬 계산을 **전 노드 ESL**(라이브러리 항목이 가진 하중 + 3-2-1)로 한다고 가정. 현장 결론(2026-11-24)대로 낙하 변형을 재현하는 것은 지그 변위·스프링 방식이므로, 강성 스터디 주 지표처럼 **지그 스프링 출처**를 이번 버전에 같이 넣기를 원하는지. (넣으면: Case 폴더 탐색 + 다른 메시는 격자 지그 준비가 필요해 C1 범위·계산 시간이 2배쯤.)
- **Q-2 설계안 범위**: 설계안 = **라이브러리에 등록된 모델 버전(선택한 ESL 들의 메시)** 만으로 가정. 아직 낙하 해석이 없는 새 형상(STEP·메시 파일)을 이 화면에서 설계안으로 넣는 것은 강성 스터디 ④ 의 몫으로 두는데, 이 화면에서도 필요한지.

**상태(2026-12-16 사용자 답)**: Q-1 = "출처 넣어." → 지그 스프링 출처를 v0.25.4 에 넣음 — 계약 `esl_library_xcompare_jig.md`(§3.2 출처 표의 `jig_spring` = `on`, `jig_disp` = `opt`; 전 노드 출처·`xcompare.json` 은 그대로). Q-2 = "등록된 버전으로 두자" → 가정 **확정**(변경 없음, D-0.25.4-21).

## 15. 후속 · 구현 메모

(구현 사실·계약 보정·실측은 여기에.)

### 15.1 C1 구현 메모 (2026-12-15, release/v0.25.3 — 접점 dc18e375)

- **배치 판정 꺼내기(§3.2)**: `esl/doe/step_graph.py` 새 순수 함수 `placement_of(frame_check 결과) -> {kind, R?, t?, resid_med_mm}`
  — `stages._lt_decide_placement` 본문을 옮기고 스터디가 이것을 부름(값·순서 동일). 확인: tests/doe test_lt_modes·
  test_load_transfer·test_step_graph_fixed·test_transfer_plan 통과 + 스터디 골든(V-26).
- **특징 이동(§3.1)**: `pattern.feature`·`cell_feature`·`cell_size`·`coarsen_half` — `compare._feature`·`compare.coarsen_half`
  는 이름만 남김(별칭), `analysis.py:308·:322` 가 `pattern.cell_feature` 를 부름. 062dfd7c 코드로 만든 64 지문
  (`tests/library/golden/v0252_digest.json` — analysis.json·mapped_loads.npz 배열·csv·보고서 xc=None·compare.json·버전 비교
  보고서)과 같음(V-21·22·23).
- **§7.1 에 더한 키**: `designs[].is_base` · `loads[].drop_class` · `own[].a`·`b`(비교한 두 설계안 — 기준 또는 앞, |rel_u| 최대) ·
  `cells[].umax_at.zone_label`·`cells[].mode.label`(자원 낱말 — 화면이 자원 없이 표시) · `cells[].transfer.{fail_frac, placement,
  strategy, warnings, support}` · `inputs.units_label` · `summary.limit` = S-LIMIT 문장 객체(`sentences` 목록 밖). 설계안 id =
  `D1`…(버전 자연 정렬), `refs.cells` = `[[load, design]]`, `refs.pairs` = `[{kind: load, a, b} | {kind: design, load, a, b}]`.
- **문구**: `PAIR_{same|similar|diff}_none` 3개 추가(기준에 못 올린 하중 — "변형 비교 제외"), 덧붙임 `ADD_SAME_N`·`ADD_UMOVE`·
  `ADD_WORST_C`, 증감 낱말 `DELTA_*`(문장 숫자는 % 정수 + 낱말). 문장당 숫자 ≤ 2 는 %·cos·MAC·길이만 셈(개수 낱말 제외).
- **지지**: XPLAN `sup` 은 하중 항목의 3-2-1 → 설계안 안에서 지지 집합이 다르면 집합마다 분해(같은 메시 항목은 같은 3-2-1 이라
  보통 분해 = D). `xfer` 거리 한도 = 스터디 `load_transfer.support_tol_mm`, 없으면 2h(h = 설계안 모서리 길이 중앙값 — ①② 와 같음).
- **S-TRUST**: 검증 PASS 아님 → `TRUST_VERDICT`, 아니면 전달 far_frac > `transfer_far_warn`·전달 경고·지지 fallback·
  REACTION_RESIDUAL → `TRUST_TRANSFER`. "매핑 보존 오차 임계 초과" 는 §8.1 에 임계 키가 없어 넣지 않음(→ §15.2 에서 해결).
- **설계안 = mesh_sha256**: 항목 mesh_sha256 은 두께를 포함하지 않으므로 두께만 다른 버전은 한 설계안으로 묶인다(정의 그대로).
- **단계 실행 함수**: `esl.library.cli.xcompare_stage(...)`(끔 = skipped · 예외 = failed 문서 저장, 예외를 밖으로 내지 않음) ·
  `cli.xcompare_env(doe_cfg, opt_cfg)`(§8.1 "그대로 받는 값" → env). 저장·읽기는 `xcompare.save`·`load` 두 함수만(run 은 IO 없음).

### 15.2 통합 변경 메모 (2026-12-15, release/v0.25.3 INT — C1 372635ce · B1 28a84fc3 · F1 19d13854)

- **워커 = 코어 진입점 한 곳**: `lib_xcompare` 자식 = `cli.xcompare_stage(out, writer, entries, target, analysis, cfg, env,
  base_design, enabled)`(B1 의 run·save 직접 호출 제거). env = `cli.xcompare_env()`(코어 기본) 위에 작업 params `xcompare_env`
  (API 가 강성 스터디와 같은 읽기 경로로 고정 — §8.1) + 실행 때 `raw_of`·`progress`·`units_label`. API env 에 `memory_margin`
  (`bead_doe.run.memory_margin`) 추가 — 키 집합 = `cli.xcompare_env()` 키 집합(V-0253-31). 요청·설정이 끄면 executor 가 코어
  자식 없이 skipped 문서(사유 문구 = 자원 `REASON_XC_DISABLED`). 코어 밖 예외·자식 강제 종료 = failed 문서 + 단계 SKIPPED +
  작업 경고 1개(분석 SUCCEEDED) — 규칙 그대로. `xcompare_stage` 는 opts 에 `grid`(= analysis.json grid) 를 넣는다.
- **보고서 단계**: 워커 `lib_report` 가 `xcompare.load(분석 폴더)` 를 `report_analysis.write(xc=)` 로 넘긴다(통합 전에는 빠져서
  플랫폼 보고서가 늘 옛 구성이었음 — e2e 로 발견). 비교 파일이 없으면 `xc=None`(v0.25.2 바이트).
- **오류 코드**: 없는·빈 칸 = 404 **`XC_NOT_AVAILABLE`** 하나(B1 의 `XC_CELL_NOT_FOUND` 없앰 — 코어 `fields` 와 같은 이름).
- **화면·API 꼴 = 코어 실제 산출물**(F1 가정 정정): `refs.cells` = `[[load, design]]`, `refs.pairs` = `{kind: load, a, b} |
  {kind: design, load, a, b}`(문자열 `"a:b"` 아님) · `summary.limit` = 문장 객체(응답 스키마 `XcompareSummary.limit:
  XcompareSentence | null`) · `warnings[]` = `{code, design?, load?, text}` · `fields.cells[].outline` = 선분 `[[ξ0, η0], [ξ1, η1]]` ·
  `cells[].kind` = `own | same_load`(화면 낱말 "낙하 그대로·같은 하중") · 판정 `verdict.pattern·mode` = `same | similar | diff`
  (화면 낱말 같음·비슷·다름) · `loads[].cluster` 0 기반(화면 C{n+1}) · `rel_*` 비율 · `designs[].id` = `base_design` =
  `cells[].design`(`D1`…). 목(`frontend/src/mock/fixtures/xcompare*.json`) = `make_fixture.py` 가 같은 바이트로 복사한 코어
  산출물 — 프런트 V-0253-30 이 바이트·fields range 규칙·refs 대조.
- **라벨(사용자 스크린샷 피드백 — 하중 이름에 설계안 이름이 섞여 헷갈리고 문장이 김)**: 코어가 만든다(`xcompare.design_label`·
  `design_labels`·`load_label`·`load_labels`). 하중 = **씬 라벨만** = `LOAD_LABEL_ORIENT` "{낙하 유형 낱말} S{scene} · {orient}"
  (orient 없으면 `LOAD_LABEL`, 낱말 `DROP_Corner|Edge|Face`) — 같은 라벨이 둘 이상이면 `LABEL_SRC` "{label} ({출처 설계안 라벨})",
  그래도 같으면(같은 버전·다른 시나리오 등) 씬 라벨 자리에 기존 `compare.scene_label`. 설계안 = **버전만**(`DESIGN_LABEL`),
  설계안끼리 모델 이름이 다를 때만 `DESIGN_LABEL_MODEL` "{모델} · {버전}", 같은 라벨이 둘이면 메시 해시 앞 6자리 괄호.
  새 키 `cells[].label` = 칸 라벨 `CELL_LABEL` "{하중} × {설계안}"(하중 라벨이 출처 괄호로 그 설계안을 이미 말하면 하중 라벨만) —
  화면 그림 제목·칸 툴팁·보고서 쌍 그림 제목이 같은 글자. `own[].label` = 씬 라벨(출처 괄호 없음), `GROUPS` 의 씬 유형도
  `DROP_*` 낱말. 문구·구분자(`LIST_SEP` 포함)는 전부 자원에(V-0253-17 자리 표시자 대조). 만들기 화면 기준 설계안 목록도 같은 규칙.
- **최악 하중 정의 구분(문장 모순 방지)**: `BEST`·`WORSE`·`DESIGN_MODE_CHANGED` 의 하중 = **"컴플라이언스가 가장 큰 하중"**
  (`cols.worst_load` — 덱 minmax 와 같은 눈), d_u = "모든 하중 중 최대 변위"(`umax_worst`), `WORST_LOAD(_TIE)` = **"최대 변위가 가장
  큰 하중"**(기준 설계안 umax 최대, §4.2). 전에는 둘 다 "가장 불리한 하중" 이라 fixture 에서 서로 다른 하중을 같은 말로 불렀다
  (V-0253-41).
- **S-TRUST 매핑 보존 오차**: 라이브러리 설정에 재사용할 임계 키가 없어(esl_p2_library §3 매핑은 보존 오차를 기록만) `xcompare`
  블록에 새 키 **`mapping_cons_warn` 1.0e-3**(settings SCHEMA·`XCOMPARE_DEFAULTS`·`config/library.example.yaml` 같은 이름·값 —
  임시값). 분석 `cases[].mapping.conservation_rel_max` > 이 값인 하중 = `warnings[]` `MAPPING_CONSERVATION` → `TRUST_TRANSFER`
  하중 목록에(`narrate.TRUST_WARN_CODES`) — V-0253-39.
- **한계(두께만 다른 버전)**: 정의(설계안 = `mesh_sha256`, 두께 없음) 유지. `LIMIT_FULL` 에 "설계안은 메시로 구분 — 두께·재료만
  다른 버전은 한 설계안으로 묶임" 을 항상 붙이고, 새 키 `designs[].versions`(그 메시에 묶인 버전, 자연 정렬)가 2개 이상이면
  `ADD_LIMIT_MERGED` "이번 비교에서는 {설계안} 에 {버전들} 가 함께 묶였습니다." — 화면 한계 줄·보고서 한계 절 같은 글자(V-0253-40).
- **묶음**: 분석 zip "csv" = `*.csv` + `analysis.json` + **`xcompare.json`**, "raw" = npz(`xcompare.npz` 포함).
- **e2e**: 같은 모델 3버전(v001 · v002 같은 크기 다른 메시 = cross · v003 1.2 배 = size 칸 비움) · 하중 3 → XCOMPARE
  **SUCCEEDED**, `result.xcompare.status ok`, 설계안 라벨 v001·v002·v003, 하중 라벨 = 씬 라벨 + "(버전)", fields 200 · 빈 칸 404,
  보고서 문장 = xcompare.json.
- 시험 추가: V-0253-38(라벨)·39(S-TRUST 매핑)·40(한계)·41(최악 하중 정의) `tests/library/test_xcompare_labels.py`, 프런트 V-0253-30.
- **실측(§8.2, C1 — 이 시험 환경 2코어 · SuperLU 만, cholmod 없음)**: 3만 노드 · 설계안 2 · 하중 12(cross 포함) = 69.7 s(분해 2 ·
  풀이 24), 최대 RSS 2.95 GB. 6만 노드는 cgroup 한도(≈ 5.7 GB)에서 OOM, 22만 노드 SuperLU 추정 15.5 GB → 현장(cholmod·pardiso)
  E-0253-5 에서 시간·메모리 실측. `memory_margin` 추정이 모자라면 그 설계안 칸 = `XC_MEMORY`(나머지는 계속).

### 15.3 Verifier 지적 수정 메모 (2026-12-15, release/v0.25.3 — Verifier 0979146c: Major 2 · Minor 10)

- **모순 판정 제거(Major 1)**: `S-BEST`·`S-WORSE` 는 열(`rel_C_worst`·`rel_u_worst`)이 엇갈린 설계안(C 유리 · umax 불리 또는 반대)을 판정하지
  않는다(`narrate._col_split`). 그 설계안은 `S-SPLIT` 의 새 문구 **`C_U_SPLIT_WORST`** 한 문장("{설계안}은 기준과 비교해 강성과 변형이
  엇갈립니다 — 컴플라이언스가 가장 큰 하중 기준으로 컴플라이언스는 … 모든 하중 중 최대 변위는 …"). 열 엇갈림이 없을 때만 칸 엇갈림
  `C_U_SPLIT`. 재현(narr_probe.py) = V-0253-42.
- **길이 단위(Major 2)**: §6.3 정정 — `inputs.length_unit = narrate.length_unit(units_label, 자원 length_units)`. 문장 `LEN`·화면 범례
  (`FigLegend unit`)·보고서 umax 표가 이것만 쓴다. 기존 단위계 파서(`esl.rad` /BEGIN → `units_label` 은 빈 칸을 빼고 잇기 — 칸 위치가
  사라짐, `mesh_input.length_unit` 은 /BEGIN 행이 필요)를 그대로 쓸 수 없어 표를 자원에 둠: 공백 3칸 = 가운데(같은 자리 규칙), 숫자 =
  m 배율(1e-3 = mm), 그 밖 = 표 낱말 1개. 시험용 합성 항목(`xc_synth`)도 실제 꼴 "Mg mm s" 로 바꿈 + 실제 파이프라인 e2e(V-0253-43).
- **조사·띄어쓰기(Minor 1)**: 자원 틀 꼴 `{이름:이/가}` 등(§6.4) + `narrate.josa`(한글 종성 · 숫자 영일이삼… · 로마자 엘엠엔알만 받침 ·
  끝 괄호 덧말 건너뜀, 으로/로 = ㄹ 받침이면 로). 위치 낱말·라벨 뒤 조사는 붙여 씀. 이중 괄호: 라벨에 괄호가 있으면 `PAREN_ALT`
  " ‘…’"(예 "컴플라이언스가 가장 큰 하중 ‘꼭지점 S2 · 146 (v001)’ 기준으로"). `WORST_LOAD` 는 "기준 설계안의 최대 변위(39.7 mm)는" 으로
  바꿔 단위 뒤 조사를 없앰.
- **DESIGN_SAME(Minor 2)**: "가장 불리한 하중" → "컴플라이언스가 가장 큰 하중 기준 컴플라이언스와 모든 하중 중 최대 변위의 차이"
  (판정 `w_same` 의 정의 그대로). V-0253-41 이 모든 문구에서 "가장 불리한 하중" 0 을 검사.
- **S-OWN 순서(Minor 3)**: 계약 §4.3 을 구현·§6.1 표 순서로 정정(유불리 문장 다음). 반대 방향 씬 숨김은 의도 아님 → `OWN_MIXED`(warn).
- **메모리(Minor 4)**: 새 규칙 **`S-MEM`**(S-SCOPE 다음, warn, `SKIP_MEMORY` "메모리가 모자라 설계안 n개(…)는 풀지 않고 그 열을
  비웠습니다."). `PAIR_*_none` 의 고정 사유("크기가 다른 모델")를 `{why}` 로 — 기준 칸 skipped 코드별 `PAIR_WHY_XC_SIZE_MISMATCH`·
  `PAIR_WHY_XC_MEMORY`·`PAIR_WHY_OTHER`. 메모리 추정이 실측보다 낙관·cgroup 한도 무시(Verifier 13번)는 **보류**: 추정 함수
  `evaluate.parallel_limit`·`shell.available_memory_bytes` 는 강성 스터디 공용(§9 — 호출만)이라 이 수정 범위 밖, 현장 E-0253-5 실측 뒤
  별도 과제.
- **핀 잘림(Minor 5)**: `GridFigure` viewBox 에 핀 반지름 + 2 여백(하중·변형 그림 같은 여백). 보고서 `heatmap` 은 축 여백(ox 46 · oy 24
  · 아래 범례) 안이라 잘리지 않음 — 변경 없음(xc=None 바이트 불변).
- **원시 코드(Minor 6)**: `warnings[].text` = 자원 `WARN_REACTION_RESIDUAL`·`WARN_MAPPING_CONSERVATION`·`WARN_XC_DISP_FAILED`·
  `WARN_XC_MEMORY`·`WARN_OTHER`(코어 `_warning_texts`), 원문 = `detail`. 빈 칸 `skipped.text` = `REASON_*` 만(예외 원문 = `detail`).
  화면 툴팁·경고 목록 = text, 코드·원문 = `data-code`·`data-detail`.
- **라벨 순번(Minor 8)**: 씬 라벨 → 출처 괄호 → `compare.scene_label` 뒤에도 같으면 `LABEL_SEQ` "{label} [n]"(목록 순서대로 1, 2, …).
- **대체값(Minor 9)**: 백엔드 `XC_FIELDS_MAX` 상수 삭제 — 저장 thresholds → 라이브러리 설정 `xcompare` → `core_adapter.xcompare_defaults()`
  (= `settings.XCOMPARE_DEFAULTS`). 워커 `enabled` 도 같은 순서.
- **집중도 정의(Minor 10, §5.1 보충)**: `conc = (상위 ⌊k⌋ 셀 ‖F_c‖ 합 + (k − ⌊k⌋)·다음 셀 ‖F_c‖) / 전체 합`, k = max(1, `conc_cell_frac` × 셀 수)
  (셀 = 정규화 격자 nx × ny, 큰 순). 셀 수 × frac 이 정수가 아니면 경계 셀을 비율만큼 넣는 보간 — 격자 크기가 바뀌어도 값이 계단처럼
  튀지 않게(예 48셀 × 0.1 = 4.8 셀 = 상위 4셀 + 5번째 셀 0.8). 균일 = frac, 한 셀 = 1(V-0253-8), 상한 1.
- 시험(V-0253-1 나머지·26 전용·36 렌더·42~47): §10 끝 참고. 문구·표 = `resources/lib_summary_messages.json` 한 곳(배포 목록 변경 없음 — 같은 파일).

