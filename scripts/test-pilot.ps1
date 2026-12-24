# Run from the repository with Docker and the backend dev environment installed.
$ErrorActionPreference = 'Stop'
$token = [guid]::NewGuid().ToString('N')
$container = docker run --rm -d -e "POSTGRES_PASSWORD=$token" -p 127.0.0.1::5432 postgres:16
if ($LASTEXITCODE) { throw "Could not start test database" }
$oldDb = $env:DATABASE_URL
$oldTest = $env:PILOT_TEST_URL
Push-Location "$PSScriptRoot/../BACKEND"
try {
    $port = (docker port $container 5432/tcp).Split(':')[-1]
    $env:DATABASE_URL = "postgresql+psycopg://postgres:$token@127.0.0.1:$port/postgres"
    $env:PILOT_TEST_URL = $env:DATABASE_URL
    for ($i = 0; $i -lt 40; $i++) {
        docker exec $container pg_isready -h 127.0.0.1 -U postgres -q
        if (!$LASTEXITCODE) { break }
        Start-Sleep -Seconds 1
    }
    if ($i -eq 40) { throw "Database startup timed out" }
    .\.venv\Scripts\python.exe -m alembic upgrade head
    if ($LASTEXITCODE) { throw "Migration failed" }
    .\.venv\Scripts\python.exe -m pytest tests --basetemp "$env:TEMP\skyup-$token" -p no:cacheprovider -q --tb=short
    if ($LASTEXITCODE) { throw "Tests failed" }
} finally {
    $env:DATABASE_URL = $oldDb
    $env:PILOT_TEST_URL = $oldTest
    Pop-Location
    docker stop $container | Out-Null
}
