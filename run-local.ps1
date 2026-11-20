param(
    [ValidateRange(1, 65535)]
    [int]$Port = 8000
)

$ErrorActionPreference = "Stop"
$projectRoot = $PSScriptRoot
$python = Join-Path $projectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    throw "Project virtual environment not found at $python. Create it and install requirements.txt first."
}

$listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
try {
    $listener.Start()
}
catch {
    throw "Port $Port is already in use. Stop the other server or run this script with -Port <number>."
}
finally {
    $listener.Stop()
}

Push-Location $projectRoot
try {
    & $python manage.py migrate --noinput
    if ($LASTEXITCODE -ne 0) {
        throw "Database migrations failed with exit code $LASTEXITCODE."
    }

    & $python manage.py check
    if ($LASTEXITCODE -ne 0) {
        throw "Django configuration check failed with exit code $LASTEXITCODE."
    }

    Write-Host "Starting SchoolHub at http://localhost:$Port/"
    & $python manage.py runserver "127.0.0.1:$Port"
    if ($LASTEXITCODE -ne 0) {
        throw "Django server stopped with exit code $LASTEXITCODE."
    }
}
finally {
    Pop-Location
}
