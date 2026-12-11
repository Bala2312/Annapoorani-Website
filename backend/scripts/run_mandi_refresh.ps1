$ErrorActionPreference = 'Stop'

$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location $repositoryRoot
$env:PYTHONPATH = Join-Path $repositoryRoot 'backend'

$virtualEnvPython = Join-Path $repositoryRoot '.venv\Scripts\python.exe'
$python = if ($env:PYTHON_EXECUTABLE) {
    $env:PYTHON_EXECUTABLE
} elseif (Test-Path -LiteralPath $virtualEnvPython -PathType Leaf) {
    $virtualEnvPython
} else {
    'python'
}
& $python -m app.ops.mandi_refresh_job
exit $LASTEXITCODE
