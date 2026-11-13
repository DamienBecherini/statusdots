# Creates (or replaces) the scheduled task « Veeam image maintenant », without trigger: it starts the Veeam Agent
# image right away (Veeam.EndPoint.Manager.exe /backup), from the button of the veeam check of the supervision
# (action in config.toml). /backup needs administrator rights (code -1 otherwise): the task runs with the highest
# privileges, under the current account. To run once, in an administrator PowerShell:
#   powershell -ExecutionPolicy Bypass -File .\admin\install-task-veeam.ps1
# Remove: Unregister-ScheduledTask -TaskName 'Veeam image maintenant' -Confirm:$false
$veeam = 'C:\Program Files\Veeam\Endpoint Backup\Veeam.EndPoint.Manager.exe'
if (-not (Test-Path $veeam)) { throw "Veeam Agent introuvable : $veeam" }
$action = New-ScheduledTaskAction -Execute $veeam -Argument '/backup'
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
Register-ScheduledTask -TaskName 'Veeam image maintenant' -Action $action -Principal $principal -Settings $settings `
    -Description "Image Veeam Agent immediate (bouton de la supervision)" -Force | Select-Object TaskName, State
