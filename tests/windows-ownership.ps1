# Only mock functions are used here. No real PID, Compose or taskkill invocation.
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$work = Join-Path ([IO.Path]::GetTempPath()) ('shop-owner-'+[guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path "$work\scripts","$work\logs\daily-shop-lab" -Force
Copy-Item -LiteralPath "$repo\scripts\project-env.ps1" -Destination "$work\scripts"
Copy-Item -LiteralPath "$repo\.env.lab.example" -Destination "$work\.env.lab"
$stop = Get-Content -LiteralPath "$repo\stop.ps1" -Raw -Encoding utf8
# Replace external calls before execution. Do not rely on executable name resolution.
$stop = $stop.Replace('taskkill /PID','Invoke-MockKill /PID').Replace('docker compose','Invoke-MockCompose compose').Replace('Get-CimInstance Win32_Process','Get-MockWorker Win32_Process')
if ($stop -match 'taskkill|docker compose|Get-CimInstance') {throw 'Unexpected command in stop script'}
$stop | Set-Content -LiteralPath "$work\stop.ps1" -Encoding UTF8
function Invoke-MockKill { $global:Calls++; $global:LASTEXITCODE=0 }
function Invoke-MockCompose { $global:LASTEXITCODE=0 }
function Get-MockWorker { return $global:Fixture }
Push-Location $work
try {
    foreach ($scenario in @('vite','unrelated-maven','reused-pid','wrong-root','unknown','own')) {
        $global:Calls=0
        $time=[datetime]::UtcNow
        $record=@{pid=2147483600;root=$work;project='daily-shop-lab';name='backend';startTime=$time.ToString('o')}
        $global:Fixture=[pscustomobject]@{Name='pwsh.exe';CreationDate=$time;CommandLine="pwsh -File $work\scripts\run-dev.ps1 -Name backend -Project daily-shop-lab"}
        switch($scenario) {
            'vite' {$global:Fixture.CommandLine='node C:\other\vite\bin\vite.js'}
            'unrelated-maven' {$global:Fixture.CommandLine='mvn spring-boot:run'}
            'reused-pid' {$global:Fixture.CreationDate=$time.AddSeconds(8)}
            'wrong-root' {$record.root='C:\other'}
            'unknown' {$global:Fixture=$null}
        }
        $record|ConvertTo-Json|Set-Content "$work\logs\daily-shop-lab\backend.pid" -Encoding utf8
        & "$work\stop.ps1" -EnvFile .env.lab *> $null
        if ($global:Calls -ne [int]($scenario -eq 'own')) {throw "unexpected stop decision: $scenario"}
        Write-Output "PASS $scenario mockStopCount=$global:Calls"
    }
} finally { Pop-Location }
