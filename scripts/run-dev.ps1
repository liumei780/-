param([ValidateSet('backend','frontend')][string]$Name, [string]$Project)
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot "..\$Name")
if ($Name -eq 'backend') { & mvn.cmd -q -DskipTests spring-boot:run }
else { & npm.cmd run dev }
exit $LASTEXITCODE
