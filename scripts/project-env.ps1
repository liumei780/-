# Bind operations to the file selected by the caller, not a previous shell session.
function Import-ShopSettings([string]$File) {
    $values = @{}
    foreach ($line in Get-Content -LiteralPath $File -Encoding UTF8) {
        if ($line.Trim() -match '^([A-Z][A-Z_0-9]*)=(.*)$') {
            $values[$Matches[1]] = $Matches[2].Trim().Trim('"')
        }
    }
    $project = $values.COMPOSE_PROJECT_NAME
    if (-not $project -or $project -notmatch '^[a-z0-9][a-z0-9_-]+$' -or $values.INSTANCE_PREFIX -ne $project) {
        throw '配置文件必须指定相同的项目名和容器前缀'
    }
    if ($project -eq 'daily-shop-lab' -or $values.DAILY_SHOP_ENV -eq 'lab' -or (Split-Path $File -Leaf) -like '.env.lab*') {
        $want=@{COMPOSE_PROJECT_NAME='daily-shop-lab';DAILY_SHOP_ENV='lab';INSTANCE_ID='daily-shop-lab';MYSQL_PRIMARY_PORT='4308';MYSQL_REPLICA_PORT='4309';REDIS_PORT='4379';SERVER_PORT='48080';APP_BACKEND_PORT='48080';APP_FRONTEND_PORT='45173';VITE_PORT='45173'}
        foreach ($key in $want.Keys) {
            if ($values[$key] -ne $want[$key]) { throw "lab 配置不符 $key" }
        }
    }
    if (!$values.INSTANCE_ID) { $values.INSTANCE_ID=$project }
    foreach ($key in 'APP_BACKEND_PORT','APP_FRONTEND_PORT','VITE_PORT','SERVER_PORT','VITE_PROXY_TARGET','DB_PRIMARY_HOST','DB_REPLICA_HOST','DB_ANALYTICS_HOST','REDIS_HOST','MODEL_BASE_URL','MODEL_NAME','MODEL_API_KEY','COMPOSE_PROFILES') {
        if (!$values.ContainsKey($key)) { Remove-Item -LiteralPath ('Env:'+$key) -ErrorAction SilentlyContinue }
    }
    foreach ($key in $values.Keys) { Set-Item -Path ("Env:"+$key) -Value $values[$key] }
}
