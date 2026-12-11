$ErrorActionPreference = 'Stop'

if (-not $env:LOCALAPPDATA) {
    throw 'LOCALAPPDATA is not available for the approved backup destination.'
}

$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location $repositoryRoot
$env:PYTHONPATH = Join-Path $repositoryRoot 'backend'
$env:DATABASE_BACKUP_DIR = Join-Path $env:LOCALAPPDATA 'AnnapooraniBackups'
$env:DATABASE_BACKUP_RETENTION_DAYS = '1'

$virtualEnvPython = Join-Path $repositoryRoot '.venv\Scripts\python.exe'
$python = if ($env:PYTHON_EXECUTABLE) {
    $env:PYTHON_EXECUTABLE
} elseif (Test-Path -LiteralPath $virtualEnvPython -PathType Leaf) {
    $virtualEnvPython
} else {
    'python'
}
& $python -m app.ops.database_backup_job
exit $LASTEXITCODE
