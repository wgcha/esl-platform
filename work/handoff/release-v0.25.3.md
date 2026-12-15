# 인수 메모 — v0.25.3 Verifier 지적 수정(Major 2 · Minor 10) (마지막에 삭제)

입력: work/verify_v0253.md(커밋 안 함·지우지 말 것) · /tmp/ver253/scripts/*.py · 계약 §4.3·§6·§15 · decisions D-0.25.3-25~.
시험 환경: /tmp/int253/env.sh (PY=/tmp/rdvenv/bin/python, PG 54329).

## 진행
- [x] A 코어: narrate(조사 함수·열 엇갈림·OWN_MIXED·S-MEM·PAIR 사유·길이 단위) · 자원 · xcompare(length_unit·경고 문구·라벨 순번) · 보고서 단위
- [x] A 시험: V-42(narr_probe) · V-43(길이 단위 실제 파이프라인) · V-44(조사) · V-45(메모리) · V-46(라벨 순번) · V-47(경고 문구) · V-1 d000 · V-26 배치 · V-41 DESIGN_SAME · fixture 재생성
- [x] B 백엔드·워커: XC_FIELDS_MAX·enabled 기본 → 설정
- [x] C 프런트: 핀 잘림 · 원시 코드 숨김 · 범례 단위 length_unit · V-36 렌더 시험
- [x] D 문서: 계약 §4.3·§6.1·§6.3·§15.3 · decisions D-25~ · CHANGELOG
- [ ] E 영향 묶음 시험 · [x] 062dfd7c 대비 xc=None 바이트(같은 경로·같은 설정 base vs new: 32 바이트 같음 + 10 시각만 다름, /tmp/fix253/bc_cmp2.py) · [x] 스크린샷 real_2560·1280(핀 viewBox 안·2560 에서 1~3단 하단 1412 < 1440)

## 결정 메모
- 조사 = 자원 틀 자리 표시자 꼴 `{이름:이/가}`(narrate._Fmt·josa·final_sound), 괄호 덧말 `{이름:paren}` → PAREN/PAREN_ALT(‘…’).
- 길이 단위 = narrate.length_unit(units_label, 자원 length_units 표) → doc inputs.length_unit(문장·보고서·화면 범례).
- 열 엇갈림(rel_C_worst·rel_u_worst 반대) = BEST·WORSE 제외, S-SPLIT 의 C_U_SPLIT_WORST 한 문장. OWN_MIXED(같은 쌍 반대 방향 씬).
- S-MEM(SKIP_MEMORY, warn, S-SCOPE 다음) 새 규칙 · PAIR_*_none {why}=PAIR_WHY_<skip code>.
- 경고 text = 자원 WARN_*(코드는 code, 원문 detail), skipped = {code, text, detail?}.
- 라벨 완전 중복 → LABEL_SEQ "{label} [n]".
- 시험: tests/library/test_xcompare_fixes.py(V-42~47) · test_xcompare_study.py(V-1 d000·V-26 golden/v0252_placement.json) · e2e V-43.
- xc_synth 단위계 = "Mg mm s"(실제 꼴), fixture 재생성(make_fixture.py — 목 같은 바이트).
