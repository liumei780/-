# Simulate failure paths without opening a port, starting Docker or spawning workers.
$ErrorActionPreference='Stop'
$repo=Split-Path $PSScriptRoot -Parent
$work=Join-Path ([IO.Path]::GetTempPath()) ('shop-start-'+[guid]::NewGuid().ToString('N'))
$null=New-Item -ItemType Directory -Path "$work\scripts" -Force
Copy-Item -LiteralPath "$repo\scripts\project-env.ps1" -Destination "$work\scripts"
Copy-Item -LiteralPath "$repo\.env.lab.example" -Destination "$work\.env.lab"
$start=Get-Content -LiteralPath "$repo\start.ps1" -Raw -Encoding utf8
$start=$start.Replace('docker compose','Invoke-MockEngine compose').Replace('docker inspect','Invoke-MockEngine inspect')
$start=$start.Replace('[Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port','$global:Ports')
$start=$start.Replace('Start-Process','Invoke-UnexpectedWorker')
if ($start -match 'docker compose|docker inspect|Start-Process|GetActiveTcpListeners') {throw 'Unexpected real command'}
$start | Set-Content -LiteralPath "$work\start.ps1" -Encoding utf8
function Invoke-UnexpectedWorker {throw 'worker should not start'}
function Invoke-MockEngine {
    $global:LASTEXITCODE=0
    if ($args -contains 'port') {return '127.0.0.1:9999'}
    if ($args -contains 'up') {$global:Up++; if ($global:Scenario -eq 'compose-failed') {$global:LASTEXITCODE=1}; return}
    if ($args -contains 'mysql-replica-init') {if ($global:Scenario -eq 'missing-init') {return}; return 'init-stub'}
    if ($args -contains 'inspect' -and $args -contains 'init-stub') {return '1'}
    throw 'unexpected Docker command'
}
Push-Location $work
try {
    $cases=[ordered]@{'foreign-backend'='端口 48080';'foreign-frontend'='端口 45173';'compose-failed'='up 失败';'missing-init'='缺少 mysql-replica-init';'init-failed'='未成功退出'}
    foreach($case in $cases.Keys){
        $global:Scenario=$case
        $global:Up=0
        $global:Ports=@()
        if($case -eq 'foreign-backend') {$global:Ports=@(48080)}
        if($case -eq 'foreign-frontend') {$global:Ports=@(45173)}
        $reason=''
        try {& "$work\start.ps1" -Mode app -EnvFile .env.lab *> $null}
        catch {$reason=$_.Exception.Message}
        if ($reason -notlike "*$($cases[$case])*" -or $global:Up -ne [int]($case -notlike 'foreign-*')) {throw "unexpected handling of $case ($reason)"}
        Write-Output "PASS simulated $case, compose up calls=$global:Up"
    }
} finally {
    Pop-Location
    if ((Resolve-Path $work).Path -eq $work -and (Split-Path $work -Leaf) -match '^shop-start-[a-f0-9]{32}$') {
        Remove-Item -LiteralPath $work -Recurse -Force
    }
}
