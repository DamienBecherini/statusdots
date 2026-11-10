# Cree (ou remplace) la tache planifiee « Veeam image maintenant », sans declencheur : elle lance l'image
# Veeam Agent tout de suite (Veeam.EndPoint.Manager.exe /backup), depuis le bouton du controle veeam de la
# supervision (action dans config.toml). /backup exige les droits administrateur (code -1 sinon) : la tache
# tourne avec les privileges les plus eleves, sous le compte courant. A lancer une fois, dans un PowerShell
# administrateur :
#   powershell -ExecutionPolicy Bypass -File .\admin\installer-tache-veeam.ps1
# Retirer : Unregister-ScheduledTask -TaskName 'Veeam image maintenant' -Confirm:$false
$veeam = 'C:\Program Files\Veeam\Endpoint Backup\Veeam.EndPoint.Manager.exe'
if (-not (Test-Path $veeam)) { throw "Veeam Agent introuvable : $veeam" }
$action = New-ScheduledTaskAction -Execute $veeam -Argument '/backup'
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Highest
$reglages = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
Register-ScheduledTask -TaskName 'Veeam image maintenant' -Action $action -Principal $principal -Settings $reglages `
    -Description "Image Veeam Agent immediate (bouton de la supervision)" -Force | Select-Object TaskName, State
