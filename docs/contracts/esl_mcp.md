# 계약: MCP 연결(조회 + 작업 실행) + CLI 원클릭 등록 (v0.27.0)

- 상태: 구현 기준. 사용자 요청(2026-12-25): "gemini cli, claude cli mcp 연결도 바로 원클릭 배치로 되게 해."
- 범위(사용자 결정 2026-12-25 "조회 + 작업 실행까지"): 조회, Case 생성, 계산 실행, 전용 토큰, 확인 절차, 사용 기록.
- 관계: 2026-10-21 확정 계약 `esl_mcp_ready.md`(브랜치 `docs/mcp-ready`, 미구현 — 이하 "10월 계약")를 지금 코드에 맞춰 줄여 구현한다. 다르게 한 것은 §7.
- 우선순위: 이 문서 > `esl_p3_ux.md` §9.1(PC 연결 토큰 범위) — 토큰 종류가 하나 늘어난다(M-2). 업로드용 토큰의 범위는 그대로.

## 1. 결정

| ID | 결정 |
|---|---|
| M-1 | 조회 도구(§3)와 실행 도구(§3.1). 파일 다운로드·업로드 도구 없음 |
| M-2 | 인증 = **MCP 전용 토큰 `esl_at_`**. 지금의 6자리 연결 코드를 `POST /client-tokens/exchange {purpose:"mcp"}` 로 바꿔 받는다(생략 = 지금처럼 업로드용 `esl_ct_`). `client_tokens.kind`(upload·mcp)로 구분하고, mcp 토큰은 `POST /mcp/stream` 만, 업로드 토큰은 지금 범위만. 기간·폐기·프로젝트/역할 결속은 기존 PC 토큰과 같다 |
| M-3 | **토큰에 묶인 프로젝트만** 보인다. ID 로 찾는 도구는 대상의 `project_id` 를 확인하고, 다르면 "없음"과 같은 오류를 낸다(존재 여부 비노출) |
| M-4 | 도구 정의·로직은 서버에만. PC 브리지는 JSON-RPC 한 줄을 그대로 전달만 한다(도구가 늘어도 PC 갱신 불필요) |
| M-5 | 토큰은 CLI 설정 파일에 적지 않는다. 지금처럼 DPAPI `mcp_token.bin`(업로드용 `client_token.bin` 과 별도) 에만 있고 브리지가 읽는다 |
| M-6 | 설정 `mcp.enabled` 기본 **true**(끄면 `POST /mcp/stream` 404 `MCP_DISABLED`). 이미 발급된 토큰은 권한이 늘지 않고, 새로 연결한 PC 만 쓸 수 있다 |
| M-7 | 무거운 작업은 `plan_job` → `confirm_token` → `run_job`. 확인 토큰은 토큰·종류·대상·params 에 묶이고 10분, 1회용 |
| M-8 | 사람 판단은 MCP 로 못 한다: t* 확정, 지지점 저장, 재료 값 변경, 라이브러리 등록·폐기, Case 수정·보관·삭제, 업로드, 전체 자동 실행(run-all), 재시도 |
| M-9 | 취소는 **MCP 로 만든 자기 작업만**(`jobs.client_token_id` 일치) |

## 2. 서버: `POST {prefix}/mcp/stream`

- 새 파일 `backend/esl_platform/api/routers/mcp.py`(전송), `backend/esl_platform/api/services/mcp_tools.py`(도구). openapi 에는 넣지 않는다(`include_in_schema=False`).
- MCP Streamable HTTP, 무상태: 요청 = JSON-RPC 2.0 메시지 1개, 응답 `application/json`. GET·DELETE 405. 세션 id·SSE 없음. 배치 배열 = -32600.
- `initialize`: 클라이언트 `protocolVersion` 이 `2024-11-05`·`2025-03-26`·`2025-06-18`·`2025-11-25` 중 하나면 그대로, 아니면 `2025-11-25`. `capabilities:{tools:{}}`, `serverInfo:{name:"esl-platform", version:__version__}`, `instructions` = 한국어 1~3문장(프로젝트 이름, list_cases 부터, 실행은 plan_job 결과를 사용자에게 보이고 동의받은 뒤 run_job).
- `ping` → `{}`. 알림(id 없음) → 202 빈 본문. 모르는 method → -32601. JSON 오류 → HTTP 400 + -32700. params 형식 오류 → -32602. 모르는 도구 → -32602.
- `tools/call` 결과 = `content:[{type:"text", text:<JSON 문자열, ensure_ascii=False>}]`, `isError`. 인수 검증 실패·`DomainError` = `isError:true` + `{code, message}`. 예기치 않은 오류 = `isError:true` + `INTERNAL_ERROR`(원문은 서버 로그만).
- 인증: `esl_at_` Bearer 만(`esl_ct_` 는 403 `CLIENT_TOKEN_REQUIRED`). 없음 401, 만료·폐기 401 `CLIENT_TOKEN_INVALID`, 세션 쿠키·그 밖의 Bearer 403 `CLIENT_TOKEN_REQUIRED`(대시보드로 보내지 않음). `Origin` 헤더가 있으면 403(브라우저 차단). 본문 256 KiB 초과 413.
- 서비스 호출은 동기이므로 이벤트 루프를 막지 않게 실행한다.

## 3. 조회 도구 (모두 `annotations.readOnlyHint:true`, 설명은 한국어)

| 이름 | 인수 | 내용(재사용 서비스) |
|---|---|---|
| `list_cases` | `query?`, `status?`(ACTIVE 기본·ARCHIVED), `limit?`(20, ≤50) | id·제목·파트·단계 상태·라이브러리 현황 (`cases.list_cases`) |
| `get_case` | `case_id` | Case 요약 + 현재 t* + 최근 ESL 결과 + 최신 검증의 출처별 판정·MAC·최대 변위 오차 |
| `list_jobs` | `case_id?`, `state?`, `limit?`, `cursor?` | 작업 이력 (`history.list_history`) |
| `get_job` | `job_id` | 상태·진행·단계·오류 (`jobs.get_job`) |
| `get_job_log` | `job_id`, `step?`, `lines?`(100, ≤300) | 로그 끝부분, 기존 마스킹 그대로 (`jobs.job_log tail`) |
| `get_esl_forces` | `esl_run_id`, `top?`(20, ≤100) | 큰 하중 순 (`results.forces`) |
| `list_library` | `query?`, `limit?` | 라이브러리 항목 (`library.list_entries`) |
| `list_analyses` / `get_analysis` | `limit?` / `analysis_id` | 종합분석 목록·대표 문장·요약 (`library`) |
| `list_studies` / `get_study` | `limit?` / `study_id`, `top?`(10, ≤50) | 강성 스터디 상태·순위(결과가 있을 때, 정렬은 화면 기본과 같음) (`doe`) |

- 응답은 필요한 필드만 고른 사전. **서버 절대경로를 내보내지 않는다**(rad_path·results_dir·h3d_path·path 등 제외, 자유 문구·오류 문구는 기존 `pathmask`/마스커 적용).
- 목록이 잘리면 `truncated:true` 와 전체 수. 도구 결과 텍스트 상한 60,000자 — 넘으면 목록을 뒤에서부터 줄이고 `truncated:true`.
- inputSchema: 최상위 object, 단일 `type`, `$ref`·`anyOf`·`oneOf` 없음(Gemini 호환). 모르는 인수는 오류.
- 숫자에는 단위를 필드 이름이나 `units` 로 알 수 있게 한다(코드에서 아는 것만, 추측 금지).

### 3.1 실행 도구 (`readOnlyHint:false`)

| 이름 | 인수 | 내용 |
|---|---|---|
| `list_job_kinds` | – | 실행할 수 있는 종류·필요한 인수·무거움 여부(조회) |
| `list_case_inputs` | `root?`, `path?`, `part_title?` | Case 로 만들 수 있는 입력: 내 완료된 업로드 + 허용 폴더(조회, 10월 계약 §5.4) |
| `create_case` | `title`, `folder_name`, `part_title?`, `upload_id` 또는 `root`+`path` | 서버가 출처에서 파일을 고르고 `cases.create_case` 호출. **경로 문자열로 임의 파일을 지정할 수 없다** |
| `plan_job` | `kind`, `case_id?`, `params?`(객체) | 만들지 않고 사전조건만 확인. 대상 요약·대기 수·예상 시간(최근 성공 중앙값)·문제 목록·`confirm_token`(무거운 종류이고 문제가 없을 때)(조회) |
| `run_job` | 위와 같음 + `confirm_token?` | 기존 생성 함수 호출 → 작업 ID. 무거운 종류에 토큰 없음 = `CONFIRM_REQUIRED`, 불일치·만료·사용됨 = `CONFIRM_INVALID` |
| `cancel_job` | `job_id` | M-9. `annotations.destructiveHint:true` |

- 종류 7개: `case_extract`·`esl_solve`·`validate`·`lib_analyze`(무거움), `export`·`case_report`·`lib_compare`(가벼움). params 는 웹의 부분집합(`esl_solve` 에 재료 변경 없음). 종류별 정의는 선언 표 한 곳(`services/mcp_jobs.py`)에 두고, 사전조건·생성은 기존 함수만 부른다. 새 `JOB_TYPES` 가 생기면 표나 제외 목록에 넣어야 통과하는 정적 시험을 둔다.
- `confirm_token` 은 소비와 작업 생성이 한 번만 되게 한다(동시 두 요청 = 작업 1개). 생성이 사전조건으로 실패하면 토큰은 다시 쓸 수 있다.
- 제한(토큰별, 설정 `mcp.*`): 분당 요청 60, 계획 10, Case 생성 5, 동시 진행 작업 3 → `RATE_LIMITED`·`TOKEN_ACTIVE_JOB_LIMIT`.
- **사용 기록** `api_audit`: `create_case`·`plan_job`·`run_job`·`cancel_job` 의 성공·실패, 그 밖 도구의 권한·제한 거부, MCP 토큰 발급·폐기. 열 = 시각·사용자·토큰 ID·프로젝트·도구·종류·대상 ID·작업 ID·결과 코드·소요 ms·params sha256·CLI 이름(표시용). **인수 값·경로·토큰 원문은 저장하지 않는다.** 기록 실패가 도구 결과를 바꾸지 않는다. 조회 = `GET /mcp/audit`(전역 관리자 세션, 최신순, `limit`≤200·`cursor`). 보존 180일(설정), 새 계획을 만들 때 지난 기록·만료된 계획을 지운다.
- DB migration **0018**(down 0017, 예약해 둔 0009 는 쓰지 않고 해제): `client_tokens.kind`(기본 upload), `jobs.client_token_id`(nullable), 표 `mcp_plans`·`api_audit`. 멱등, 기존 행 불변, downgrade 는 새 자료가 있으면 중단(0017 관례).

## 4. PC

| 파일 | 역할 |
|---|---|
| 루트 `ESL_mcp.bat` | 원클릭. `scripts\windows\update.ps1` 실행 → 배포된 `current\ESL_mcp.bat` 실행. update 가 실패해도(예: HyperWorks 없음) 배포된 것이 있으면 경고 후 계속, 없으면 멈춤 |
| `current\ESL_mcp.bat` | 연결만(update.ps1 이 만드는 런처, 다시 연결할 때 이것만 실행) |
| `scripts/windows/esl_mcp_setup.ps1` | 연결·등록 |
| `scripts/windows/esl_mcp_bridge.ps1` | stdio ↔ HTTP 전달 |
| `esl_launch.ps1` | 모드 `mcp`·`mcp-bridge` 추가. **`mcp-bridge` 는 stdout 에 아무것도 쓰지 않는다**(오류는 stderr) |

- 등록 순서: ① 서버 주소(`server_url`, 비면 1회 질문) → ② 저장된 MCP 연결(`mcp_token.bin`) 재사용, 없으면 6자리 코드(`purpose:"mcp"`, 업로드용 연결은 건드리지 않음) → ③ 서버에 `initialize`·`tools/list` 로 실제 확인(401 = 코드 다시 1회, 404 = "서버를 v0.27.0 이상으로 업데이트하거나 mcp.enabled 확인") → ④ PC 에 있는 CLI 마다 등록 → ⑤ 결과 표. ③ 이 실패하면 CLI 설정을 바꾸지 않는다.
- 등록 이름 `esl-platform`, 사용자 범위(`-s user`). 이미 있으면 그 이름만 지우고 다시 등록(다른 MCP 설정은 건드리지 않음). 명령 = `powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File <deploy_dir>\current\esl_launch.ps1 -Mode mcp-bridge`.
- CLI 는 `claude`·`gemini`. `.exe`/`.cmd` 를 직접 부른다(`.ps1` shim 은 `--` 를 먹음). 없으면 "설치되어 있지 않음 - 건너뜀". 둘 다 없으면 실패로 끝낸다. 자동 승인(`--trust`)은 켜지 않는다.
- 브리지: 표준 입출력 UTF-8(BOM 없음), 한 줄 = 메시지 하나, 줄바꿈 `\n`. 알림이면 출력 없음. 요청 실패(네트워크·401·404·5xx)는 같은 `id` 의 JSON-RPC 오류로 답하고(한국어 + 할 일), 죽지 않는다. 401 이면 토큰 파일을 다시 읽어 바뀌었을 때 1회 재시도. 토큰·원문 응답을 로그나 stderr 에 쓰지 않는다. 입력이 끝나면 종료.
- PowerShell 5.1 문법, BOM 규칙 등 기존 스크립트 규칙을 따른다. 기존 `ESL_probe/extract/upload` 동작 불변.

## 5. 완료 기준

1. backend 시험: 전송 규칙(§2 전부), 도구마다 정상 1건, **다른 프로젝트 ID 로 부르면 모든 ID 도구가 없음 오류**, 절대경로 미노출, `mcp.enabled:false`, 토큰 범위(`/cases` 등은 계속 403).
2. pwsh 시험: 브리지 왕복(한글 포함·알림·401·서버 꺼짐·stdout 순수성), 등록 명령 인수(공백 있는 경로), 기존 이름 교체, CLI 없음, ③ 실패 때 설정 불변, `mcp-bridge` 런처 무출력.
3. 실제 Claude Code·Gemini CLI 로 등록 → 목록에서 연결됨 확인(Linux 에서는 powershell.exe 자리에 pwsh 대역).
4. 문서: `docs/manual/user.md`·화면 안내에 사용법, CHANGELOG, decisions 1줄, 현장 확인표 `field_check_v0270.md`(Windows 실기: PS 5.1·DPAPI·`.cmd` 호출은 여기서 확인).

5. 실행 도구 시험: 다른 프로젝트·업로드 토큰·확인 토큰 재사용/변조/만료/동시 사용, 남의 작업 취소, 제한 초과, 허용 폴더 밖·심링크·남의 업로드로 Case 생성 거부, 기록에 값 미저장, migration(빈 DB·0017 DB·멱등), 업로드 토큰 기존 동작 불변.

## 6. 바꾸지 않는 것

계산·판정·결과 파일 형식·웹에서의 작업 생성 흐름·업로드용 PC 도구. 새 화면·버튼 없음('연결된 PC' 목록에 MCP 표시와 안내 문구만).

## 7. 10월 계약과 다르게 한 것

| 10월 계약 | 지금 | 이유 |
|---|---|---|
| "내 API 토큰" 화면에서 발급해 붙여넣기 | 기존 6자리 연결 코드로 발급 | 원클릭, 새 화면 없음 |
| 토큰 하나로 사용자의 모든 프로젝트, 범위 read/run/admin, 역할 스냅숏 갱신 | 토큰 하나 = 프로젝트 하나, 발급 때 역할(power 이상)·30일 | 기존 PC 토큰과 같은 규칙 |
| `/mcp/*` HTTP API + openapi 도구 생성기 + OpenAI function·용어집 | 도구를 서버 모듈에서 바로 정의, MCP 만 | 쓰는 클라이언트가 CLI 2종 |
| 기본 꺼짐 | 기본 켜짐 | 새로 연결한 PC 만 쓸 수 있어 켜 두어도 기존 권한이 늘지 않음 |
| Claude Desktop·Codex 등록 안내 | Claude Code·Gemini CLI 만 | 이번 요청 범위 |
