# 停止本项目进程与容器；仅终止可确认归属的进程；数据卷保留。
param([string]$EnvFile = ".env")
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path $PSScriptRoot).Path
Set-Location $Root
if (-not (Test-Path $EnvFile)) { throw "配置文件不存在: $EnvFile" }
. (Join-Path $Root "scripts\project-env.ps1")
Import-ShopSettings $EnvFile
$Project = if ($env:COMPOSE_PROJECT_NAME) { $env:COMPOSE_PROJECT_NAME } else { "daily-shop" }
foreach ($name in @("backend", "frontend")) {
    $pidFile = "logs\$Project\$name.pid"
    if (-not (Test-Path $pidFile)) { continue }
    $raw = Get-Content $pidFile -Raw
    try { $rec = $raw | ConvertFrom-Json } catch { Write-Warning "$name PID 文件非结构化记录，拒绝终止"; continue }
    if ($rec.project -ne $Project -or $rec.name -ne $name -or -not $rec.pid -or -not $rec.startTime -or -not $rec.root) { Write-Warning "$name PID 记录缺字段，拒绝终止"; continue }
    if ([IO.Path]::GetFullPath($rec.root).TrimEnd('\') -ne $Root.TrimEnd('\')) { Write-Warning "$name PID 记录项目路径不符，拒绝终止"; continue }
    $procId = [int]$rec.pid
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$procId" -ErrorAction SilentlyContinue
    if (-not $proc) { Write-Warning "未找到 $name 进程，跳过"; continue }
    $recTime = ([datetime]$rec.startTime).ToUniversalTime()
    $realTime = $proc.CreationDate.ToUniversalTime()
    if ([Math]::Abs(($realTime - $recTime).TotalMilliseconds) -gt 1) { Write-Warning "$name PID $procId 创建时间不符（疑似 PID 复用），拒绝终止"; continue }
    $cmd = if ($proc.CommandLine) { $proc.CommandLine } else { "" }
    $owned = ($proc.Name -in @('powershell.exe','pwsh.exe')) -and $cmd.Contains((Join-Path $Root 'scripts\run-dev.ps1')) -and $cmd.EndsWith("-Name $name -Project $Project")
    if (-not $owned) { Write-Warning "$name PID $procId 命令行无法确认属于本项目，拒绝终止"; continue }
    Write-Host "停止 $name (PID $procId)..."
    taskkill /PID $procId /T /F 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "终止失败，保留 PID 文件" }
    Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
}
Write-Host "停止 Compose 项目 $Project（保留数据卷）..."
docker compose --env-file $EnvFile -p $Project --profile app stop
if ($LASTEXITCODE -ne 0) { throw "Compose 停止失败" }
