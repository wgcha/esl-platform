"""ESL 기반 Ch/R 비드 형상 DOE 코어 (계약 docs/contracts/esl_bead_doe.md, v0.9.0 D1).

코어는 DB 를 모르고 외부 명령(paicad)도 실행하지 않는다. 백엔드(D2)·워커(D3)가 설정 파일의 ``bead_doe`` 절을
``settings(cfg)`` 로 합쳐 넘긴다. ``DEFAULTS`` 는 계약 §14 설정 키의 **기본값 거울**(설정 파일에 키가 없을 때만
쓰임) — 함수 안에 숫자를 직접 쓰지 않고 이 dict(또는 호출자 설정)에서 읽는다. 크기 허용·구멍 루프·솔버는
``opt_run`` 키를 재사용한다(``opt_settings``).

모듈
- ``matrix``      : DOE 생성(LHS·Halton·풀 팩토리얼, 반올림·중복 제거·공칭 d000·sha256), 미리보기 입력(cells·thumb)
- ``paicad_io``   : paicad argv 구성(선택 쌍 규칙), RESULT/PROGRESS 해석, 보고 JSON 읽기, 실패 코드 분류, 버전 판정
- ``nodes``       : paicad check 사본(out_files)의 /NODE 좌표 읽기(readline 상한)
- ``mesh_gmsh``   : ③ gmsh 쉘 메시(quad 위주, 결정적), STEP 내보내기, 하위 프로세스 격리
- ``scenario``    : ①②③ 기준 메시·frame·지지·하중(esl.opt.target·size·identity 재사용), 입력 보호 검사
- ``boundary``    : ②③ 경계 매핑 경고(A 체결점·하중 집중 → B 체결 후보)
- ``evaluate``    : 안 해석(분해 1회 + 선택 ESL 전부), design.npz·result.json·done.json
- ``rank``        : 순위(score = 안 최악 C / 베이스라인 최악 C)·민감도(SRC + Spearman, 주효과)
- ``export_mesh`` : ③ 메시 산출물 ch_r.rad·ch_r.fem
- ``report_doe``  : 자체 완결 보고서 HTML(방법·출처·한계 절)
- ``stages``      : 워커 진입점 bd_input·bd_mesh0·bd_loads·bd_matrix·bd_eval·bd_post·bd_select_grid
- ``stage_*``     : 그 단계들의 기능별 코드(파일 → 기능 표·층 = AGENTS.md "코드 구조 원칙", tests/doe/test_stage_modules.py)
- ``bead_select`` : v0.15.0 비드 직접 선택(정규화·derive·선형 기저 모핑·고정 판정·단면·평면도 자료)
- ``select_render``: v0.15.0 미리보기 3D 썸네일(깊이 버퍼 래스터, paicad 비의존)
"""
from __future__ import annotations

import copy
import json
import math
import os

from esl.errors import EslError

RESOURCES = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "resources")
MESSAGES_PATH = os.path.join(RESOURCES, "doe_messages.json")
METHOD_SOURCES_PATH = os.path.join(RESOURCES, "doe_method_sources.json")

SCENARIOS = ("same", "mesh", "step", "compare", "select")      # v0.14.0 ④ compare, v0.15.0 select(esl_bead_select.md)
METHODS = ("lhs", "halton", "fullfact")
PARAM_TYPES = ("D", "W", "U", "V", "A")
SOLVERS = ("linear",)

# 안 상태 (§9.2)
READY = "READY"
RUNNING = "RUNNING"
OK = "OK"
SKIPPED = ("SKIPPED_COLLISION", "SKIPPED_FIXED", "SKIPPED_GEOM")
FAILED = ("FAILED_MORPH", "FAILED_MESH", "FAILED_SOLVE")
CANCELED = "CANCELED"
DESIGN_STATES = (READY, RUNNING, OK) + SKIPPED + FAILED + (CANCELED,)

# 계약 §14 bead_doe 기본값(설정 파일 우선). 값 변경은 설정 파일에서.
DEFAULTS: dict = {
    "enabled": False,                       # 섹션 없으면 enabled: false
    "part_title": "chassis rear",
    "max_entries": 50,
    "max_designs": 200,
    "step_max_mb": 200,
    "same": {"max_assem_mb": 4096, "engine_rad": False},     # engine_rad: prep/assem_full 에 엔진 rad 포함(v0.12.1)
    # v0.12.1 paicad 스캔 사본(prep/assem_full)만 키워드 줄 정규화 — 원본·모핑 사본(out_files) 불변
    "fixed_scan": {"enabled": True, "rules": [["SURF/PART/EXT", "SURF/PART"], ["SURF/PART/ALL", "SURF/PART"]],
                   "expand_subset": True, "expand_gene": True, "expand_solid": True,
                   "subset_format": "auto"},
    "paicad": {
        "exe": None, "min_version": "0.15.4", "pinned_version": "0.15.4", "threads": 4,
        "timeout_s": {"version": 60, "fixed_scan": 3600, "extract": 3600, "tag": 3600, "grid": 7200, "run": 3600,
                      "update": 1800},
        "options": {}, "env": {}, "keep_files_top": 3, "check_interval_s": 600,
    },
    "mesh": {"size_min_mm": 1.0, "size_max_mm": 20.0, "min_size_factor": 0.2, "curvature_n": 12, "algorithm": 8,
             "min_quad_frac": 0.8, "max_elems": 500000, "timeout_s": 1800,
             "occ_sew_faces": 0},                # §7.1 Geometry.OCCSewFaces (0 = 계약 기본, 면 따로인 STEP 은 1)
    "doe": {"default_method": "lhs", "default_n": 30, "seed": 1, "levels_default": 3, "levels_max": 9,
            "round_mm": 0.01, "default_types": ["D", "W"]},
    "preview": {"w": 320, "h": 240, "view_dir": "auto", "tilt_deg": 20, "margin": 1.15, "disp_range_mm": "auto"},
    # v0.17.2(이슈 #63) 미리보기 grid 건강: 판정된 셀(READY·충돌·고정) 비율 < min_ok_frac 또는 READY 0 → BD_GRID 실패
    "grid": {"min_ok_frac": 0.5},
    "run": {"parallel": 2, "memory_margin": 0.7},
    "solve": {"reaction_warn": 0.01},
    "boundary": {"fastener_warn_mm": 10.0, "load_warn_mm": 20.0, "load_share_min": 0.2},
    # v0.23.2 지그 3D(esl_v0232_fixes.md §4.2): 지그 계산된 스터디의 3D 비교에 지그 응답 변위장, tie 마커 최대 수(표시만)
    # v0.24.5(esl_validate_tiers.md §12 — 사용자 2026-11-24 "강성스터디랑 esl계산에서도 제외"): 경계력·내력 기본 끔(새 스터디 계산 0 —
    # pydantic BeadDoeBforceCfg·yaml 2개 거울은 백엔드). true 로 되돌리면 v0.24.4 동작
    "bforce": {"enabled": False, "grades": ["full", "contact"], "view3d": True},  # v0.24.0 경계력 ESL(esl_bforce.md §9) — 사용 등급(접촉력 전용)·3D
    "fint": {"enabled": False, "grades": ["fint"], "view3d": True},                # v0.24.0 내력 ESL(esl_fint.md §9) — 같은 블록 형식
    # v0.23.3 jig_diag = 지그 진단 3D·하중 정의 보기(esl_jig_view.md §6). v0.24.1 recon = 노드 힘 출처 기준 3D 재현 진단
    # (d000_<pe>_e<kk>/recon.json·recon.bin — 목표 sm_ref, esl_view3d_sources.md §5.2·§7)
    # v0.25.1 scene(esl_view3d_scene_legend.md §7.1 — D-0.25.1-VL-1·2·5·11, 해시·스냅샷 밖 보기 설정): 3D 비교 대상 × 전 낙하 씬 묶음
    # post/view3d_scene/·post/scene_view.json(enabled 끔 = v0.25.0 파일 집합), max_mb 스터디당 추정 한도(0 = 없음), diff_cell_h_mult 차이
    # 격자 셀 = max(rank.jig_grid.cell_mm, 이 값 × 안 메시 변 길이 중앙값). pydantic BeadDoeView3dSceneCfg·yaml 2개 거울(같은 이름·값)
    # v0.25.2 jig_force_marks_max(esl_tstar_manual_jig_force.md §4.3 — 해시 밖): 3D 강제·못 붙인 체결부 표식 상한(넘으면 먼 순)
    "view3d": {"top_k": 3, "jig": True, "jig_support_max": 64, "jig_diag": True, "jig_tie_gap_mm": 5.0, "regen_keep_backups": 1,
               "recon": True, "scene": {"enabled": True, "max_mb": 1024, "diff_cell_h_mult": 2.0}, "jig_force_marks_max": 512},
    # v0.10.0 §11.4 ESL별 개선 지표: '변화 없음' 허용치(③ 은 max(이 값, noise_floor)), 순위 행에 per_esl 을 넣는 상한(안 수 × ESL 수)
    # v0.20.0 강성 지표(esl_stiffness_metric.md §6 — pydantic BeadDoeRankCfg·두 yaml 거울). metric·lin_form·lin_valid·
    # imbalance_warn 은 새 스터디 스냅샷 doe.rank 로만 쓰임 — 스냅샷에 키 없는 옛 스터디 = solve(바이트 동일).
    # metric 기본 solve(재풀이 C — 2026-11-13 사용자 결정 D-0.20.0-SM-11), lin(ritz|taylor) 은 선택·보조 열
    # v0.23.0 지그 순위(esl_jig_rank.md §6): metric 기본 jig(새 스터디), rank.jig = 새 스냅샷 doe.rank.jig 로 고정되는 지그 설정
    # v0.24.4: rank.jig 값 = esl.mech.jig.JIG_DEFAULTS 의 같은 이름 값(거울 — 시험 test_jig_move 가 같음 확인. esl.doe 가 scipy 를
    # 끌어오지 않게 import 대신 거울). 새 키 9개(JIG_NEW_KEYS — 세 방식·tie 구속 성분·법선·3-2-1 면내·스프링)는 pydantic·yaml 2개와
    # 함께 같은 이름·값(P2b 통합). 옛 스냅샷(키 없음) = LEGACY_ABSENT 동작, 해시 = HASH_EXCLUDE_V0244 밖의 새 키만 해시 안
    "rank": {"ratio_tol": 1e-6, "per_esl_inline_max": 2000, "metric": "jig", "lin_form": "ritz", "lin_valid": 0.3,
             "imbalance_warn": 0.02,
             # v0.24.0 보완(esl_fint.md §6.2): 보조 지표 umax(평가 영역) — 새 스냅샷 doe.rank.eval_region 으로 고정(옛 스냅샷 = 없음)
             "eval_region": "part", "eval_free_edge_mm": 10.0, "eval_boxes": [],
             "jig": {"enabled": True, "fix_kinds": ["INTER_TYPE2_SECONDARY", "INTER_TYPE2_MAIN"], "contact_gap_mm": 2.0,
                     "knn": 8, "chunk_nodes": 65536, "max_surf_tris": 20000000, "max_regions": 8, "min_regions": 2,
                     "min_region_nodes": 3, "min_region_area_mm2": 25.0, "patch_count": 6, "body_force": True,
                     "basis_tangential": True, "n_modes": 4, "rho_t_mm3": 7.85e-9, "modes_sigma": 0.0, "modes_tol": 1e-8,
                     "modes_maxiter": 2000, "modes_ref321": False, "w_inplane": 0.1, "reg_force": 1e-3, "reg_modes": 0.0,
                     "ridge": 1e-8, "active_tol": 1e-3, "mac_min": 0.9, "umax_err_max": 0.2, "tie_rel_warn": 0.1,
                     "cancel_warn": 0.5, "work_eff_min": 0.05, "tie_spread_min": 0.02,
                     "tie_dofs": "normal", "methods": ["prescribed", "spring"], "normal_kink_deg": 45.0,   # v0.24.5 fixed 제외(§12)
                     "aux321_dup_deg": 10.0, "aux_reaction_warn": 0.05, "spring_k_mode": "auto", "spring_alpha": 0.01,
                     "spring_k_value": None, "spring_alpha_scan": []},
             # v0.24.8 JG(esl_jig_grid_map.md §7.1 — pydantic BeadDoeRankJigGridCfg·yaml 2개 거울): 다른 메시 강성 스터디(④·옛 ③)의
             # 지그 ESL = Case 지그를 cell_mm 공통 격자로 형상마다 매핑. 해시 밖 = grid_map.HASH_EXCLUDE(경고 임계·conv_mm·noise_floor_min·메시 차이 표시 판정 3키)
             "jig_grid": {"enabled": True, "cell_mm": 3.0, "conv_mm": [5.0, 10.0], "tie_capture_rel": 0.25,
                          "tie_snap_rel": 0.75, "tie_normal_deg": 30.0, "tie_miss_frac_max": 0.1, "sample_nbr": 1,
                          "sample_normal_deg": 45.0, "area_ratio_warn": 2.0, "conv_warn": 0.05, "frame_shift_warn": 0.5,
                          "load_resid_warn": 1.0e-6, "noise_floor_min": 0.03,
                          # v0.24.8 fix(D-0.24.8-JG-23): 기준 d000 과 형상의 메시(변 길이 중앙값 h 비·삼각 비율 차)가 다르면 격자 순위
                          # noise_floor 를 noise_floor_mismatch 이상으로(표시 판정 — 해시 밖)
                          "noise_floor_mismatch": 0.05, "mesh_h_ratio_warn": 1.25, "mesh_tri_frac_warn": 0.2,
                          # v0.25.2(esl_tstar_manual_jig_force.md §3.6·§8.1 — pydantic BeadDoeRankJigGridForceCfg·yaml 2개 거울): 체결부 아닌
                          # 곳 강제 부여(snap 뒤에도 0 인 묶음 — 거리 무관, 해시 안·새 스냅샷만, 옛 스냅샷 = 끔 grid_map.LEGACY_ABSENT),
                          # max_dist_mm null = 한도 없음(관리자 선택), normal_deg 90 = 법선 조건 없음. 먼 강제 표시 임계(해시 밖 — HASH_EXCLUDE)
                          "tie_force": {"enabled": True, "max_dist_mm": None, "normal_deg": 90.0},
                          "tie_force_far_warn_mm": 10.0}},
    # v0.24.4 Case ③ 지그 3방식(esl_jig_case.md §5.1·§11): 워커가 ESL 단계 전에 tie(paicad fixed-scan)를 Case 폴더에 준비.
    # enabled false = 준비 호출 0, timeout_s null = bead_doe.paicad.timeout_s.fixed_scan(pydantic BeadDoeCaseJigCfg·yaml 2개 거울)
    "case_jig": {"enabled": True, "timeout_s": None},
    "settings_cache_s": 300,
    # v0.24.4 P3 하위 작업(스터디) 하중 출처 기본값(esl_jig_case.md §9·§11 — pydantic BeadDoeCfg·yaml 2개 거울). null = 지금 동작
    # (rank.metric → metric_effective). 화면 안내용 설정 — 요청에 load_source 가 없으면 서버는 이 값을 적용하지 않는다(스냅샷·해시 불변)
    "load_source_default": None,
    # v0.14.0 ④ 형상 직접 비교(esl_step_compare.md §4): mesh = bead_doe.mesh 를 키별 덮어씀(SC-D-5 — 낙하 메시 기준 3 mm,
    # 곡률 끔, 최소 0.8 h, 경계 확장 끔, OCC 작은 모서리·면 정리). 형상 frame 정렬 허용(SC-D-7b).
    # 이슈 #53(Radioss Ch/R 3 mm BatchMesher param·criteria, docs/reference/radioss_chr_3mm_batchmesh.md) 근사:
    # element_size 3 → size_mm, min length good 2.4 → min_size_factor 0.8, feature_angle 10(기록 — gmsh OCC 가져오기에 대응 옵션
    # 없음), holes table → defeature, criteria → quality(기준별 warn·fail, Fail 비율 상한 max_fail_ratio — 경고만).
    "compare": {"enabled": True, "max_shapes": 20, "total_max_mb": 1000, "align_tol": 0.05, "align_deg": 5.0,
                "min_ready_shapes": 1,   # v0.17.4 C2-D-41 BD_MESH0 성공에 필요한 비교 형상 READY 수(0 = 안 막음)
                # v0.25.2 판 앞뒷면 두 장 경고(esl_tstar_manual_jig_force.md §4.4 — 해시·스냅샷 밖, 경고만): esl.mesh.double_sheet
                "double_sheet": {"enabled": True, "gap_min_t": 0.3, "gap_max_t": 3.0, "normal_deg": 15.0, "frac_warn": 0.5,
                                 "sample_max": 2000},
                "mesh": {"size_mm": 3.0, "curvature_n": 0, "min_size_factor": 0.8, "extend_from_boundary": 0,
                         "occ_fix_small": 1, "feature_angle": 10.0,
                         "occ_import_labels": 0,   # v0.16.3 C2-D-31 STEP 라벨 안 읽음(수천 면 STEP 가져오기 초선형 시간 회피)
                         # v0.14.1 면 단위 폴백: 2D 메싱이 실패한 면만 algorithms 순서(6 Frontal-Delaunay → 5 Delaunay →
                         # 1 MeshAdapt)로 재시도, relax 면 그 면의 작은 형상 처리·구멍 둘레 분할을 풀고 다시. 면 max_faces 개 초과 → 실패
                         # v0.15.1 형상 폴백(이슈 #53 Sphere 면 — 극점 퇴화 모서리를 OCC 정리가 지워 2D 알고리즘으로는 안 됨):
                         # order = 단계 묶음 순서(빼면 끔), periodic_types 면은 periodic_order. nofix = OCC 정리 없이(scopes: face = 그 면만
                         # 정리 없이 다시 가져와 대체 — bbox ± bbox_tol·같은 면 종류·넓이 ± area_rtol(상대) 후보가 1개일 때만,
                         # all = 세션 전체 정리·봉합 끔 — 둘 다 품질 오류면 다음 단계). split = bbox 중심 평면 planes 개로
                         # 나눔, fill = 경계 고리 BSpline 채움(안쪽 (points−1)² 점 통과, 편차 ≤ tol_factor × h), small = 넓이 <
                         # area_mm2 면을 경계만으로 채움(편차 ≤ tol_factor × h)
                         "fallback": {"enabled": True, "algorithms": [6, 5, 1], "relax": True, "max_faces": 20,
                                      "order": ["algorithms", "relax", "split", "fill", "small"],
                                      "periodic_types": ["Sphere"],
                                      "periodic_order": ["nofix", "split", "fill", "small", "algorithms", "relax"],
                                      "nofix": {"scopes": ["face", "all"], "bbox_tol": 1e-2, "area_rtol": 1e-2,
                                                "area_grow_max": 1000.0},   # v0.17.4 C2-D-38
                                      "split": {"planes": 2}, "fill": {"tol_factor": 0.5, "points": 8, "samples": 10},
                                      "small": {"area_mm2": 50.27, "tol_factor": 1.0, "samples": 10}},
                         # v0.16.0 메시 방식(esl_compare_mesh_options.md C2-D-9·18): auto = ladder 를 차례로(첫 성공에서 멈춤)
                         # v0.16.1 defeature = 작은 형상 억제 단계(esl_select_relax.md SR-D-16 — 세분화 뒤·재메시 앞)
                         # v0.16.3(C2-D-26~28): mode += freeform(cad 없이 freeform → tria), 사다리 기본 = 세분화 뒤 freeform(CAD 면
                         # 경계 무시 이산 재메시) → defeature(freeform 충실도 실패 때만) → tria(OCC 삼각형 폴백). remesh 는 예전 사다리용
                         "mode": "auto", "ladder": ["cad", "refine_local", "refine_global", "freeform", "defeature", "tria"],
                         "keep_tries": False,    # true = 사다리 시도 폴더 try_<n>/ 모두 남김(false = 실패 시 마지막 시도만)
                         # v0.16.3 C2-D-27 면 실패(특정 CAD 면을 못 메시함) 판정: 실패 면 종류 ∈ types 또는 gmsh 문구에 patterns →
                         # skip 단계(요소 크기를 줄여도 안 풀림)를 건너뜀
                         "face_fail": {"enabled": True, "types": ["Sphere"],
                                       "patterns": ["periodic surface", "closed loop", "degenerate"],
                                       "skip": ["refine_local", "refine_global"]},
                         # v0.17.4 C2-D-32 cad_relaxed: cad 첫 세션이 면 실패면 면 폴백(세션마다 STEP 재가져오기) 전에 모델 전체를
                         # ③ 옵션(OCC 정리 끔·곡률·최소 크기 = bead_doe.mesh 기본)으로 1세션 다시 — 품질 오류 없음·충실도(remesh.fidelity
                         # fail_mm) 이내면 채택(MESH_CAD_RELAXED). cad 가 시간 초과로 끝났고 면 실패로 판정되면 부모가 같은 시도를 1회
                         # v0.18.2 C2-D-45 isolate = cad 자식 안에서 돌리지 않고 부모가 자기 하위 프로세스·자기 제한(timeout_s, null =
                         # mesh.timeout_s)으로(cad 몫의 감시 타이머가 후처리를 끊던 문제), fidelity_samples = 충실도 표본 상한(양방향 각각)
                         "cad_relaxed": {"enabled": True, "occ_fix_small": 0, "curvature_n": 12, "min_size_factor": 0.2,
                                         "defeature": False, "fidelity": True, "isolate": True, "timeout_s": 900.0,
                                         "fidelity_samples": 20000},
                         # v0.17.4 C2-D-33 대형 모델: STEP 면 > large_faces 또는 large.periodic_types 면 있음 → 면 폴백 세션 상한·
                         # cad 몫(refine.total_timeout_s 비율) 줄임(뒤 freeform·tria 몫 확보)
                         "large_faces": 1000,
                         "large": {"periodic_types": ["Sphere"], "fallback_sessions": 3, "cad_share": 0.15,
                                   # v0.18.2 C2-D-46 대형 모델 tria 시도 제한(null = compare.tria.timeout_s) — 남은 예산 안에서
                                   "tria_timeout_s": 900.0},
                         # v0.17.4 C2-D-34 cad 자식 제한 = spawn 제한 − child_margin_s(제한의 10 % 이하) — 자식이 먼저 끝나
                         # mesh_error.json(실패 면 기록)을 씀
                         "child_margin_s": 30.0,
                         "heartbeat_s": 60.0},     # v0.17.4 C2-D-39 하위 프로세스 대기 중 단계 로그 진행 줄 간격
                # v0.16.0 삼각형 재메시(C2-D-11~14 — esl.doe.mesh_remesh)
                "remesh": {"enabled": True, "feature_angle_deg": 30.0, "curve_angle_deg": 60.0,
                           "linear_deflection_mm": 0.05, "angular_deflection_deg": 5.0, "merge_tol_mm": 0.001,
                           "stl_max_tris": 5000000, "algorithms": [6, 5, 1], "recombine": True, "keep_stl": False,
                           "timeout_s": None,
                           # warn_rel_cad(v0.16.1 SR-D-27): 경고 = max(warn_mm, warn_rel_cad × cad 메시 현 편차 추정), 0 = 절대만
                           "fidelity": {"warn_mm": 0.3, "fail_mm": 1.5, "samples_max": 200000, "warn_rel_cad": 2.0}},
                # v0.16.3 freeform(C2-D-26): remesh 설정(특징각·곡선각·편차·알고리즘·충실도)을 그대로 쓰되 CAD 단계 구멍 메움 없이
                # (hole_fill false) — 크기 h × small_hole_factor 보다 작은 구멍은 '번질 수 있음'으로 셈(MESH_FREEFORM)
                "freeform": {"enabled": True, "hole_fill": False, "small_hole_factor": 1.0, "timeout_s": None,
                             # v0.17.4 C2-D-42 freeform 삼각화 편차(null = remesh 값): 각 5° 는 곡면이 많은 STEP 에서 삼각형이 폭증
                             # (합성 105 면 26만 개·분류 36 s, 1915 면 메모리 초과) → 20°(3.8만 개·1.6 s), 선 편차는 remesh 값
                             "linear_deflection_mm": None, "angular_deflection_deg": 20.0,
                             # v0.18.2 C2-D-44 이산 면 구성: occ_faces = OCC 면마다 이산 면(공유 경계 = OCC 모서리, 면 분류 없음 —
                             # 비다양체 모서리 허용, 실패 시 classify 로), classify = v0.18.1(삼각화 1개 → classifySurfaces 특징각 분류)
                             "surfaces": "occ_faces"},
                # v0.16.3 OCC 삼각형 폴백(C2-D-28 — esl.doe.mesh_tria): BRepMesh 편차 = deflection_factor × h, 긴 변 > split_factor × h
                # 적합 분할, 같은 평면(coplanar_deg) 안 Delaunay 뒤집기 flip_passes 번
                "tria": {"enabled": True, "deflection_factor": 0.3, "angular_deflection_deg": 45.0, "merge_tol_mm": 0.01,
                         "split_factor": 1.333, "max_split_iters": 24, "max_tris": 2000000, "coplanar_deg": 1.0,
                         "flip_passes": 6, "collapse_factor": 0.6, "collapse_passes": 6, "collapse_deg": 20.0, "smooth_rounds": 4, "smooth_iters": 5, "allow_missing_faces": True, "timeout_s": 300},
                # v0.16.0 메시 입력(C2-D-2~8 — esl.doe.mesh_input)
                "mesh_input": {"enabled": True, "formats": [".rad", ".inc"], "max_mb": 500, "include": True,
                               "max_include_depth": 8, "size_warn_ratio": 1.5,
                               "diag": {"enabled": True, "feature_angle_deg": 30.0}},   # v0.16.1 SR-D-24(보고만, 해시 제외)
                # v0.16.0 세분화 폴백(C2-D-18~24 — esl.doe.mesh_refine)
                # v0.16.3 C2-D-29 stage_share = 단계마다 total_timeout_s 의 몫(뒤 단계 몫은 앞 단계가 못 씀), min_attempt_s = 남은 몫이
                # 이보다 작으면 시도하지 않음(stage_time)
                "refine": {"enabled": True, "min_size_mm": 0.5, "max_elems": 600000, "total_timeout_s": 3600,
                           "stage_share": {"cad": 0.3, "refine_local": 0.1, "refine_global": 0.1, "freeform": 0.2,
                                           "defeature": 0.15, "remesh": 0.2, "tria": 0.15},
                           "min_attempt_s": 5.0,
                           "elem_per_h2": 1.0, "local": {"factors": [0.75, 0.5, 0.33], "neighbor_rings": 1, "max_faces": 20},
                           "global": {"factors": [0.8, 0.667]},
                           "convergence": {"enabled": True, "tol": None, "same_h_baseline": False}},
                # enabled·min_hole_area_mm2·hole_elems·hole_r_mm = cad 단계(v0.14.1 holes). min_bead_height_mm 와 아래 v0.16.1 키 =
                # defeature 단계(SR-D-17 — BatchMesher holes·flanged_suppr·beads_suppression 근사, profile 해시 제외 SR-D-21b)
                "defeature": {"enabled": True, "min_hole_area_mm2": 50.27, "hole_elems": 6, "hole_r_mm": [4.0, 30.0],
                              "min_bead_height_mm": 2.0,
                              "kinds": ["flange", "hole", "slot", "bead", "fillet", "narrow"], "hole_max_d_mm": 8.0,
                              "slot_max_w_mm": 1.9, "slot_max_l_mm": 14.0, "flange_max_h_mm": 1.5,
                              "fillet_max_r_mm": 1.5, "narrow_w_factor": 0.4, "feature_max_mm": 40.0,
                              "plane_tol_mm": 0.01, "compound": True, "region_pad_factor": 1.0, "max_features": 2000,
                              "list_max": 500},
                "quality": {"max_fail_ratio": 0.01,
                            "min_length": {"warn": 1.8, "fail": 1.2}, "max_length": {"warn": 4.5, "fail": 5.25},
                            "aspect": {"warn": 4.4, "fail": 5.0}, "warpage": {"warn": 13.0, "fail": 15.0},
                            "skew": {"warn": 34.0, "fail": 40.0}, "jacobian": {"warn": 0.7, "fail": 0.6},
                            "quad_min_angle": {"warn": 46.0, "fail": 40.0}, "quad_max_angle": {"warn": 134.0, "fail": 140.0},
                            "tria_min_angle": {"warn": 34.0, "fail": 30.0}, "tria_max_angle": {"warn": 112.0, "fail": 120.0},
                            "tria_pct": {"warn": 10.0, "fail": 15.0}},
                # v0.20.0 ④ 전용 하중 전달 키(esl_load_transfer.md §13.6 — 지지 이전 LT-7·평가 영역 LT-8, pydantic
                # BeadDoeCompareLoadTransferCfg·두 yaml 거울). 공통 키(method·work·diag …)는 최상위 load_transfer
                "load_transfer": {"support": "transfer", "support_tol_mm": None,
                                  "region": {"mode": "auto", "pad_mm": None, "min_frac": 0.5}}},
    # v0.20.0 하중 전달 — 모든 모드 ①②③④ 공통(esl_load_transfer.md §13.6 LT-19, pydantic BeadDoeLoadTransferCfg·두 yaml
    # 거울). 새 스터디 스냅샷(doe.load_transfer)에만 쓰임 — 스냅샷에 키 없는 옛 스터디 = 각 모드 지금 경로(legacy)
    "load_transfer": {"method": "work", "cell_size_mm": None, "cell_choices_mm": [None, 10.0, 5.0, 3.0],
                      "cell_min_mm": 3.0,
                      # far_*: proj_tol 초과(먼 노드) 하중 비 — 진단·경고(LT_FAR_NODES)만(far_fail_frac 는 거울 호환용, 판정에
                      # 안 씀). 실패(FAILED_SIZE·BASELINE_FAILED LT_TRANSFER_FAILED) = 배치 오류 판정: fail_dist_mm 초과 노드의
                      # 하중 비 > fail_frac(2026-11-13 메인 결정 — 비드 깊이 차 수 mm 는 정상)
                      "work": {"knn": 8, "proj_tol_mm": 3.0, "newton_iter": 10, "far_warn_frac": 0.01,
                               "far_fail_frac": 0.2, "fail_dist_mm": 20.0, "fail_frac": 0.2},
                      "diag": {"enabled": True, "alt": True, "alt_cell_size_mm": 3.0, "alt_designs": "auto",
                               "cell_sweep_mm": [None, 10.0, 5.0, 3.0]}},
    # v0.21.0 BEAD_SHAPE(esl_bead_shape_v021.md §6) — 비드 형상 규칙(W 구간별·range guard·cad 완화 직행·품질 순위 경고). 새 스터디
    # 스냅샷(doe.shape_rules)에만 쓰임(키 없는 옛 스터디 = v0.20.0 동작). 기존 해시 대상 절을 건드리지 않는 최상위 새 절
    # (pydantic BeadDoeShapeRulesCfg·두 yaml 거울 — 같은 이름). flip_deg 는 select.quality.flip_deg 를 해석 때 복사
    "shape_rules": {"enabled": True, "w_partial": True,
                    "range_guard": {"enabled": True, "jac_min": 0.3, "tria_angle_min_deg": 10.0, "area_ratio_min": 0.2,
                                    "max_new_fail_ratio": None, "steps": 5, "min_keep_frac": 0.25,
                                    "combo": {"enabled": True, "full_max_vars": 4, "samples": 16, "max_group": 8},
                                    "budget": {"prep_timeout_s": 180, "matrix_timeout_s": 60, "max_evals": 4000,
                                               "max_vars": 120}},
                    "mesh_route": {"relaxed_direct": {"enabled": True, "min_faces": 1500, "min_step_mb": None},
                                   "rank_quality": {"fail_ratio": 0.10, "tria_pct": None}}},
    # v0.24.7 DM(esl_bead_depth_mode.md §5.2) — 새 select 스터디의 비드 깊이 단면 동작(스냅샷 params.doe.depth_section 에 고정,
    # 키 없는 옛 스냅샷 = esl.morph.section.LEGACY_DEPTH_SECTION). 최상위 새 키(해시 대상 절 불변) — pydantic·두 yaml 거울
    "depth_section": "floor_fixed",
    "depth_section_rules": {"theta_min_deg": 15.0, "theta_spread_deg": 5.0, "one_side_min_nodes": 3,
                            "entry_smooth_rel": 3.0, "entry_gap_rel": 0.5},   # v0.24.7 DM-30·31 DF 입구 평활·이웃 간격
    # v0.24.9 PU(esl_bead_pos_u.md §3 — pydantic·두 yaml 거울, 같은 이름): 위치 변수 U(그래프 비드, 공칭 0 mm — 새 select 그래프
    # 스터디 스냅샷 doe.pos_u 에만 복사, 키 없는 옛 스냅샷 = U 행 없음) · 하중 공간 고정(U 변수가 있는 스터디만 spatial — 스냅샷
    # doe.load_follow{schema, cell_mm}; noise_floor_min 은 해시 밖·설정값으로 읽음)
    "pos_u": {"enabled": True, "range_rel": 0.25, "max_rel": 0.5, "gap_rel": 0.5, "hold_frac_max": 0.2,
              "sat_ratio_min": 0.9},     # v0.24.9 INT-7: range guard U 포화 판정(실제/요청 이동 비) — 해시 밖(보고만)
    "load_follow": {"cell_mm": 3.0, "noise_floor_min": 0.01},
    # v0.25.0 VB(esl_virtual_bead.md §7.1 — pydantic BeadDoeVirtualBeadCfg·두 yaml 거울, 같은 이름): 가상 비드("추가 비드", 변수 종류
    # A — 공칭 0 = 지금 형상). 새 select 그래프 스터디 스냅샷 doe.virtual_bead{schema 1, 해시 안 키}에만 복사(블록 없는 옛 스터디 = VB_SCOPE).
    # 해시 안: min_wall_elems·margin_mm·theta_default_deg·theta_range_deg·warp_max_deg, 밖: enabled·max_count·d_max_limit_mm·default_on·
    # preview_max_nodes
    # 개정 2(§19): theta_range_deg [15, 60](상한 ≤ select.quality.flip_deg — 어기면 CONFIG_INVALID VB_THETA_FLIP),
    # r_default_h_mult(r 생략 = min(배수·h, r_cap), 해시 안), warp_max_deg = 정보(VB_WARP_INFO) 세는 기준
    "virtual_bead": {"enabled": True, "max_count": 4, "min_wall_elems": 2.0, "margin_mm": 3.0, "theta_default_deg": 45.0,
                     "theta_range_deg": [15.0, 60.0], "d_max_limit_mm": 30.0, "default_on": True, "warp_max_deg": 15.0,
                     "preview_max_nodes": 50000, "r_default_h_mult": 1.0},
    # v0.22.0 REDROP(esl_redrop_bundle.md §6) — 재낙하 입력 묶음 받기(pydantic BeadDoeRedropCfg·두 yaml 거울 — 같은 이름)
    "redrop": {"enabled": True, "name_max_chars": 40, "tmp_ttl_s": 3600, "base_coord_tol_mm": 0.0},
    # v0.15.0 비드 직접 선택(esl_bead_select.md §10). quality 의 기준값은 compare.quality 한 곳(복제 없음) —
    # 여기에는 차단 상한·뒤집힘 각만(백엔드 BeadDoeSelectCfg 거울 — 계약 없이 키 추가 금지).
    # v0.16.1(esl_select_relax.md §4.4): fixed_policy·quality.fail_policy = warn(경고만, 뒤집힘만 제외) | skip(v0.16.0 동작),
    # range.*_max_rel = feasible 상한(SR-D-10), island.max_mm = 섬 평면 bbox 대각 상한(§5.2), hold = 체결 구멍 둘레 고정 링·블렌딩
    # (SR-D-9). 이 키들은 기본값이면 이어하기 해시에서 빠진다(bead_select.HASH_NEW_KEYS_V0161).
    "select": {"enabled": True, "feature_angle_deg": 15.0, "max_beads": 20, "max_tiers": 6, "max_selection_kb": 4096,
               "normal_radius_mm": 10.0, "plane_rms_mm": 2.0, "plate_tol_mm": 1.0, "level_eps_mm": 0.5,
               "slope_max_mm": 80.0, "fixed_tol_mm": 0.01, "fixed_policy": "warn",
               "cross_bead_policy": "warn", "cross_bead_tol_mm": 0.1,          # SR-D-38 다른 선택 비드 침범(warn | skip)
               "width": {"floor_follow": 1, "knn": 8, "end_ratio": 2.0},   # end_ratio = bead_select.WIDTH_END_RATIO(§5.7)
               "blend": {"min_mm": 15.0, "max_mm": 200.0, "k": 8.0, "fixed_margin_mm": 3.0},
               "range": {"depth_rel": 0.3, "width_rel": 0.2, "min_step_mm": 1.0, "depth_max_rel": 1.0,
                         "width_max_rel": 0.6, "width_floor_q": 0.25, "check_steps": 5, "combo_samples": 16},
               # SR-D-40 요소별 극단값(QUALITY_WARN) · SR-D-37 비드 안 비선택 피처 왜곡(FAILED_MESH)
               "quality": {"max_fail_ratio": 0.01, "flip_deg": 60.0, "fail_policy": "warn", "rot_warn_deg": 45.0,
                           "area_ratio_min": 0.2, "distort_rel": 0.25, "distort_min_mm": 0.1},
               "island": {"max_mm": 40.0, "ring_frac": 0.9}, "hold": {"ring_mm": 3.0, "blend_mm": 8.0},
               # v0.16.2 AD-D-7 구멍 건너 잇기 상한(등가 지름 mm — 넘으면 SELECT_BRIDGE_SKIPPED, HASH_NEW_KEYS_V0162)
               "hole": {"bridge_max_mm": 20.0},
               # v0.16.2 AD-D-12 자동 탐지 seed 사면 힌트(paicad flank 대비 상대 차 > 이 값 → info AUTO_SLOPE_DIFF, 보고만 — 해시 제외)
               "auto": {"slope_diff_rel": 0.2},
               "thumb": {"w": 320, "h": 240, "supersample": 2, "view": "auto", "tilt_deg": 25.0, "margin": 1.15,
                         "ambient": 0.35},
               "derive_cache_n": 8, "derive_timeout_s": 20,
               # v0.17.0 BEADGRAPH(esl_beadgraph.md §5.5) 공통 분류기 beadgraph 설정 — 기본값이면 해시 제외(HASH_NEW_KEYS_V0170).
               # 패키지 beadgraph.DEFAULTS 와 같은 값(V-BG-14), esl 은 항상 이 절 전체를 넘긴다. island.max_mm 60 = 그래프 경로·
               # schema 2 elems 비드만(schema 1 은 위 island.max_mm 40 그대로 — O-BG-1).
               "graph": {"enabled": True, "feature_angle_deg": 10.0, "level_tol_mm": 0.3, "min_floor_area_mm2": 12.0,
                         "root_free_frac": 0.2, "raster_mm": 1.0,
                         "island": {"max_mm": 60.0, "straddle_frac": 0.15},
                         "bead": {"max_width_mm": 80.0, "prune_k": 2.2, "bend_deg": 50.0, "width_jump": 0.35,
                                  "min_zone_mm": 12.0, "open_ext_mm": 90.0, "absorb_len_mm": 60.0},
                         "morph": {"ramp_k": 3.0, "outside_tol_mm": 1.0e-6, "achieved_tol_mm": 1.0e-6,
                                   "corner": {"area_ratio_min": 0.35, "shrink": 0.8, "iters": 40},
                                   "w_smooth_iters": 3},       # W 바깥 방향장 완화(꺾임·연결부 연속 — 구현 키, 계약 외 추가)
                         "sym_tol_mm": 0.5,
                         "limits": {"max_elems": 600000, "timeout_s": 180, "max_raster_px": 4000000}},
               # v0.18.0 STEP_GRAPH(esl_step_graph.md §4.3) — select_base step 스터디만 읽음. 해시: step 기준·기본값 아닐 때만
               # (bead_select.HASH_NEW_KEYS_V0180). 백엔드 BeadDoeSelectStepGraphCfg·config/*.example.yaml 거울.
               "step_graph": {"max_elems": 600000, "timeout_s": 300, "tria_warn_frac": 0.5, "tria_policy": "warn",
                              "fixed_transfer": {"enabled": True, "mode": "auto", "frame_min_holes": 5,
                                                 "frame_match_mm": None, "frame_resid_mm": None, "tol_mm": None,
                                                 "snap_mm": None},
                              "region": {"mode": "auto", "pad_mm": None, "min_frac": 0.5}}},
    # 계약에 숫자가 명시된 내부 상한(설정으로 바꿀 수 있게 키로 둠)
    "limits": {"max_json_mb": 64, "seed_max": 2 ** 32 - 1, "n_min": 2, "levels_min": 2, "cluster_k_max": 5,
               "ranking_report_rows": 20, "min_disp_range_mm": 1.0},
}

# 계약 §14 commands.paicad_* 기본값 거울(설정 commands 가 우선)
DEFAULT_COMMANDS: dict = {
    "paicad_version": ["{paicad}", "version", "--json"],
    "paicad_fixed_scan": ["{paicad}", "shell", "fixed-scan", "--assem-dir", "{assem_dir}", "--parts", "{parts}",
                          "--out-dir", "{out_dir}", "--options", "{options?}", "--threads", "{threads}"],
    "paicad_extract": ["{paicad}", "shell", "extract", "--cad", "{cad}", "--out-dir", "{out_dir}", "--assem-dir",
                       "{assem_dir?}", "--body-map", "{body_map?}", "--options", "{options?}", "--threads",
                       "{threads}"],
    "paicad_tag": ["{paicad}", "shell", "tag", "--cad", "{cad}", "--features", "{features}", "--assem-dir",
                   "{assem_dir}", "--fixed-dir", "{fixed_dir}", "--out-dir", "{out_dir}", "--body-map", "{body_map?}",
                   "--options", "{options?}", "--threads", "{threads}"],
    "paicad_grid": ["{paicad}", "shell", "view", "grid", "--cad", "{cad}", "--features", "{features}", "--cells",
                    "{cells}", "--thumb-options", "{thumb}", "--fixed-dir", "{fixed_dir}", "--out-dir", "{out_dir}",
                    "--options", "{options?}", "--threads", "{threads}"],
    "paicad_run": ["{paicad}", "shell", "run", "--cad", "{cad}", "--features", "{features}", "--values", "{values}",
                   "--assem-dir", "{assem_dir}", "--tag-dir", "{tag_dir}", "--fixed-dir", "{fixed_dir}",
                   "--update-dir", "{update_dir}", "--morph-dir", "{morph_dir}", "--check-dir", "{check_dir}",
                   "--out-files-dir", "{out_files_dir}", "--body-map", "{body_map?}", "--options", "{options?}",
                   "--threads", "{threads}"],
    "paicad_update": ["{paicad}", "shell", "update", "--cad", "{cad}", "--features", "{features}", "--values",
                      "{values}", "--out-dir", "{out_dir}", "--options", "{options?}", "--threads", "{threads}"],
}


def _deep_merge(base: dict, over: dict | None) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def settings(cfg: dict | None = None) -> dict:
    """설정 dict(전체 설정 또는 ``bead_doe`` 절) → 기본값 위에 합친 bead_doe 설정.

    전체 설정에 ``bead_doe`` 절이 없으면 enabled False(계약 §14 "섹션 없으면 enabled: false")."""
    if cfg is None:
        return copy.deepcopy(DEFAULTS)
    if not isinstance(cfg, dict):
        raise EslError("CONFIG_INVALID", "bead_doe 설정은 매핑이어야 함")
    if "bead_doe" in cfg:
        sect = cfg["bead_doe"]
        if sect is None:
            return copy.deepcopy(DEFAULTS)
        if not isinstance(sect, dict):
            raise EslError("CONFIG_INVALID", "bead_doe 절은 매핑이어야 함")
        return check_v0252(check_view3d_scene(check_virtual_bead(_deep_merge(DEFAULTS, sect))))
    if any(k in cfg for k in ("opt_run", "commands", "upload", "worker")):
        return copy.deepcopy(DEFAULTS)              # 전체 설정인데 bead_doe 절 없음 → 비활성
    return check_v0252(check_view3d_scene(check_virtual_bead(_deep_merge(DEFAULTS, cfg))))


def _num_ok(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def check_tie_force(tf, where: str = "rank.jig_grid.tie_force") -> dict:
    """v0.25.2 §3.6 강제 부여 블록 검증(설정·스냅샷 공용 — pydantic BeadDoeRankJigGridForceCfg 와 같은 범위): {enabled bool,
    max_dist_mm null 또는 > 0, normal_deg (0, 90]}. 빠진 키 = DEFAULTS. 어기면 CONFIG_INVALID. 반환 = 채운 사본."""
    if not isinstance(tf, dict):
        raise EslError("CONFIG_INVALID", f"{where} 는 매핑이어야 함 (값 {tf!r})")
    unk = sorted(set(tf) - set(DEFAULTS["rank"]["jig_grid"]["tie_force"]))
    if unk:
        raise EslError("CONFIG_INVALID", f"{where}: 알 수 없는 키 {unk}")
    out = {**DEFAULTS["rank"]["jig_grid"]["tie_force"], **tf}
    if not isinstance(out["enabled"], bool):
        raise EslError("CONFIG_INVALID", f"{where}.enabled 는 true|false (값 {out['enabled']!r})")
    md = out["max_dist_mm"]
    if md is not None and not (_num_ok(md) and float(md) > 0):
        raise EslError("CONFIG_INVALID", f"{where}.max_dist_mm 는 null 또는 > 0 (값 {md!r})")
    nd = out["normal_deg"]
    if not (_num_ok(nd) and 0.0 < float(nd) <= 90.0):
        raise EslError("CONFIG_INVALID", f"{where}.normal_deg ∉ (0, 90] (값 {nd!r})")
    return {"enabled": out["enabled"], "max_dist_mm": None if md is None else float(md), "normal_deg": float(nd)}


DOUBLE_SHEET_RANGES = {"gap_min_t": (0.0, None), "gap_max_t": (0.0, None), "normal_deg": (0.0, 90.0), "frac_warn": (0.0, 1.0)}


def check_v0252(st: dict) -> dict:
    """v0.25.2 §8.1 설정 범위: rank.jig_grid.tie_force(check_tie_force)·tie_force_far_warn_mm > 0, view3d.jig_force_marks_max 정수 ≥ 1,
    compare.double_sheet{enabled bool, gap_min_t > 0, gap_max_t > gap_min_t, normal_deg (0, 90), frac_warn (0, 1], sample_max 정수 ≥ 1}.
    어기면 CONFIG_INVALID. 블록이 없으면(옛 설정 사본) 그대로."""
    if not isinstance(st, dict):
        return st
    jg = (st.get("rank") or {}).get("jig_grid") if isinstance(st.get("rank"), dict) else None
    if isinstance(jg, dict):
        if "tie_force" in jg:
            jg["tie_force"] = check_tie_force(jg["tie_force"])
        fw = jg.get("tie_force_far_warn_mm")
        if "tie_force_far_warn_mm" in jg and not (_num_ok(fw) and float(fw) > 0):
            raise EslError("CONFIG_INVALID", f"rank.jig_grid.tie_force_far_warn_mm > 0 (값 {fw!r})")
    v3 = st.get("view3d")
    if isinstance(v3, dict) and "jig_force_marks_max" in v3:
        mm = v3["jig_force_marks_max"]
        if isinstance(mm, bool) or not isinstance(mm, int) or mm < 1:
            raise EslError("CONFIG_INVALID", f"view3d.jig_force_marks_max 는 정수 ≥ 1 (값 {mm!r})")
    ds = (st.get("compare") or {}).get("double_sheet") if isinstance(st.get("compare"), dict) else None
    if ds is not None:
        if not isinstance(ds, dict) or not isinstance(ds.get("enabled"), bool):
            raise EslError("CONFIG_INVALID", "compare.double_sheet.enabled 는 true|false")
        for k, (lo, hi) in DOUBLE_SHEET_RANGES.items():
            v = ds.get(k)
            if not _num_ok(v) or float(v) <= lo or (hi is not None and float(v) > hi) or (k == "normal_deg" and float(v) >= 90.0):
                raise EslError("CONFIG_INVALID", f"compare.double_sheet.{k} 범위 밖 (값 {v!r})")
        if float(ds["gap_max_t"]) <= float(ds["gap_min_t"]):
            raise EslError("CONFIG_INVALID", "compare.double_sheet.gap_max_t ≤ gap_min_t")
        sm = ds.get("sample_max")
        if isinstance(sm, bool) or not isinstance(sm, int) or sm < 1:
            raise EslError("CONFIG_INVALID", f"compare.double_sheet.sample_max 는 정수 ≥ 1 (값 {sm!r})")
    return st


# v0.25.1 view3d.scene 범위(계약 §7.1 표 — pydantic BeadDoeView3dSceneCfg 와 같은 값): 키 → (하한, 상한)
VIEW3D_SCENE_RANGES = {"max_mb": (0.0, 65536.0), "diff_cell_h_mult": (0.5, 8.0)}


def check_view3d_scene(st: dict) -> dict:
    """v0.25.1 §7.1 설정 검증: view3d.scene{enabled bool, max_mb 0..65536, diff_cell_h_mult 0.5..8} — 어기면 CONFIG_INVALID
    (detail {key, value}). 블록이 없으면(옛 설정 사본) 그대로."""
    sc = ((st.get("view3d") or {}).get("scene") if isinstance(st, dict) else None)
    if not isinstance(sc, dict):
        return st
    if not isinstance(sc.get("enabled"), bool):
        e = EslError("CONFIG_INVALID", "bead_doe.view3d.scene.enabled 는 true/false")
        e.detail = {"key": "bead_doe.view3d.scene.enabled", "value": sc.get("enabled")}
        raise e
    for k, (lo, hi) in VIEW3D_SCENE_RANGES.items():
        v = sc.get(k)
        ok = isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= float(v) <= hi
        if not ok:
            e = EslError("CONFIG_INVALID", f"bead_doe.view3d.scene.{k}: {lo:g} ~ {hi:g} (값 {v!r})")
            e.detail = {"key": f"bead_doe.view3d.scene.{k}", "value": v}
            raise e
    return st


def check_virtual_bead(st: dict) -> dict:
    """v0.25.0 §19.4-2 설정 검증(백엔드 pydantic 과 같은 식): virtual_bead.theta_range_deg 1 ≤ lo < hi ≤ 89, theta_default_deg ∈
    [lo, hi], **hi ≤ select.quality.flip_deg** — 어기면 CONFIG_INVALID(문구 VB_THETA_FLIP, detail {key, theta_hi, flip_deg})."""
    vc = st.get("virtual_bead") if isinstance(st, dict) else None
    if not isinstance(vc, dict):
        return st
    key = "bead_doe.virtual_bead.theta_range_deg"
    try:
        lo, hi = (float(x) for x in vc["theta_range_deg"])
        dflt = float(vc["theta_default_deg"])
        flip = float(((st.get("select") or {}).get("quality") or {}).get("flip_deg"))
    except (KeyError, TypeError, ValueError):
        raise EslError("CONFIG_INVALID", f"{key}: [lo, hi] 두 수 필요") from None
    if not (1.0 <= lo < hi <= 89.0) or not (lo <= dflt <= hi):
        e = EslError("CONFIG_INVALID", f"{key}: 1 ≤ lo < hi ≤ 89, theta_default_deg ∈ [lo, hi] (값 [{lo}, {hi}], {dflt})")
        e.detail = {"key": key, "theta_lo": lo, "theta_hi": hi, "theta_default_deg": dflt}
        raise e
    if hi > flip:
        e = EslError("CONFIG_INVALID", message("VB_THETA_FLIP").format(theta_hi=f"{hi:g}", flip=f"{flip:g}"))
        e.detail = {"key": key, "theta_hi": hi, "flip_deg": flip}
        raise e
    return st


def opt_settings(cfg: dict | None = None) -> dict:
    """재사용 키(opt_run.size·keepout·solver·check·grid)를 담은 opt_run 설정."""
    from esl.opt import settings as _opt
    return _opt(cfg if isinstance(cfg, dict) and "opt_run" in cfg else None)


def commands(cfg: dict | None = None) -> dict:
    """paicad argv 템플릿(설정 ``commands.paicad_*`` 우선, 없으면 기본값 거울)."""
    out = copy.deepcopy(DEFAULT_COMMANDS)
    c = (cfg or {}).get("commands") if isinstance(cfg, dict) else None
    for k, v in (c or {}).items():
        if k in out:
            if not isinstance(v, list) or not v or not all(isinstance(x, str) for x in v):
                raise EslError("CONFIG_INVALID", f"commands.{k} 는 문자열 목록")
            out[k] = list(v)
    return out


# ---------------------------------------------------------------- 자료 파일(원본 1곳)
def _read_resource(path: str, what: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as exc:
        raise EslError("CONFIG_INVALID", f"{what} 를 읽을 수 없음: {path}: {exc}") from None


def validate_messages(obj) -> dict:
    """``doe_messages.json`` 스키마: {version, paicad_codes{paicad 코드: 플랫폼 코드}, exit_category{종료: 코드},
    messages{코드: 문구}} — paicad_codes·exit_category 의 모든 플랫폼 코드에 문구가 있어야 함."""
    def bad(msg):
        raise EslError("CONFIG_INVALID", f"doe_messages: {msg}")
    if not isinstance(obj, dict):
        bad("최상위는 객체")
    if not isinstance(obj.get("version"), str) or not obj["version"]:
        bad("version(문자열) 필요")
    msgs = obj.get("messages")
    if not isinstance(msgs, dict) or not msgs or not all(isinstance(k, str) and isinstance(v, str) and v
                                                         for k, v in msgs.items()):
        bad("messages 는 {코드: 문구} (비어 있지 않음)")
    pc = obj.get("paicad_codes")
    if not isinstance(pc, dict) or not pc or not all(isinstance(k, str) and isinstance(v, str) for k, v in pc.items()):
        bad("paicad_codes 는 {paicad 코드: 플랫폼 코드}")
    ec = obj.get("exit_category")
    if not isinstance(ec, dict) or "other" not in ec or not all(isinstance(v, str) for v in ec.values()):
        bad("exit_category 는 {종료코드: 플랫폼 코드, other: …}")
    for k in ec:
        if k != "other" and not k.isdigit():
            bad(f"exit_category 키 {k!r} 는 정수 문자열 또는 other")
    missing = sorted({v for v in list(pc.values()) + list(ec.values()) if v not in msgs})
    if missing:
        bad(f"문구 없는 플랫폼 코드: {missing}")
    return obj


_MSG_CACHE: dict = {}


def load_messages(path: str | None = None) -> dict:
    p = path or MESSAGES_PATH
    if p not in _MSG_CACHE:
        _MSG_CACHE[p] = validate_messages(_read_resource(p, "doe_messages"))
    return _MSG_CACHE[p]


def message(code: str, path: str | None = None) -> str:
    """플랫폼 코드 → 사용자 문구(없으면 코드 그대로)."""
    return load_messages(path)["messages"].get(code, code)


def validate_method_sources(obj) -> dict:
    """``doe_method_sources.json`` 스키마: {version, summary_ko[2..4], methods{lhs,halton,fullfact,score,sensitivity},
    limits_ko[≥1], sources[{title, authors?, url?, note?}]}."""
    def bad(msg):
        raise EslError("CONFIG_INVALID", f"doe_method_sources: {msg}")
    if not isinstance(obj, dict):
        bad("최상위는 객체")
    if not isinstance(obj.get("version"), str) or not obj["version"]:
        bad("version(문자열) 필요")
    s = obj.get("summary_ko")
    if not isinstance(s, list) or not 2 <= len(s) <= 4 or not all(isinstance(x, str) and x for x in s):
        bad("summary_ko 는 문자열 2~4개")
    m = obj.get("methods")
    need = {"lhs", "halton", "fullfact", "score", "sensitivity"}
    if not isinstance(m, dict) or not need <= set(m) or not all(isinstance(m[k], str) and m[k] for k in need):
        bad(f"methods 는 {sorted(need)} 한 줄씩")
    lim = obj.get("limits_ko")
    if not isinstance(lim, list) or not lim or not all(isinstance(x, str) and x for x in lim):
        bad("limits_ko 는 문자열 1개 이상")
    src = obj.get("sources")
    if not isinstance(src, list) or not src:
        bad("sources 는 1개 이상")
    for i, x in enumerate(src):
        if not isinstance(x, dict) or not isinstance(x.get("title"), str) or not x["title"]:
            bad(f"sources[{i}].title 필요")
        for k in ("authors", "url", "note"):
            if x.get(k) is not None and not isinstance(x[k], str):
                bad(f"sources[{i}].{k} 는 문자열")
        u = x.get("url")
        if u and not (u.startswith("https://") or u.startswith("http://")):
            bad(f"sources[{i}].url 은 http(s)")
    return obj


def load_method_sources(path: str | None = None) -> dict:
    return validate_method_sources(_read_resource(path or METHOD_SOURCES_PATH, "doe_method_sources"))


def sources_ref(ms: dict) -> str:
    return f"doe_method_sources/{ms['version']}"
