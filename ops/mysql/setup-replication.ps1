param([string]$EnvFile = ".env", [string]$Project = "")
$ErrorActionPreference = "Stop"
Push-Location (Join-Path $PSScriptRoot "..\..")
try {
    $argsList = @("compose","--env-file",$EnvFile)
    if ($Project) { $argsList += @("-p",$Project) }
    & docker @argsList --profile app run --rm -T --no-deps mysql-replica-init
    if ($LASTEXITCODE -ne 0) { throw "复制校验失败，停止启动" }
} finally { Pop-Location }
