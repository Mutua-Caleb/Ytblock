# Install the Ytblock Windows agent as a Scheduled Task that runs at boot
# with the highest privileges (needed to edit the hosts file).
#
# Usage (run PowerShell as Administrator):
#   powershell -ExecutionPolicy Bypass -File .\scripts\install_startup.ps1 `
#       -ControlUrl "https://your-controller.example.com" `
#       -ControlToken "super-secret-token" `
#       -DeviceId "my-windows-pc"

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)] [string] $ControlUrl,
    [Parameter(Mandatory = $true)] [string] $ControlToken,
    [string] $DeviceId = "my-windows-pc",
    [int]    $PollInterval = 5,
    [string] $TaskName = "YtblockAgent"
)

if (-not ([Security.Principal.WindowsPrincipal] `
        [Security.Principal.WindowsIdentity]::GetCurrent()
        ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "This script must be run as Administrator (needed to register a SYSTEM-level task and to edit hosts)."
}

$repoRoot = Split-Path -Parent $PSScriptRoot
$wrapper  = Join-Path $repoRoot "scripts\run_agent.bat"
if (-not (Test-Path $wrapper)) { throw "Could not find $wrapper" }

# Persist env vars for the SYSTEM account so the wrapper picks them up.
[Environment]::SetEnvironmentVariable("CONTROL_URL",   $ControlUrl,   "Machine")
[Environment]::SetEnvironmentVariable("CONTROL_TOKEN", $ControlToken, "Machine")
[Environment]::SetEnvironmentVariable("DEVICE_ID",     $DeviceId,     "Machine")
[Environment]::SetEnvironmentVariable("POLL_INTERVAL", "$PollInterval", "Machine")

$action    = New-ScheduledTaskAction    -Execute $wrapper
$trigger   = New-ScheduledTaskTrigger   -AtStartup
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$settings  = New-ScheduledTaskSettingsSet `
                -AllowStartIfOnBatteries `
                -DontStopIfGoingOnBatteries `
                -StartWhenAvailable `
                -RestartInterval (New-TimeSpan -Minutes 1) `
                -RestartCount 9999 `
                -ExecutionTimeLimit (New-TimeSpan -Days 0)

if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
}

Register-ScheduledTask `
    -TaskName    $TaskName `
    -Description "Ytblock — polls controller and updates hosts file" `
    -Action      $action `
    -Trigger     $trigger `
    -Principal   $principal `
    -Settings    $settings | Out-Null

Start-ScheduledTask -TaskName $TaskName

Write-Host "Installed scheduled task '$TaskName' running '$wrapper' at startup as SYSTEM."
Write-Host "Check status with: Get-ScheduledTask -TaskName $TaskName | Get-ScheduledTaskInfo"
