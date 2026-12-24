"""CLI 원클릭 MCP 연결(계약 docs/contracts/esl_mcp.md §4·§5-2): 브리지·등록 스크립트·런처 실제 실행.

배포 구조(current\\esl_launch.ps1 + versions\\<버전>\\)를 공백 있는 임시 폴더에 만들고, 업로드 라이브러리는
실제 것을 읽은 뒤 Windows 전용 함수만 바꿔 끼우는 대역 파일로 둔다. 서버·claude·gemini 는 가짜.
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from pc_support import LIB, MOCKS, PWSH, ROOT, WIN

needs_pwsh = pytest.mark.skipif(PWSH is None, reason="pwsh 없음")
posix_only = pytest.mark.skipif(os.name == "nt", reason="가짜 CLI 가 셔뱅 스크립트")
pytestmark = [needs_pwsh, posix_only]

VERSION = "abc1234"
RUN_ARGS = ["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File"]


class Mcp:
    """가짜 ESL 서버: 코드 교환 + POST /esl/api/mcp/stream."""

    def __init__(self):
        self.token = "esl_at_good"
        self.exchange_token = None  # 정하면 교환 응답의 토큰(구버전 서버 흉내)
        self.exchange_422 = False
        self.project = {"id": "p-1"}
        self.status = None          # 정하면 mcp 요청에 항상 이 상태
        self.requests = []          # (path, headers, body bytes)


@pytest.fixture()
def server():
    st = Mcp()

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def send(self, status, text=""):
            data = text.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            st.requests.append((self.path, dict(self.headers), body))
            if self.path == "/esl/api/client-tokens/exchange":
                if st.exchange_422:
                    return self.send(422, '{"detail":{"code":"INVALID_PARAMS","message":"x","errors":[{"loc":["body","purpose"]}]}}')
                return self.send(200, json.dumps({"token": st.exchange_token or st.token, "project": st.project, "user": "u",
                                                  "expires_at": "2099-01-01T00:00:00Z"}))
            if self.path != "/esl/api/mcp/stream":
                return self.send(404, '{"detail":"Not Found"}')
            if st.status:
                return self.send(st.status, '{"detail":{"code":"X","message":"SECRET-BODY"}}')
            if self.headers.get("Authorization") != "Bearer " + st.token:
                return self.send(401, '{"detail":{"code":"CLIENT_TOKEN_INVALID","message":"SECRET-BODY"}}')
            try:
                msg = json.loads(body)
            except ValueError:
                return self.send(400, '{"jsonrpc":"2.0","id":null,"error":{"code":-32700,"message":"parse"}}')
            if "id" not in msg:
                return self.send(202)
            if msg["method"] == "initialize":
                result = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                          "serverInfo": {"name": "esl-platform", "version": "0"}}
            elif msg["method"] == "tools/list":
                result = {"tools": [{"name": "list_cases", "inputSchema": {"type": "object"}}]}
            else:
                result = {"echo": msg.get("params"), "한글": "후방 충돌"}
            # 여러 줄 본문 -> 브리지는 한 줄로
            self.send(200, json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}, ensure_ascii=False, indent=2))

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    st.url = f"http://127.0.0.1:{srv.server_address[1]}/esl"
    st.close = lambda: (srv.shutdown(), srv.server_close())
    yield st
    st.close()


class Pc:
    """공백 있는 폴더의 PC: 배포 구조 + LOCALAPPDATA + 가짜 CLI."""

    def __init__(self, tmp_path):
        self.root = tmp_path / "my pc (1)"
        self.dep = self.root / "app dir"
        cur, ver = self.dep / "current", self.dep / "versions" / VERSION
        cur.mkdir(parents=True)
        ver.mkdir(parents=True)
        self.launcher = cur / "esl_launch.ps1"
        shutil.copy(os.path.join(WIN, "esl_launch.ps1"), self.launcher)
        (self.dep / "current_version.txt").write_text(VERSION + "\r\n")
        for n in ("esl_mcp_setup.ps1", "esl_mcp_bridge.ps1"):
            shutil.copy(os.path.join(WIN, n), ver / n)
        (ver / "esl_upload_lib.ps1").write_text(f". '{LIB}'\n" + MOCKS, encoding="utf-8-sig")
        self.home = self.root / "appdata" / "esl"
        self.home.mkdir(parents=True)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.cli_log = self.root / "cli.log"

    def config(self, url, **extra):
        (self.home / "esl_deploy.json").write_text(json.dumps({"server_url": url, **extra}), encoding="utf-8")

    def token(self, url, token, name="mcp_token.bin"):
        info = json.dumps({"server_url": url, "token": token, "project_id": "p-1", "user": "u", "expires_at": "2099-01-01T00:00:00Z"})
        (self.home / name).write_text("MOCK:" + base64.b64encode(info.encode()).decode())

    def saved(self, name="mcp_token.bin"):
        return json.loads(base64.b64decode((self.home / name).read_text()[5:]))

    def env(self, inputs=()):
        e = dict(os.environ, LOCALAPPDATA=str(self.root / "appdata"), ESL_TEST_INPUTS="|".join(inputs),
                 PATH=str(self.bin) + os.pathsep + os.environ["PATH"])
        for k in ("HTTP_PROXY", "http_proxy"):
            e.pop(k, None)
        return e

    def cli(self, name, fail_add=False):
        """가짜 claude.cmd/gemini.cmd: 인수를 기록하고 <name>.json 의 mcpServers 를 고친다. 안내는 stderr."""
        state = self.root / f"{name}.json"
        state.write_text(json.dumps({"other": ["keep"], "esl-platform": ["old"]}))
        p = self.bin / f"{name}.cmd"
        p.write_text(f"""#!{sys.executable}
import json, sys
a = sys.argv[1:]
open({str(self.cli_log)!r}, "a").write(json.dumps([{name!r}] + a) + "\\n")
s = json.load(open({str(state)!r}))
print("note on stderr", file=sys.stderr)
if a[1] == "remove":
    if s.pop(a[-1], None) is None: sys.exit(1)
else:
    if {fail_add!r}: print("boom", file=sys.stderr); sys.exit(3)
    rest = [x for x in a[4:] if x != "--"]
    s[rest[0]] = rest[1:]
json.dump(s, open({str(state)!r}, "w"))
""")
        p.chmod(0o755)
        return state

    def calls(self):
        return [json.loads(x) for x in self.cli_log.read_text().splitlines()] if self.cli_log.exists() else []

    def launch(self, mode, inputs=(), stdin=None, timeout=180):
        return subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-File", str(self.launcher), "-Mode", mode],
                              input=stdin, capture_output=True, timeout=timeout, env=self.env(inputs))

    def bridge(self, lines):
        r = self.launch("mcp-bridge", stdin=b"".join(x.encode("utf-8") + b"\n" for x in lines))
        assert r.returncode == 0, r.stderr
        assert not r.stdout.startswith(b"\xef\xbb\xbf") and b"\r" not in r.stdout
        out = [json.loads(x) for x in r.stdout.decode("utf-8").splitlines()]     # 모든 줄이 JSON
        return out, r.stderr.decode("utf-8", "replace")


@pytest.fixture()
def pc(tmp_path):
    return Pc(tmp_path)


def req(i, method="tools/call", **params):
    return json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params}, ensure_ascii=False)


# ---- 브리지 -------------------------------------------------------------------------------------

def test_bridge_roundtrip(pc, server):
    pc.config(server.url)
    pc.token(server.url, server.token)
    first = '{ "jsonrpc":"2.0",  "id":"가-1", "method":"tools/call", "params":{"query":"후방 \\"40\\"", "id": 9} }'
    note = '{"jsonrpc":"2.0","method":"notifications/initialized"}'
    out, err = pc.bridge([first, "", note, req(7), "not json"])
    assert [m["id"] for m in out] == ["가-1", 7, None]
    assert out[0]["result"]["한글"] == "후방 충돌" and out[0]["result"]["echo"]["query"] == '후방 "40"'
    assert out[2]["error"]["code"] == -32700
    assert [b for _, _, b in server.requests][:2] == [first.encode("utf-8"), note.encode()]    # 원문 그대로
    h = server.requests[0][1]
    assert h["Authorization"] == "Bearer " + server.token and "Origin" not in h
    assert h["Content-Type"].startswith("application/json")
    assert server.token not in err and err == ""


@pytest.mark.parametrize("status,word", [(401, "ESL_mcp.bat"), (404, "v0.27.0"), (500, "HTTP 500"), (403, "ESL_mcp.bat")])
def test_bridge_http_errors(pc, server, status, word):
    pc.config(server.url)
    pc.token(server.url, server.token)
    server.status = status
    out, err = pc.bridge([req("s-1"), '{"jsonrpc":"2.0","method":"notifications/x"}', req(2)])
    assert [m["id"] for m in out] == ["s-1", 2]
    assert all(m["error"]["code"] == -32000 and word in m["error"]["message"] for m in out), out
    assert server.token not in err and "SECRET-BODY" not in err and "SECRET-BODY" not in json.dumps(out)
    assert len(server.requests) == 3            # 토큰이 그대로면 401 도 재시도하지 않음


def test_bridge_rereads_token_after_401(pc, server):
    pc.config(server.url)
    pc.token(server.url, server.token)
    p = subprocess.Popen([PWSH, "-NoProfile", "-NonInteractive", "-File", str(pc.launcher), "-Mode", "mcp-bridge"],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=pc.env())
    timer = threading.Timer(120, p.kill)
    timer.start()
    try:
        def ask(i):
            p.stdin.write(req(i).encode() + b"\n")
            p.stdin.flush()
            return json.loads(p.stdout.readline())
        assert "result" in ask(1)
        server.token = "esl_at_new"             # 다시 연결해 토큰이 바뀜
        pc.token(server.url, server.token)
        assert "result" in ask(2)
        assert len(server.requests) == 3
        p.stdin.close()
        assert p.wait(timeout=60) == 0          # 입력이 끝나면 종료
    finally:
        timer.cancel()
        p.kill()


def test_bridge_server_down_and_not_connected(pc, server):
    pc.config(server.url)
    pc.token(server.url, server.token)
    server.close()
    out, _ = pc.bridge([req(1), req(2)])
    assert [m["id"] for m in out] == [1, 2] and all("연결할 수 없습니다" in m["error"]["message"] for m in out)
    pc.token(server.url, server.token, "client_token.bin")    # 업로드용 연결은 브리지가 쓰지 않는다
    (pc.home / "mcp_token.bin").write_text("garbage")
    out, err = pc.bridge([req(3, "initialize"), '{"jsonrpc":"2.0","method":"n"}'])
    assert [m["id"] for m in out] == [3] and "ESL_mcp.bat" in out[0]["error"]["message"]
    assert "garbage" not in err
    (pc.home / "esl_deploy.json").unlink()
    out, _ = pc.bridge([req(4)])
    assert out[0]["id"] == 4 and "ESL_mcp.bat" in out[0]["error"]["message"]


def test_bridge_launcher_failure_keeps_stdout_empty(pc):
    (pc.dep / "current_version.txt").write_text("..")
    r = pc.launch("mcp-bridge", stdin=b"")
    assert r.returncode == 1 and r.stdout == b"" and "update.bat" in r.stderr.decode("utf-8")


# ---- 연결·등록 ----------------------------------------------------------------------------------

def exchanges(server):
    return [json.loads(b) for p, _, b in server.requests if p.endswith("/client-tokens/exchange")]


def test_setup_registers_both_with_spaces(pc, server):
    states = [pc.cli("claude"), pc.cli("gemini")]
    pc.token(server.url, "esl_ct_upload", "client_token.bin")
    upload = (pc.home / "client_token.bin").read_bytes()
    r = pc.launch("mcp", inputs=[server.url, "123456"])
    out = r.stdout.decode("utf-8")
    assert r.returncode == 0, (out, r.stderr)
    assert json.loads((pc.home / "esl_deploy.json").read_text("utf-8-sig"))["server_url"] == server.url
    run = ["powershell.exe", *RUN_ARGS, str(pc.launcher), "-Mode", "mcp-bridge"]
    calls = pc.calls()
    assert calls == [
        ["claude", "mcp", "remove", "-s", "user", "esl-platform"],
        ["claude", "mcp", "add", "-s", "user", "esl-platform", "--", *run],
        ["gemini", "mcp", "remove", "-s", "user", "esl-platform"],
        ["gemini", "mcp", "add", "-s", "user", "esl-platform", run[0], "--", *run[1:]],
    ]
    for s in states:                                        # 같은 이름만 교체, 토큰은 설정에 없음
        assert json.loads(s.read_text()) == {"other": ["keep"], "esl-platform": run}
    assert server.token not in out + pc.cli_log.read_text() and "--trust" not in pc.cli_log.read_text()
    assert out.count("등록됨") == 2 and "연결된 PC" in out and "Case 생성" in out and "읽을 수만" not in out
    # 업로드용 연결이 있어도 MCP 는 새 코드로 따로 받고, 업로드 토큰 파일은 그대로
    assert [(e["code"], e["purpose"]) for e in exchanges(server)] == [("123456", "mcp")]
    assert (pc.home / "client_token.bin").read_bytes() == upload and pc.saved()["token"] == server.token


@pytest.mark.parametrize("old", ["ignores_purpose", "rejects_422"])
def test_setup_old_server_saves_nothing(pc, server, old):
    pc.config(server.url)
    pc.token(server.url, "esl_ct_upload", "client_token.bin")
    upload = (pc.home / "client_token.bin").read_bytes()
    state = pc.cli("claude")
    before = state.read_text()
    if old == "ignores_purpose":
        server.exchange_token = "esl_ct_old"
    else:
        server.exchange_422 = True
    r = pc.launch("mcp", inputs=["123456"])
    out = r.stdout.decode("utf-8")
    assert r.returncode == 1 and "v0.27.0 이상으로 업데이트" in out and "CLI 설정은 바꾸지 않았습니다" in out, (out, r.stderr)
    assert not (pc.home / "mcp_token.bin").exists() and "esl_ct_old" not in out
    assert (pc.home / "client_token.bin").read_bytes() == upload
    assert len(exchanges(server)) == 1 and pc.calls() == [] and state.read_text() == before


def test_setup_one_cli_and_add_failure(pc, server):
    pc.config(server.url)
    pc.token(server.url, server.token)
    pc.cli("gemini")
    r = pc.launch("mcp")
    out = r.stdout.decode("utf-8")
    assert r.returncode == 0 and "설치되어 있지 않음 - 건너뜀" in out and "ASK" not in out, (out, r.stderr)
    pc.cli("claude", fail_add=True)
    r = pc.launch("mcp")
    out = r.stdout.decode("utf-8")
    assert r.returncode == 1 and "등록 실패" in out and "boom" in out and "등록됨" in out, (out, r.stderr)


def test_setup_no_cli_fails(pc, server):
    pc.config(server.url)
    pc.token(server.url, server.token)
    r = pc.launch("mcp")
    assert r.returncode == 1 and "찾지 못했습니다" in r.stdout.decode("utf-8"), r.stderr


@pytest.mark.parametrize("status,word", [(404, "mcp.enabled"), (500, "연결")])
def test_setup_verify_failure_leaves_cli_untouched(pc, server, status, word):
    pc.config(server.url)
    pc.token(server.url, server.token)
    state = pc.cli("claude")
    before = state.read_text()
    server.status = status
    r = pc.launch("mcp")
    out = r.stdout.decode("utf-8")
    assert r.returncode == 1 and word in out and "CLI 설정은 바꾸지 않았습니다" in out, (out, r.stderr)
    assert pc.calls() == [] and state.read_text() == before and "이어 올립니다" not in out


def test_setup_asks_code_again_on_401(pc, server):
    pc.config(server.url)
    pc.token(server.url, "esl_at_revoked")
    pc.token(server.url, "esl_ct_upload", "client_token.bin")
    upload = (pc.home / "client_token.bin").read_bytes()
    pc.cli("claude")
    r = pc.launch("mcp", inputs=["123456"])
    out = r.stdout.decode("utf-8")
    assert r.returncode == 0 and "다시 연결" in out and "등록됨" in out, (out, r.stderr)
    assert exchanges(server)[0]["purpose"] == "mcp" and pc.saved()["token"] == server.token
    assert (pc.home / "client_token.bin").read_bytes() == upload


# ---- 저장소 ESL_mcp.bat ---------------------------------------------------------------------------

def test_start_runs_deployed_bat(pc):
    pc.config("", deploy_dir=str(pc.dep))
    log = pc.root / "cmd.log"
    cmd = pc.bin / "cmd.exe"
    cmd.write_text(f"#!/bin/sh\necho \"$PWD $*\" >> '{log}'\n")
    cmd.chmod(0o755)

    def start(code):
        return subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-File", os.path.join(WIN, "esl_mcp_setup.ps1"),
                               "-Start", "-UpdateExit", str(code)], capture_output=True, text=True, timeout=120, env=pc.env())

    r = start(1)
    assert r.returncode == 1 and "배포된 연결 도구가 없습니다" in r.stdout and not log.exists(), (r.stdout, r.stderr)
    (pc.dep / "current" / "ESL_mcp.bat").write_text("x")
    r = start(1)
    assert r.returncode == 0 and "경고" in r.stdout, (r.stdout, r.stderr)
    assert log.read_text().strip() == f"{pc.dep / 'current'} /c .\\ESL_mcp.bat"
    r = start(0)
    assert r.returncode == 0 and "경고" not in r.stdout


def test_root_bat_and_launcher_template(tmp_path):
    raw = open(os.path.join(ROOT, "ESL_mcp.bat"), "rb").read()
    text = raw.decode("ascii")
    assert raw.count(b"\n") == raw.count(b"\r\n")
    assert text.index(r"scripts\windows\update.ps1") < text.index('esl_mcp_setup.ps1" -Start -UpdateExit %ESL_UPDATE_EXIT%')
    s = tmp_path / "t.ps1"
    s.write_text(f". '{os.path.join(WIN, 'esl_deploy_lib.ps1')}'\nGet-LauncherBat 'mcp'\n", encoding="utf-8")
    r = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-File", str(s)], capture_output=True, text=True, timeout=120)
    assert '-File "%~dp0esl_launch.ps1" -Mode mcp %*' in r.stdout and r.stdout.isascii(), r.stderr


def test_cmd_line_for_cmd_shim(tmp_path):
    """Windows 의 .cmd 호출 문자열: 공백·괄호 있는 경로와 인수에 따옴표, 바깥 한 쌍."""
    src = open(os.path.join(WIN, "esl_mcp_setup.ps1"), encoding="utf-8-sig").read()
    fn = src[src.index("function Format-McpCmdLine"):src.index("function Invoke-McpCli")]
    s = tmp_path / "t.ps1"
    s.write_text(fn + r"""
Format-McpCmdLine 'C:\Users\A B\npm\claude.cmd' @('mcp', '--', '-File', 'C:\x (1)\esl_launch.ps1')
""", encoding="utf-8")
    r = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-File", str(s)], capture_output=True, text=True, timeout=120)
    assert r.stdout.strip() == r'/d /s /c ""C:\Users\A B\npm\claude.cmd" mcp -- -File "C:\x (1)\esl_launch.ps1""', r.stderr


# ---- 오류 문구·프로젝트 이름·런처 종료 코드 -----------------------------------------------------------

@pytest.mark.parametrize("case", ["down", "down_new_code", "http500", "http403"])
def test_setup_errors_hide_internals(pc, server, case):
    pc.config(server.url)
    if case == "down_new_code":
        server.close()
    else:
        pc.token(server.url, server.token)
        if case == "down":
            server.close()
        else:
            server.status = int(case[4:])
    r = pc.launch("mcp", inputs=["123456"])
    out = r.stdout.decode("utf-8")
    assert r.returncode == 1 and "ESL 서버에 연결하지 못했습니다" in out and "ESL_mcp.bat" in out, (out, r.stderr)
    for word in ("/mcp/stream", "/client-tokens", "POST", "HTTP ", "SECRET-BODY", "다시 시도 ("):
        assert word not in out, (word, out)


def test_setup_shows_project_name(pc, server):
    pc.config(server.url)
    pc.cli("claude")
    server.project = {"id": "p-1", "name": "포장 낙하"}
    r = pc.launch("mcp", inputs=["123456"])
    out = r.stdout.decode("utf-8")
    assert r.returncode == 0 and "프로젝트 포장 낙하 의" in out and "프로젝트 p-1" not in out, (out, r.stderr)
    assert pc.saved()["project_name"] == "포장 낙하"
    out = pc.launch("mcp").stdout.decode("utf-8")        # 저장된 연결 재사용
    assert "프로젝트 포장 낙하 의" in out and len(exchanges(server)) == 1, out
    pc.token(server.url, server.token)                   # 이름 없는 예전 파일
    r = pc.launch("mcp")
    assert r.returncode == 0 and "프로젝트 p-1 의" in r.stdout.decode("utf-8"), r.stderr


def test_launcher_exit_code_only_for_mcp(tmp_path):
    s = tmp_path / "t.ps1"
    s.write_text(f". '{os.path.join(WIN, 'esl_deploy_lib.ps1')}'\n"
                 "foreach ($m in 'mcp','probe','extract','upload') { '=' + $m; Get-LauncherBat $m }\n", encoding="utf-8")
    r = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-File", str(s)], capture_output=True, text=True, timeout=120)
    parts = {}
    for line in r.stdout.splitlines():
        if line.startswith("="):
            cur = parts.setdefault(line[1:], [])
        elif line:
            cur.append(line)
    mcp = parts["mcp"]
    assert "read only" not in "\n".join(mcp) and "run jobs" in "\n".join(mcp)
    assert mcp[-7:] == [
        'echo.', 'if "%ESL_EXIT%"=="0" goto esl_pause', 'if defined ESL_MCP_FROM_ROOT goto esl_end',
        ':esl_pause', 'pause', ':esl_end', 'exit /b %ESL_EXIT%']
    assert mcp[-8] == 'set "ESL_EXIT=%errorlevel%"' and mcp[-9].endswith("-Mode mcp %*")
    for m in ("probe", "extract", "upload"):
        assert parts[m][-3:] == ["echo.", "pause", "exit /b 0"] and parts[m][-4].endswith(f"-Mode {m} %*")
        assert not any("ESL_EXIT" in x for x in parts[m])
    assert "$env:ESL_MCP_FROM_ROOT = '1'" in open(os.path.join(WIN, "esl_mcp_setup.ps1"), encoding="utf-8-sig").read()
