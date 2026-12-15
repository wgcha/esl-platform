# wip v0.25.3 B1 (백엔드·워커) — 완료
C1 접점 껍데기 dc18e375 병합 완료(env·opts 모양 = release-v0.25.3.md). xcompare.run 이 껍데기(skipped XC_NOT_IMPLEMENTED)인 동안 e2e 는 XCOMPARE 단계 SKIPPED; C1 구현이 들어오면 SUCCEEDED(ok).
시험: backend/tests/test_v0253_b1_xcompare_api.py(V-27~31) · worker/tests/test_v0253_b1_xcompare_worker.py · test_p2_e2e 단계 5개.
프런트 check:api 는 F1 이 types.ts 에 Xcompare* 를 더해야 통과(openapi_p1b.json 은 갱신함).
