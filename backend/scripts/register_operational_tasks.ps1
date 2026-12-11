param(
    [string]$MandiRefreshTime = ''
)

$ErrorActionPreference = 'Stop'

$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$backupScript = Join-Path $repositoryRoot 'backend\scripts\run_database_backup.ps1'
$mandiScript = Join-Path $repositoryRoot 'backend\scripts\run_mandi_refresh.ps1'
if (-not (Test-Path -LiteralPath $backupScript -PathType Leaf)) {
    throw "Backup runner not found: $backupScript"
}
if (-not (Test-Path -LiteralPath $mandiScript -PathType Leaf)) {
    throw "Mandi runner not found: $mandiScript"
}
if (-not $MandiRefreshTime) {
    $MandiRefreshTime = '11:00'
    $environmentFile = Join-Path $repositoryRoot '.env'
    if (Test-Path -LiteralPath $environmentFile -PathType Leaf) {
        $configuredTime = Get-Content -LiteralPath $environmentFile |
            Where-Object { $_ -match '^\s*MANDI_REFRESH_TIME\s*=' } |
            Select-Object -Last 1
        if ($configuredTime -match '^\s*MANDI_REFRESH_TIME\s*=\s*"?([^"#\s]+)') {
            $MandiRefreshTime = $Matches[1]
        }
    }
}
if ($MandiRefreshTime -notmatch '^(?:[01]\d|2[0-3]):[0-5]\d$') {
    throw 'MandiRefreshTime must use 24-hour HH:mm format.'
}
if (-not $env:LOCALAPPDATA) {
    throw 'LOCALAPPDATA is not available for the approved backup destination.'
}

$powerShell = (Get-Command powershell.exe).Source
$principal = New-ScheduledTaskPrincipal `
    -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) `
    -LogonType Interactive `
    -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1) `
    -MultipleInstances IgnoreNew

$tasks = @(
    @{
        Name = 'Annapoorani-Database-Backup'
        Script = $backupScript
        Time = '02:00'
        Description = 'Daily verified database backup; retain backups for 24 hours.'
    },
    @{
        Name = 'Annapoorani-Mandi-Prices'
        Script = $mandiScript
        Time = $MandiRefreshTime
        Description = 'Daily refresh of reported Tamil Nadu wholesale market prices.'
    }
)

foreach ($task in $tasks) {
    $action = New-ScheduledTaskAction `
        -Execute $powerShell `
        -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$($task.Script)`"" `
        -WorkingDirectory $repositoryRoot
    $trigger = New-ScheduledTaskTrigger -Daily -At $task.Time
    Register-ScheduledTask `
        -TaskName $task.Name `
        -Action $action `
        -Trigger $trigger `
        -Principal $principal `
        -Settings $settings `
        -Description $task.Description `
        -Force `
        -ErrorAction Stop | Out-Null
    Write-Output "Registered $($task.Name) at $($task.Time) local time."
}
