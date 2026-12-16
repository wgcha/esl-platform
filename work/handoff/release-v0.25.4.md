# release/v0.25.4 핸드오프 (C1 코어)

**접점 껍데기 커밋 = `444a10f9`** (B1·F1 은 이 커밋에서 시작 — 서명·스키마는 커밋 메시지에)

## C1 진행

| 단계 | 상태 | 커밋 |
|---|---|---|
| 1. 접점 껍데기 5개 + fixture(자리 값) | 완료 | 444a10f9 |
| 2. esl/doe/jig_grid.py 꺼내기 + d3cc5d9f 지문 골든 | 진행 전 | |
| 3. 지그 출처 칸 계산(run_source) · 출처별 파일 · 색인 | 진행 전 | |
| 4. 문장 S-SRC·SRC_FALLBACK · N1 josa_latin · N2 force_units · 보고서 | 문구·판정 함수 먼저 들어감(444a10f9) | |

## 메모

- 시험 환경: /tmp/c1v254/env.sh (= /tmp/int253/env.sh, REPO_ROOT = 이 worktree).
- fixture: `tests/library/fixtures/xcompare/xcompare_jig_spring.json/.npz`·`xcompare_sources.json` = 껍데기(전 노드 문서에서 키 꼴만 —
  숫자 뜻 없음). 전 노드 `xcompare.json` fixture 는 아직 v0.25.3 바이트(새 코드로 다시 만들면 `inputs.force_unit` 키가 생김 — 통합 때).
  `make_fixture.py --mock` 일 때만 frontend/src/mock/fixtures 에 복사(F1 소유).
- 색인 문장 규칙: 기본 ≠ 실제 → `SRC_FALLBACK`, 아니면 (실제 a, 주 b — a 가 지그면 full, full 이면 첫 ok 지그) 판정. 둘 다 "비슷" 이면
  새 코드 `SRC_AGREE_SAME`(계약 §6.3 표에 없는 문구 — 같음 판정인데 유리한 설계안이 없는 경우).
