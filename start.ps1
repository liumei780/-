# 日常优选启动入口
# 用法： .\start.ps1 [-Mode dev|app]
param([ValidateSet("dev","app")][string]$Mode = "dev", [string]$EnvFile = ".env")
$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
Set-Location $Root
New-Item -ItemType Directory -Force -Path "logs" | Out-Null

. (Join-Path $Root "scripts\project-env.ps1")
if ($EnvFile -eq ".env" -and -not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    $envText = Get-Content ".env" -Raw
    $bytes = New-Object byte[] 36; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes); $jwt = [Convert]::ToBase64String($bytes)
    $envText = $envText -replace 'JWT_SECRET=.*', "JWT_SECRET=$jwt"
    Set-Content ".env" $envText -Encoding UTF8
    Write-Host "已从 .env.example 生成 .env 并生成独立 JWT 密钥"
}
if (-not (Test-Path $EnvFile)) { throw "配置文件不存在: $EnvFile" }
Import-ShopSettings $EnvFile
$expectedId = if ($env:INSTANCE_ID) { $env:INSTANCE_ID } else { "daily-shop" }
$Project = if ($env:COMPOSE_PROJECT_NAME) { $env:COMPOSE_PROJECT_NAME } else { "daily-shop" }
$Prefix = if ($env:INSTANCE_PREFIX) { $env:INSTANCE_PREFIX } else { "daily-shop" }
$BackendPort = if ($env:SERVER_PORT) { [int]$env:SERVER_PORT } else { 8080 }
$FrontendPort = if ($env:VITE_PORT) { [int]$env:VITE_PORT } else { 5173 }

if ($Project -notmatch '^[a-z0-9][a-z0-9_-]+$' -or $Project -ne $Prefix) { throw "配置中项目名称和容器前缀必须匹配" }
if ($Project -eq "daily-shop-lab" -and $expectedId -ne $Project) { throw "lab 实例名称不符" }
$pidDir = Join-Path $Root "logs\$Project"
New-Item -ItemType Directory -Force -Path $pidDir | Out-Null
function Start-ShopWorker([string]$Name) {
    $runner = Join-Path $Root 'scripts\run-dev.ps1'
    # No inherited console input pipe when invoked from a redirected parent process.
    $stdinPath = Join-Path $pidDir 'empty.stdin'
    if (-not (Test-Path -LiteralPath $stdinPath)) { [IO.File]::WriteAllBytes($stdinPath, [byte[]]@()) }
    $handle = Start-Process -FilePath (Get-Process -Id $PID).Path -ArgumentList "-NoProfile -NonInteractive -File `"$runner`" -Name $Name -Project $Project" `
        -WorkingDirectory $Root -WindowStyle Hidden -PassThru `
        -RedirectStandardInput $stdinPath -RedirectStandardOutput "$pidDir\$Name.log" -RedirectStandardError "$pidDir\$Name.err.log"
    @{pid=$handle.Id;startTime=$handle.StartTime.ToUniversalTime().ToString('o');root=$Root;project=$Project;name=$Name} |
        ConvertTo-Json -Compress | Set-Content -LiteralPath "$pidDir\$Name.pid" -Encoding UTF8
    return $handle
}

function Wait-Healthy([string]$Name, [int]$Tries = 90) {
    for ($i = 0; $i -lt $Tries; $i++) {
        if ((docker inspect -f '{{.State.Health.Status}}' $Name 2>$null) -eq "healthy") {
            Write-Host "  $Name healthy"; return
        }
        Start-Sleep -Seconds 2
    }
    throw "$Name 未在预期时间内 healthy，请查看 docker logs $Name"
}

if ($Mode -eq "app") {
    Write-Host "== 全栈 Compose 模式（项目 $Project） =="
    foreach ($service in @('backend','frontend')) {
        $port = if ($service -eq 'backend') { if ($env:APP_BACKEND_PORT) { [int]$env:APP_BACKEND_PORT } else {8080} } else { if ($env:APP_FRONTEND_PORT) {[int]$env:APP_FRONTEND_PORT} else {5173} }
        if ([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port -contains $port) {
            $mapping = docker compose --env-file $EnvFile -p $Project --profile app port $service $(if ($service -eq 'backend') {8080} else {80}) 2>$null
            if ($LASTEXITCODE -ne 0 -or $mapping -ne "127.0.0.1:$port") { throw "端口 $port 被其他应用占用" }
        }
    }
    docker compose --env-file $EnvFile -p $Project --profile app up -d --build
    if ($LASTEXITCODE -ne 0) { throw "docker compose up 失败" }
    $initId = "$(docker compose --env-file $EnvFile -p $Project --profile app ps -a -q mysql-replica-init)".Trim()
    if (-not $initId) { throw "缺少 mysql-replica-init 容器" }
    if ((docker inspect -f '{{.State.ExitCode}}' $initId) -ne "0") { throw "mysql-replica-init 未成功退出: exit=$(docker inspect -f '{{.State.ExitCode}}' $initId)" }
    $bid = "$(docker compose --env-file $EnvFile -p $Project --profile app ps -q backend)".Trim()
    $fid = "$(docker compose --env-file $EnvFile -p $Project --profile app ps -q frontend)".Trim()
    if (-not $bid -or -not $fid) { throw "backend/frontend 容器未创建" }
    $AppBackend = if ($env:APP_BACKEND_PORT) { [int]$env:APP_BACKEND_PORT } else { 8080 }
    $AppFrontend = if ($env:APP_FRONTEND_PORT) { [int]$env:APP_FRONTEND_PORT } else { 5173 }
    Wait-Healthy "$Prefix-mysql-primary"
    Wait-Healthy "$Prefix-mysql-replica"
    Wait-Healthy "$Prefix-redis"
    Wait-Healthy $bid 90
    Wait-Healthy $fid 60
    try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 "http://127.0.0.1:$AppFrontend/" } catch { throw "前端入口不可用: $_" }
    if ($r.StatusCode -ne 200 -or $r.Content -notmatch "日常优选") { throw "前端入口 HTTP $($r.StatusCode)" }
    $h = Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 "http://127.0.0.1:$AppFrontend/api/v1/health"
    $expectedId = if ($env:INSTANCE_ID) { $env:INSTANCE_ID } else { "daily-shop" }
    if ($h.StatusCode -ne 200 -or ($h.Content | ConvertFrom-Json).data.instanceId -ne $expectedId) { throw "经 Nginx 的健康检查 instanceId 不符，期望 $expectedId" }
    try { $login = Invoke-RestMethod -Method Post -TimeoutSec 5 -ContentType "application/json" -Uri "http://127.0.0.1:$AppFrontend/api/v1/auth/login" -Body '{"loginName":"buyer_a","password":"Passw0rd!"}'; if (-not $login.data.token) { throw '响应不含 token' } } catch { throw "经 Nginx 登录失败: $_" }
    Write-Host "全栈启动完成: http://127.0.0.1:$AppFrontend"
    exit 0
}

Write-Host "== 1/4 启动 MySQL 主从与 Redis（项目 $Project） =="
docker compose --env-file $EnvFile -p $Project up -d mysql-primary mysql-replica redis
if ($LASTEXITCODE -ne 0) { throw "docker compose up 失败" }
Wait-Healthy "$Prefix-mysql-primary"
Wait-Healthy "$Prefix-mysql-replica"
Wait-Healthy "$Prefix-redis"
Write-Host "== 2/4 初始化/校验主从复制 =="
& (Join-Path $Root "ops\mysql\setup-replication.ps1") -Project $Project -EnvFile $EnvFile

function Port-Listening([int]$Port) {
    return [bool](Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)
}
function Check-OwnBackend() {
    try {
        $r = Invoke-RestMethod -TimeoutSec 3 "http://127.0.0.1:$BackendPort/api/v1/health"
        return ($r.data.status -eq "UP" -and $r.data.instanceId -eq $expectedId)
    } catch { return $false }
}
if (Port-Listening $BackendPort) {
    if (-not (Check-OwnBackend)) { throw "端口 $BackendPort 被其他应用占用，拒绝启动" }
    Write-Host "== 3/4 后端 $BackendPort 已就绪，跳过 =="
} else {
    Write-Host "== 3/4 启动后端 :$BackendPort =="
    $backend = Start-ShopWorker backend
    $ok = $false
    for ($i = 0; $i -lt 90; $i++) {
        if (Check-OwnBackend) { $ok = $true; break }
        if ($backend.HasExited) { Remove-Item -LiteralPath "$pidDir/backend.pid" -ErrorAction SilentlyContinue; break }
        Start-Sleep -Seconds 2
    }
    if (-not $ok) { throw "后端未就绪，见 $pidDir" }
    Write-Host "  后端健康检查通过"
}
if (Port-Listening $FrontendPort) {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 "http://127.0.0.1:$FrontendPort/"
        if ($r.StatusCode -ne 200 -or $r.Content -notmatch "日常优选") { throw "前端标识不符" }
    } catch { throw "端口 $FrontendPort 被其他应用占用或前端不可用: $_" }
    Write-Host "== 4/4 前端 $FrontendPort 已就绪，跳过 =="
} else {
    Write-Host "== 4/4 启动前端 :$FrontendPort =="
    if (-not (Test-Path (Join-Path $Root "frontend\node_modules"))) {
        & npm.cmd install --prefix (Join-Path $Root "frontend") --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { throw "npm install failed" }
    }
    $frontend = Start-ShopWorker frontend
    $ok = $false
    for ($i = 0; $i -lt 60; $i++) {
        if ($frontend.HasExited) { Remove-Item -LiteralPath "$pidDir/frontend.pid" -ErrorAction SilentlyContinue; break }
        try {
            $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 "http://127.0.0.1:$FrontendPort/"
            if ($r.StatusCode -eq 200 -and $r.Content -match "日常优选") { $ok = $true; break }
        } catch { }
        Start-Sleep -Seconds 2
    }
    if (-not $ok) { throw "前端未就绪，见 $pidDir" }
    Write-Host "  前端页面就绪"
}
Write-Host ""
$proxy = Invoke-RestMethod -TimeoutSec 5 "http://127.0.0.1:$FrontendPort/api/v1/health"
if ($proxy.data.instanceId -ne $expectedId) { throw "前端代理指向错误实例" }
Write-Host "启动完成：前端 http://localhost:$FrontendPort  后端 http://localhost:$BackendPort/api/v1"
Write-Host "账号 buyer_a / buyer_b / clerk / ops，口令 Passw0rd!"
