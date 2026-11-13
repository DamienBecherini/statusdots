# To run ONCE in an administrator PowerShell:
#   powershell -ExecutionPolicy Bypass -File .\admin\install-collect-admin.ps1
#
# 1. installs smartmontools (winget) when missing;
# 2. copies collect-admin.ps1 to C:\Program Files\supervision\;
# 3. creates the scheduled task « Supervision - collecte admin » (SYSTEM, at startup then every 30 min);
# 4. runs it a first time.
# Run this script again after a change of collect-admin.ps1 (it copies the file again).
# Uninstall: Unregister-ScheduledTask 'Supervision - collecte admin'; delete both supervision folders.

$ErrorActionPreference = 'Stop'
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { throw "À lancer dans un PowerShell ouvert en administrateur." }

if (-not (Test-Path 'C:\Program Files\smartmontools\bin\smartctl.exe')) {
    winget install --id smartmontools.smartmontools --exact --silent --accept-package-agreements --accept-source-agreements
}

$prog = 'C:\Program Files\supervision'
New-Item -ItemType Directory -Force $prog, 'C:\ProgramData\supervision' | Out-Null
Copy-Item (Join-Path $PSScriptRoot 'collect-admin.ps1') $prog -Force
# Collector of the French version (before the English rename), replaced by collect-admin.ps1.
Remove-Item (Join-Path $prog 'collecte-admin.ps1') -ErrorAction SilentlyContinue

$name = 'Supervision - collecte admin'   # name of the existing task, kept so that it is replaced, not duplicated
$action = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$prog\collect-admin.ps1`""
$triggers = @(
    (New-ScheduledTaskTrigger -AtStartup),
    (New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 30))
)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -MultipleInstances IgnoreNew
$account = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
Register-ScheduledTask -TaskName $name -Action $action -Trigger $triggers -Settings $settings `
    -Principal $account -Description 'SMART des disques et BitLocker pour le service de supervision' -Force | Out-Null

Start-ScheduledTask -TaskName $name
Start-Sleep -Seconds 15
if (Test-Path 'C:\ProgramData\supervision\admin.json') {
    "OK : C:\ProgramData\supervision\admin.json écrit à $((Get-Item 'C:\ProgramData\supervision\admin.json').LastWriteTime)"
} else {
    "La tâche est créée mais admin.json n'est pas encore là : vérifier dans le Planificateur de tâches."
}
