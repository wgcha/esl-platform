# wip v0.25.3 B1 (백엔드·워커)
완료: schemas(AnalysisOptions.base_design/xcompare, XcompareOut/FieldsOut) · routers/services(xcompare, xcompare/fields, BASE_DESIGN_INVALID, xcompare_env) · job_types XCOMPARE 단계 · executor._run_xcompare(꺼짐/실패=SKIPPED+경고, 진행문구 "pct|문구") · core_adapter._lib_xcompare(+실패 stub) · register result.xcompare · 배포 스크립트 자원 · backend 시험 V-27~31(test_v0253_b1_xcompare_api.py).
남음: 워커 시험(test_v0253_b1_xcompare_worker.py), 기존 worker/tests/test_p2_e2e.py 단계 4→5 수정, C1 껍데기 병합(release/v0.25.3 첫 커밋) 후 xcompare.run 서명·npz 키 순서(grid_F 국부 ξ,η,n 가정)·opts/env 전달 맞춤.
시험 환경: PG 54329 (su postgres pg_ctl -D /tmp/rdpg/data), source /tmp/b1v253_env.sh.
