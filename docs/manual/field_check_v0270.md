# v0.27.0 현장 확인 — Claude Code·Gemini CLI 원클릭 연결(조회·Case 생성·계산 실행) (2026-12-25)

계약 `docs/contracts/esl_mcp.md`. **DB 변경(0018) 있음, 업데이트 전 DB 백업.** 새 설정 `mcp.enabled`(없으면 켜짐).
Windows PowerShell 5.1·DPAPI·`.cmd` 호출은 개발 환경에서 확인하지 못했다(Linux pwsh 로만 시험). 결과는 각 표 오른쪽 칸에 적는다.

## ① 서버 반영
| # | 할 일 | 확인 | 결과 |
|---|---|---|---|
| 0 | DB 백업 | 백업 파일 생성 | |
| 1 | `E:\VD_SIMULATION_WEB\esl-platform\deploy\update-repo.ps1`(관리자 매뉴얼 §3.0) | 화면 오른쪽 위 버전 0.27.0 | |
| 2 | `ESL-Backend`·`ESL-Worker` 재시작(§4.2) | health OK | |

## ② 사용자 PC (PS 5.1)
| # | 할 일 | 기대 | 결과 |
|---|---|---|---|
| 1 | 저장소 폴더 `ESL_mcp.bat` 더블클릭 → 코드 입력 | 질문이 창에 바로 보이고, 결과 표에 claude·gemini "등록됨" | |
| 2 | 사용자 이름이나 `deploy_dir` 에 공백이 있는 PC 에서 1번 | `.cmd`(npm 설치) 호출이 실패하지 않음 | |
| 3 | `claude mcp list` · `gemini mcp list`(신뢰한 폴더) | `esl-platform` 연결됨 | |
| 4 | CLI 에서 "ESL Case 목록 보여줘" | 화면의 Case 목록과 같음, 한글이 깨지지 않음 | |
| 5 | PowerShell 7 창에서 CLI 를 켜고 4번 | 같은 결과(저장된 연결을 읽음) | |
| 6 | 이미 올리기 연결이 있는 PC 에서 `ESL_mcp.bat` | 새 코드를 한 번 묻고, "연결된 PC"에 **MCP** 표시 항목이 따로 생김 | |
| 7 | "… Case 의 ESL 계산 계획을 보여 줘" | 대상·대기·예상 시간이 보이고 아직 작업이 생기지 않음 | |
| 8 | 계획을 확인하고 실행 지시 | 작업 1개가 웹 작업 목록에 나타남 | |
| 9 | 그 작업 취소 지시 | 작업이 취소됨 | |
| 10 | 7~9 를 `claude`·`gemini` 양쪽에서 | 같은 결과 | |
| 11 | 화면 "연결된 PC"에서 MCP 항목 폐기 → 다시 질문 | `ESL_mcp.bat` 을 실행하라는 안내 | |
| 12 | `ESL_mcp.bat` 다시 실행 → 새 코드 | 코드 1회 입력 후 "등록됨", 다른 MCP 설정은 그대로 | |
| 13 | `ESL_probe`·`ESL_extract`·`ESL_upload` 한 번씩(11번 뒤 포함) | 전과 같음, 올리기는 코드를 다시 묻지 않음 | |
