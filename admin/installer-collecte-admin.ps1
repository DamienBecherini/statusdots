# À lancer UNE fois dans un PowerShell administrateur :
#   powershell -ExecutionPolicy Bypass -File .\admin\installer-collecte-admin.ps1
#
# 1. installe smartmontools (winget) s'il manque ;
# 2. copie collecte-admin.ps1 dans C:\Program Files\supervision\ ;
# 3. crée la tâche planifiée « Supervision - collecte admin » (SYSTEM, au démarrage puis toutes les 30 min) ;
# 4. la lance une première fois.
# Relancer ce script après une modification de collecte-admin.ps1 (il recopie le fichier).
# Désinstaller : Unregister-ScheduledTask 'Supervision - collecte admin' ; supprimer les deux dossiers supervision.

$ErrorActionPreference = 'Stop'
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { throw "À lancer dans un PowerShell ouvert en administrateur." }

if (-not (Test-Path 'C:\Program Files\smartmontools\bin\smartctl.exe')) {
    winget install --id smartmontools.smartmontools --exact --silent --accept-package-agreements --accept-source-agreements
}

$prog = 'C:\Program Files\supervision'
New-Item -ItemType Directory -Force $prog, 'C:\ProgramData\supervision' | Out-Null
Copy-Item (Join-Path $PSScriptRoot 'collecte-admin.ps1') $prog -Force

$nom = 'Supervision - collecte admin'
$action = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$prog\collecte-admin.ps1`""
$declencheurs = @(
    (New-ScheduledTaskTrigger -AtStartup),
    (New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 30))
)
$reglages = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -MultipleInstances IgnoreNew
$compte = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
Register-ScheduledTask -TaskName $nom -Action $action -Trigger $declencheurs -Settings $reglages `
    -Principal $compte -Description 'SMART des disques et BitLocker pour le service de supervision' -Force | Out-Null

Start-ScheduledTask -TaskName $nom
Start-Sleep -Seconds 15
if (Test-Path 'C:\ProgramData\supervision\admin.json') {
    "OK : C:\ProgramData\supervision\admin.json écrit à $((Get-Item 'C:\ProgramData\supervision\admin.json').LastWriteTime)"
} else {
    "La tâche est créée mais admin.json n'est pas encore là : vérifier dans le Planificateur de tâches."
}
