# Execute only against the isolated Compose project. Keep inherited daily settings out of subprocesses.
param([ValidateSet('baseline','assistant','index','transactions','routing','recovery','browser','reset','persistence','all')][string]$Suite='baseline',
      [string]$EvidenceDir='evidence/lab-runs')
$ErrorActionPreference='Stop'
Set-Location (Join-Path $PSScriptRoot '..')
if (-not (Test-Path -LiteralPath '.env.lab')) { throw '请先由 .env.lab.example 建立 .env.lab' }
foreach ($key in @('COMPOSE_PROJECT_NAME','INSTANCE_PREFIX','INSTANCE_ID','DAILY_SHOP_ENV','SERVER_PORT','MYSQL_PRIMARY_PORT','MYSQL_REPLICA_PORT','REDIS_PORT','DB_USER','DB_PASSWORD','MYSQL_ROOT_PASSWORD','MYSQL_RECOVERY_PORT','BACKEND_LOG','DB_ADMIN_USER','DB_ADMIN_PASSWORD')) {
    Remove-Item -LiteralPath ('Env:'+$key) -ErrorAction SilentlyContinue
}
foreach ($line in Get-Content -LiteralPath .env.lab -Encoding utf8) {
    if ($line -match '^([A-Z_0-9]+)=(.*)$') {Set-Item -Path ('Env:'+$Matches[1]) -Value $Matches[2].Trim('"')}
}
$env:API_BASE='http://127.0.0.1:48080/api/v1'
$env:DB_HOST='127.0.0.1'
$env:EVIDENCE_DIR=$EvidenceDir
$env:DB_ADMIN_PASSWORD=$env:MYSQL_ROOT_PASSWORD
function Invoke-LabScript([string]$File,[string[]]$Options=@()){
    & python -X utf8 -I -B "scripts/$File.py" @Options
    if ($LASTEXITCODE -ne 0) {throw "Lab failed: $File"}
}
Invoke-LabScript lab_guard
New-Item -ItemType Directory -Force -Path $EvidenceDir | Out-Null
if ($Suite -eq 'persistence') {
    & python -X utf8 -I -B tests/compose-persistence.py
    if ($LASTEXITCODE -ne 0) {throw "保卷重启核对失败"}
    return
}
if ($Suite -eq 'reset') { Invoke-LabScript lab_guard @('--reset'); return }
if ($Suite -in 'baseline','all'){Invoke-LabScript verify_baseline}
if ($Suite -in 'assistant','all'){Invoke-LabScript verify_assistant}
if ($Suite -in 'index','all'){Invoke-LabScript index_experiments}
if ($Suite -in 'transactions','all'){
    Invoke-LabScript verify_p0_fixes
    Invoke-LabScript verify_m2
    Invoke-LabScript verify_rollback
}
if ($Suite -in 'routing','all'){
    Invoke-LabScript verify_read_routing
    Invoke-LabScript verify_b2_cache_recovery
    Invoke-LabScript verify_analytics_fallback
}
if ($Suite -in 'recovery','all'){Invoke-LabScript recovery_live_drill}
if ($Suite -in 'browser','all'){
    Invoke-LabScript lab_guard @('--reset')
    try {
        & node tools/cart-lab.mjs | Tee-Object -FilePath "$EvidenceDir/browser.txt"
        if ($LASTEXITCODE -ne 0) {throw '浏览器验收失败'}
    } finally {
        Invoke-LabScript lab_guard @('--reset')
    }
}
