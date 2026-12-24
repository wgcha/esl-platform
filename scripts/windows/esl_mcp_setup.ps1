# esl_mcp_setup.ps1 -- ESL MCP(조회·Case 생성·계산 실행) 연결을 Claude Code CLI·Gemini CLI 에 등록 (계약 docs/contracts/esl_mcp.md §4)
#
#   current\ESL_mcp.bat -> esl_launch.ps1 -Mode mcp -> 이 스크립트 : 서버 주소 -> PC 연결 -> 서버 확인 -> CLI 등록 -> 결과
#   저장소 ESL_mcp.bat  -> update.ps1 다음에 -Start               : 배포된 current\ESL_mcp.bat 실행
#
# 토큰은 CLI 설정에 적지 않는다(MCP 전용, DPAPI mcp_token.bin 만, 브리지가 읽음). 서버 확인이 실패하면 CLI 설정을 바꾸지 않는다.
[CmdletBinding()]
param(
    [switch]$Start,
    [int]$UpdateExit = 0
)

$ErrorActionPreference = 'Stop'
$McpName = 'esl-platform'
$McpCliTimeoutSec = 120
$McpDownMessage = 'ESL 서버에 연결하지 못했습니다. 네트워크와 서버 주소를 확인하고 서버가 켜져 있는지 확인한 뒤 ESL_mcp.bat 을 다시 실행하세요.'
$McpHttpMessage = 'ESL 서버에 연결하지 못했습니다. 잠시 뒤 ESL_mcp.bat 을 다시 실행하고, 계속되면 서버 관리자에게 알려 주세요.'

. (Join-Path $PSScriptRoot 'esl_upload_lib.ps1')

function Read-McpConfig([string]$Path) {
    if (Test-Path -LiteralPath $Path -PathType Leaf) {
        try { return ([IO.File]::ReadAllText($Path) | ConvertFrom-Json) }
        catch { throw "설정 파일 JSON 오류: $Path ($($_.Exception.Message))" }
    }
    return (New-Object psobject -Property @{ server_url = '' })
}

# 저장소의 ESL_mcp.bat: 설정 deploy_dir 에 배포된 current 폴더(그 안의 ESL_mcp.bat 을 실행). 없으면 ''
function Get-McpDeployedDir {
    $cfg = Read-McpConfig (Join-Path (Get-EslHome) 'esl_deploy.json')
    $dir = ''
    if ($cfg.PSObject.Properties.Name -contains 'deploy_dir') { $dir = [Environment]::ExpandEnvironmentVariables(([string]$cfg.deploy_dir).Trim()) }
    if (-not $dir) { $dir = Join-Path (Get-EslHome) 'app' }
    $current = Join-Path $dir 'current'
    if (Test-Path -LiteralPath (Join-Path $current 'ESL_mcp.bat') -PathType Leaf) { return $current }
    Say "[오류] 배포된 연결 도구가 없습니다: $current" 'Red'
    Say '  위 업데이트 메시지를 확인해 고친 뒤 ESL_mcp.bat 을 다시 실행하세요.' 'Yellow'
    return ''
}

# 서버에 initialize, tools/list 를 실제로 보낸다. 성공하면 도구 수, 401 이면 인증 오류를 던진다.
function Test-McpServer($Ctx) {
    $calls = @(
        @{ jsonrpc = '2.0'; id = 1; method = 'initialize'; params = @{ protocolVersion = '2025-06-18'; capabilities = @{}; clientInfo = @{ name = 'esl-mcp-setup'; version = '1' } } },
        @{ jsonrpc = '2.0'; id = 2; method = 'tools/list' }
    )
    $last = $null
    foreach ($c in $calls) {
        try { $r = Invoke-EslHttp $Ctx 'POST' '/mcp/stream' $c }
        catch {
            if (Test-EslAuthError $_) { throw }
            throw $McpDownMessage
        }
        if ($r.Status -eq 404) { throw '서버를 v0.27.0 이상으로 업데이트하거나 서버 설정 mcp.enabled 를 확인하세요.' }
        if ($r.Status -ne 200 -or -not $r.Json -or -not $r.Json.result) { throw $McpHttpMessage }
        $last = $r.Json.result
    }
    $n = @($last.tools).Count
    if ($n -lt 1) { throw '서버가 도구를 알려 주지 않았습니다. 서버 버전을 확인하세요.' }
    return $n
}

# .exe/.cmd 만(.ps1 shim 은 '--' 를 먹는다)
function Find-McpCli([string]$Name) {
    foreach ($ext in @('.exe', '.cmd')) {
        $c = @(Get-Command -Name ($Name + $ext) -CommandType Application -ErrorAction SilentlyContinue)
        if ($c.Count -gt 0) { return $c[0].Source }
    }
    return ''
}

# cmd.exe /s /c 는 바깥 따옴표 한 쌍만 벗긴다: 경로·인수에 공백이 있어도 깨지지 않는다
function Format-McpCmdLine([string]$Exe, [string[]]$CliArgs) {
    $parts = @('"' + $Exe + '"')
    foreach ($a in $CliArgs) {
        if ($a -match '^[A-Za-z0-9_.:\\/=-]+$') { $parts += $a } else { $parts += ('"' + $a + '"') }
    }
    return ('/d /s /c "' + ($parts -join ' ') + '"')
}

function Invoke-McpCli([string]$Exe, [string[]]$CliArgs) {
    if ((Test-EslWindows) -and $Exe -match '\.cmd$') {
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $env:ComSpec
        $psi.Arguments = Format-McpCmdLine $Exe $CliArgs
        $psi.UseShellExecute = $false
        $psi.RedirectStandardOutput = $true
        $psi.RedirectStandardError = $true
        $p = [Diagnostics.Process]::Start($psi)
        $out = $p.StandardOutput.ReadToEndAsync()
        $err = $p.StandardError.ReadToEndAsync()
        if (-not $p.WaitForExit($McpCliTimeoutSec * 1000)) {
            try { $p.Kill() } catch { }
            return [pscustomobject]@{ Code = 1; Output = @('응답이 없습니다(시간 초과).') }
        }
        $text = $out.Result + $err.Result
        return [pscustomobject]@{ Code = $p.ExitCode; Output = @($text -split "`r?`n" | Where-Object { $_ }) }
    }
    # PS 5.1: 네이티브 명령의 stderr 가 Stop 에서 예외가 되지 않게
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $lines = & $Exe @CliArgs 2>&1 | ForEach-Object { "$_" }
        $code = $LASTEXITCODE
    }
    finally { $ErrorActionPreference = $old }
    return [pscustomobject]@{ Code = $code; Output = @($lines) }
}

# 같은 이름만 지우고 다시 등록(없으면 remove 가 실패해도 된다). 자동 승인(--trust)은 켜지 않는다.
function Register-McpCli([string]$Cli, [string]$Exe, [string]$Launcher) {
    $run = @('-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', $Launcher, '-Mode', 'mcp-bridge')
    [void](Invoke-McpCli $Exe @('mcp', 'remove', '-s', 'user', $McpName))
    # '--' 위치: claude 는 명령 앞, gemini 는 명령 뒤
    if ($Cli -eq 'claude') { $add = @('mcp', 'add', '-s', 'user', $McpName, '--', 'powershell.exe') + $run }
    else { $add = @('mcp', 'add', '-s', 'user', $McpName, 'powershell.exe', '--') + $run }
    return (Invoke-McpCli $Exe $add)
}

function Invoke-McpSetup {
    $configPath = Join-Path (Get-EslHome) 'esl_deploy.json'
    $launcher = Join-Path (Join-Path (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)) 'current') 'esl_launch.ps1'
    Say 'Claude Code·Gemini CLI 에서 ESL 결과를 묻고 Case 생성·계산 실행까지 할 수 있게 연결합니다.' 'Cyan'

    # 1) 서버 주소  2) PC 연결  3) 서버 확인
    New-Item -ItemType Directory -Force -Path (Get-EslHome) | Out-Null
    $url = Get-EslServerUrl $configPath (Read-McpConfig $configPath)
    $ctx = New-EslContext $url $null 1
    $ctx.Retries = 0      # 재시도 안내에는 내부 오류 문구가 섞인다. 다시 실행하면 된다
    Set-EslMcpTokenPath $ctx
    try {
        [void](Connect-EslClient $ctx -Purpose 'mcp')
        try { $tools = Test-McpServer $ctx }
        catch {
            if (-not (Test-EslAuthError $_)) { throw }
            Say '  저장된 AI 도구 연결이 거부되었습니다. 새 코드로 다시 연결합니다.' 'Yellow'
            [void](Connect-EslClient $ctx -Force -Purpose 'mcp')
            $tools = Test-McpServer $ctx
        }
    }
    catch {
        $why = $_.Exception.Message
        if (Test-EslAuthError $_) { $why = '서버가 AI 도구 연결을 거부했습니다. ESL 화면에서 새 코드를 만들어 ESL_mcp.bat 을 다시 실행하세요.' }
        Say "[오류] $why" 'Red'
        Say "  CLI 설정은 바꾸지 않았습니다. 서버: $url (주소 수정: $configPath)" 'Yellow'
        return 1
    }
    Say "  서버 확인 완료: 도구 ${tools}개" 'Green'

    # 4) 설치된 CLI 마다 등록
    $rows = @()
    $ok = 0; $failed = 0
    foreach ($cli in @('claude', 'gemini')) {
        $exe = Find-McpCli $cli
        if (-not $exe) { $rows += [pscustomobject]@{ CLI = $cli; Result = '설치되어 있지 않음 - 건너뜀' }; continue }
        try { $r = Register-McpCli $cli $exe $launcher }
        catch { $r = [pscustomobject]@{ Code = 1; Output = @($_.Exception.Message) } }
        if ($r.Code -eq 0) { $ok++; $rows += [pscustomobject]@{ CLI = $cli; Result = '등록됨' } }
        else {
            $failed++
            $rows += [pscustomobject]@{ CLI = $cli; Result = '등록 실패' }
            foreach ($l in @($r.Output | Select-Object -Last 5)) { Say "    ${cli}: $l" 'Yellow' }
        }
    }

    $project = [string]$ctx.ProjectName
    if (-not $project) { $project = [string]$ctx.ProjectId }

    # 5) 결과
    Say ''
    Say '  CLI       결과'
    foreach ($row in $rows) { Say ('  {0,-9} {1}' -f $row.CLI, $row.Result) }
    Say ''
    if ($ok -eq 0 -and $failed -eq 0) {
        Say '[오류] Claude Code 나 Gemini CLI 를 찾지 못했습니다. 설치한 뒤 ESL_mcp.bat 을 다시 실행하세요.' 'Red'
        return 1
    }
    if ($ok -gt 0) {
        Say '  CLI 를 다시 시작한 뒤 이렇게 말해 보세요: "ESL Case 목록 보여줘", "가장 최근 Case 의 ESL 계산 계획을 보여 줘"' 'Cyan'
        Say "  프로젝트 $project 의 조회, Case 생성, 계산 실행을 할 수 있습니다(무거운 계산은 계획을 보여 주고 확인한 뒤 실행)." 'DarkGray'
        Say '  t* 확정·지지점·재료·라이브러리 등록·삭제는 웹에서만 합니다. 사용 기록이 남습니다.' 'DarkGray'
        Say "  올리기 도구의 연결과 별개입니다. 끊으려면 ESL 화면 '연결된 PC' 에서 MCP 항목을 폐기하세요." 'DarkGray'
    }
    if ($failed -gt 0) { return 1 }
    return 0
}

try {
    if ($Start) {
        $current = Get-McpDeployedDir
        if (-not $current) { exit 1 }
        if ($UpdateExit -ne 0) { Say '[경고] 업데이트에 실패한 항목이 있습니다. 배포된 도구로 연결을 계속합니다.' 'Yellow' }
        # 함수 밖에서 실행해야 질문(서버 주소·연결 코드)이 창에 그대로 보인다. 상대 이름이라 경로의 공백·괄호에 안전
        Set-Location -LiteralPath $current
        $env:ESL_MCP_FROM_ROOT = '1'      # 실패 때 pause 는 저장소 ESL_mcp.bat 이 한 번만
        & cmd.exe /c '.\ESL_mcp.bat'
        exit $LASTEXITCODE
    }
    exit (Invoke-McpSetup)
}
catch {
    Say "[오류] $($_.Exception.Message)" 'Red'
    exit 1
}
