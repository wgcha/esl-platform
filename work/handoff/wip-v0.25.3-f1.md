# wip v0.25.3 F1 (프런트) 인수 메모
- 완료: types/endpoints, xcompare/{util.ts,GridFigure.tsx,XcompareView.tsx,xcompare.css}, AnalysisDetail 새 구성, AnalysisNew 기준 설계안, 목(mock/xcmock.ts, server demoXcompare), 시험 src/__tests__/xcompare_v0253.test.tsx(V-32~37).
- 남음: 없음(통합: openapi_p1b.json 갱신 후 check:api 재확인).
- 통합 때: check:api 는 B1 이 openapi_p1b.json 갱신해야 통과(XcompareOut·XcompareFieldsOut·AnalysisOptions.base_design/xcompare).
- 가정: sentence.refs.pairs = "loadA:loadB"(하중 쌍) / "load:designA:designB"(설계안 쌍), refs.cells = "load:design"; loads[].cluster 0 기반(C{n+1}); rel_* 는 비율(0.1 = 10 %).
