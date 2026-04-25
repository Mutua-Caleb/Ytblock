# Remove the Ytblock scheduled task. Run PowerShell as Administrator.
#   powershell -ExecutionPolicy Bypass -File .\scripts\uninstall_startup.ps1

[CmdletBinding()]
param(
    [string] $TaskName = "YtblockAgent"
)

if (-not ([Security.Principal.WindowsPrincipal] `
        [Security.Principal.WindowsIdentity]::GetCurrent()
        ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Run as Administrator."
}

if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask  -TaskName $TaskName -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "Removed scheduled task '$TaskName'."
} else {
    Write-Host "No task named '$TaskName' found."
}
