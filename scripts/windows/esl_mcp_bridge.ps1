# esl_mcp_bridge.ps1 -- Claude Code·Gemini CLI 의 stdio MCP <-> ESL 서버 POST <server_url>/api/mcp/stream (계약 docs/contracts/esl_mcp.md §4)
#   CLI 가 current\esl_launch.ps1 -Mode mcp-bridge 로 실행한다.
#
# 표준 출력은 JSON-RPC 전용(UTF-8 BOM 없음, 한 줄 = 메시지 하나). 안내는 표준 오류로만 쓰고 Write-Host 를 쓰지 않는다.
# 메시지는 다시 직렬화하지 않고 받은 문자열 그대로 보낸다. 토큰·응답 본문은 로그에 남기지 않는다.
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$WarningPreference = 'SilentlyContinue'
$McpUtf8 = New-Object Text.UTF8Encoding($false)
$McpOut = [Console]::OpenStandardOutput()
$McpErr = [Console]::OpenStandardError()
$McpTimeoutSec = 120

function Write-McpLine($Stream, [string]$Text) {
    $b = $McpUtf8.GetBytes($Text + "`n")
    $Stream.Write($b, 0, $b.Length)
    $Stream.Flush()
}

# CLI 가 환경 변수를 일부만 넘기면 OS 가 없어 DPAPI 를 못 쓴다고 판단한다
if (-not $env:OS -and [Environment]::OSVersion.Platform -eq [PlatformID]::Win32NT) { $env:OS = 'Windows_NT' }
# pwsh 7 창에서 CLI 를 켜면 PSModulePath 때문에 5.1 이 DPAPI 모듈을 자동으로 못 불러온다
if ($PSVersionTable.PSEdition -eq 'Desktop') {
    try { Import-Module (Join-Path $PSHOME 'Modules\Microsoft.PowerShell.Security\Microsoft.PowerShell.Security.psd1') } catch { }
}

. (Join-Path $PSScriptRoot 'esl_upload_lib.ps1')
# 업로드 라이브러리의 안내는 Write-Host(= 표준 출력)라 끈다
function Say([string]$Message, [string]$Color = 'Gray') { }

# 설정의 서버 주소 + 저장된 MCP 연결(mcp_token.bin). 주소가 없거나 잘못되면 $null, 연결이 없으면 Token = ''
function Open-McpContext {
    try {
        $path = Join-Path (Get-EslHome) 'esl_deploy.json'
        $cfg = [IO.File]::ReadAllText($path) | ConvertFrom-Json
        $url = ConvertTo-EslServerUrl ([string]$cfg.server_url)
        if (-not $url) { return $null }
        $ctx = New-EslContext $url (New-EslHttpClient $url $McpTimeoutSec 1) 1
        Set-EslMcpTokenPath $ctx
        $info = Read-EslToken $ctx
        if ($info) { $ctx.Token = [string]$info.token }
        return $ctx
    }
    catch { return $null }
}

# 최상위 "id" 의 원문(숫자·문자열 형식 그대로). 없으면(알림) $null
function Get-McpRawId([string]$Line) {
    $depth = 0; $prev = ''; $key = ''
    foreach ($m in [regex]::Matches($Line, '"(?>[^"\\]+|\\.)*"|[{}\[\]:,]|[^\s{}\[\]:,"]+')) {
        $t = $m.Value
        if ($depth -eq 1 -and $prev -eq ':' -and $key -ceq '"id"') {
            if ($t -eq 'null' -or $t -eq '{' -or $t -eq '[') { return $null }
            return $t
        }
        if ($t -eq '{' -or $t -eq '[') { $depth++ }
        elseif ($t -eq '}' -or $t -eq ']') { $depth-- }
        elseif ($t -eq ':') { $key = $prev }
        $prev = $t
    }
    return $null
}

function Write-McpError([string]$Line, [string]$Message) {
    Write-McpLine $McpErr ('[esl-platform] ' + $Message)
    $id = Get-McpRawId $Line
    if ($null -eq $id) { return }
    $msg = ConvertTo-Json -InputObject $Message -Compress
    Write-McpLine $McpOut ('{"jsonrpc":"2.0","id":' + $id + ',"error":{"code":-32000,"message":' + $msg + '}}')
}

# 요청 한 번(재시도 없음). Status 0 = 네트워크 오류·시간 초과
function Send-McpRequest($Ctx, [string]$Line) {
    $req = New-Object System.Net.Http.HttpRequestMessage((New-Object System.Net.Http.HttpMethod('POST')), ($Ctx.ApiBase + '/mcp/stream'))
    try {
        [void]$req.Headers.TryAddWithoutValidation('X-ESL-Request', '1')
        [void]$req.Headers.TryAddWithoutValidation('Accept', 'application/json, text/event-stream')
        [void]$req.Headers.TryAddWithoutValidation('Authorization', 'Bearer ' + $Ctx.Token)
        $req.Content = New-Object System.Net.Http.ByteArrayContent(, $McpUtf8.GetBytes($Line))
        $req.Content.Headers.ContentType = New-Object System.Net.Http.Headers.MediaTypeHeaderValue('application/json')
        $resp = $Ctx.Client.SendAsync($req).GetAwaiter().GetResult()
        try {
            $text = $McpUtf8.GetString($resp.Content.ReadAsByteArrayAsync().GetAwaiter().GetResult())
            return [pscustomobject]@{ Status = [int]$resp.StatusCode; Text = $text }
        }
        finally { $resp.Dispose() }
    }
    catch { return [pscustomobject]@{ Status = 0; Text = '' } }
    finally { $req.Dispose() }
}

function Invoke-McpLine([string]$Line) {
    if (-not $script:McpCtx -or -not $script:McpCtx.Token) { $script:McpCtx = Open-McpContext }
    if (-not $script:McpCtx -or -not $script:McpCtx.Token) {
        Write-McpError $Line 'ESL 에 연결되어 있지 않거나 연결이 만료되었습니다. ESL_mcp.bat 을 실행해 연결하세요.'
        return
    }
    $r = Send-McpRequest $script:McpCtx $Line
    if ($r.Status -eq 401) {
        $new = Open-McpContext
        if ($new -and $new.Token -and ($new.Token -cne $script:McpCtx.Token -or $new.ServerUrl -cne $script:McpCtx.ServerUrl)) {
            $script:McpCtx = $new
            $r = Send-McpRequest $new $Line
        }
    }
    if ($r.Status -eq 202) { return }
    $body = ($r.Text.TrimStart([char]0xFEFF) -replace '[\r\n]+', ' ').Trim()
    # 200 응답과 JSON 형식 오류(400)는 서버의 JSON-RPC 메시지 그대로
    if (($r.Status -eq 200 -or $r.Status -eq 400) -and $body.StartsWith('{') -and $body.Contains('"jsonrpc"')) {
        Write-McpLine $McpOut $body
        return
    }
    $why = switch ($r.Status) {
        0 { 'ESL 서버에 연결할 수 없습니다. 네트워크와 서버 주소를 확인하세요.' }
        401 { 'AI 도구 연결이 만료되었거나 폐기되었습니다. ESL_mcp.bat 을 다시 실행해 새 코드로 연결하세요.' }
        403 { '이 연결로는 사용할 수 없습니다. ESL_mcp.bat 을 다시 실행하세요.' }
        404 { '서버를 v0.27.0 이상으로 업데이트하거나 서버 설정 mcp.enabled 를 확인하세요.' }
        default { "ESL 서버가 요청을 처리하지 못했습니다(HTTP $($r.Status)). 잠시 뒤 다시 시도하세요." }
    }
    Write-McpError $Line $why
}

$McpCtx = $null
$reader = New-Object IO.StreamReader([Console]::OpenStandardInput(), $McpUtf8, $true)
while ($null -ne ($line = $reader.ReadLine())) {
    $line = $line.Trim([char]0xFEFF).Trim()
    if (-not $line) { continue }
    try { Invoke-McpLine $line }
    catch {
        try { Write-McpError $line 'ESL 연결 도구에서 오류가 났습니다. CLI 를 다시 시작하세요.' }
        catch { break }   # 표준 출력이 닫힘(CLI 종료)
    }
}
exit 0
