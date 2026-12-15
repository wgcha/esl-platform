# release/v0.25.3 이어받기 (C1 코어)

## 접점 껍데기 커밋 (B1·F1 은 이 해시부터)

- 접점 커밋: **dc18e375** (push 완료)
- `esl/library/xcompare.py` — `SCHEMA`·`DOC_KEYS`·`*_KEYS`·`NPZ_KEYS`·`OUTLINE_PREFIX`·`REASONS`·`XPLAN`·`SOURCES`·
  `run(entries, target, opts, env) -> (doc, arrays)`·`empty_doc(status, code, text, …)`(skipped·failed 문서)·
  `fields(doc, arrays, cells, max_cells)`(= `GET …/xcompare/fields` 응답 본문)·`save(doc, arrays, out_dir, writer)`·`load(out_dir)`·
  `source_ok(source)`(아니면 422 `XC_SOURCE_UNAVAILABLE`).
- `esl/library/narrate.py` — `build(doc, messages, cfg)`·`RULES`·`SLOTS`·`MESSAGES_PATH`.
- `esl/library/report_analysis.py` — `write(..., xc=None)`, xc = `{"doc": xcompare 문서, "arrays": npz | None}`.
- `esl/library/settings.py` — `xcompare` 블록(SCHEMA + DEFAULTS 채움), `XCOMPARE_DEFAULTS`, `xcompare_thresholds(cfg)`
  (= 블록 + `cos_min` ← convergence.cos_min). backend 기본값(B1)은 `XCOMPARE_DEFAULTS` 와 같은 이름·값.
- `resources/lib_summary_messages.json` — 문구 원본. **설치·묶음 스크립트 자원 목록에 추가 필요(B1)**.
- fixture: `tests/library/fixtures/xcompare/xcompare.json`·`xcompare.npz`·`fields_example.json`(§7.1 예시, 하중 3 × 설계안 2).

### §7.1 에 더한 키(계약 보정 — §15 에 적을 것)
- `cells[].umax_at.zone_label`(구역 낱말), `cells[].mode.label`(모드 낱말) — 화면이 자원 없이 표시.
- `inputs.units_label` — umax 단위.
- `summary.limit` = S-LIMIT 문장 객체(목록 `sentences` 에는 안 넣음).
- 설계안 id = `D1`…(버전 자연 정렬 순), 하중 id = 항목 ID. `refs.cells` = `[[load, design], …]`,
  `refs.pairs` = `[{kind: "load", a, b} | {kind: "design", load, a, b}]`.

### B1 이 만드는 env(작업 params `xcompare_env`)
`{"solver": 스터디 solver 절, "reaction_warn": solve.reaction_warn, "eval_region": {"mode", "free_edge_mm", "boxes"},
"load_transfer": 스터디 load_transfer 설정, "mode": opt_run.mode, "frame": {frame_min_holes, frame_match_mm, frame_resid_mm,
hole_min_perimeter_mm}, "units_label": str|None}` + 실행 때만 `raw_of(entry_id) -> raw dict`(raw 없는 항목), `progress(text)`.
opts = `{"base_design": 항목 ID|None, "source": "full", "thresholds": settings.xcompare_thresholds(cfg), "analysis": analysis.json
결과, "grid": {nx, ny}|None}`.

## 끝난 일
- 접점 껍데기 + 설정 + 자원 + fixture.

## 남은 일
- pattern.py(특징 이동 · 하중 중심 · 집중도) · compare.py/analysis.py 호출 바꾸기(바이트 불변)
- xcompare.run 실제 구현 · narrate 규칙 · report xc 구성 · cli 단계 xcompare · 배치 판정 꺼내기
- V-0253-1~26 시험, 골든 바이트(062dfd7c) 확인

## 시험 상태
- tests/library: test_xcompare_contract·test_analysis·test_compare 33 passed.

## 다음 명령
```
cd /home/claude/wt_v0253 && export PYTHONPATH=$PWD:$PWD/packages/beadgraph/src
/tmp/rdvenv/bin/python -m pytest -q tests/library
```
