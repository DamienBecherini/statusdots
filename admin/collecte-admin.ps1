# Collecte des données qui demandent des droits administrateur : SMART des disques (smartctl)
# et état BitLocker. Lancée par la tâche planifiée « Supervision - collecte admin » (compte SYSTEM).
# Écrit C:\ProgramData\supervision\admin.json, que le service lit sans droits particuliers.
#
# Installée dans C:\Program Files\supervision\ (modifiable par les administrateurs seulement) :
# un script lancé en SYSTEM ne doit jamais être modifiable par un simple utilisateur.

$ErrorActionPreference = 'Continue'
$smartctl = 'C:\Program Files\smartmontools\bin\smartctl.exe'
$dossier = 'C:\ProgramData\supervision'
$sortie = Join-Path $dossier 'admin.json'

$disques = @()
$erreurs = @()
if (Test-Path $smartctl) {
    $scan = (& $smartctl --scan -j) -join "`n" | ConvertFrom-Json
    foreach ($d in $scan.devices) {
        # Sortie JSON de smartctl gardée telle quelle (évite les limites de profondeur de ConvertTo-Json).
        $j = (& $smartctl -a -j -d $d.type $d.name) -join "`n"
        if ($j.Trim().StartsWith('{')) { $disques += $j } else { $erreurs += "smartctl $($d.name) : sortie illisible" }
    }
} else {
    $erreurs += "smartctl absent ($smartctl)"
}

# CrystalDiskInfo, s'il est installé : il lit le SMART des disques NVMe derrière un contrôleur
# Intel RST/VMD, ce que smartctl ne sait pas faire sous Windows. « /CopyExit » écrit DiskInfo.txt
# dans son dossier puis quitte.
$cdi = 'C:\Program Files\CrystalDiskInfo\DiskInfo64.exe'
$cdiTexte = 'null'
if (Test-Path $cdi) {
    $rapport = Join-Path (Split-Path $cdi) 'DiskInfo.txt'
    Remove-Item $rapport -ErrorAction SilentlyContinue
    $p = Start-Process $cdi -ArgumentList '/CopyExit' -PassThru -WindowStyle Hidden
    if (-not $p.WaitForExit(120000)) { $p.Kill(); $erreurs += 'CrystalDiskInfo : délai dépassé' }
    if (Test-Path $rapport) {
        # ReadAllText et non Get-Content -Raw : ce dernier ajoute des propriétés (PSPath…) que ConvertTo-Json sérialise.
        $cdiTexte = ConvertTo-Json -InputObject ([IO.File]::ReadAllText($rapport)) -Compress
    } else {
        $erreurs += 'CrystalDiskInfo : DiskInfo.txt absent'
    }
}

try {
    $bl = @(Get-BitLockerVolume -ErrorAction Stop | ForEach-Object {
        [ordered]@{
            volume      = $_.MountPoint
            etat        = "$($_.VolumeStatus)"
            protection  = "$($_.ProtectionStatus)"
            pourcentage = $_.EncryptionPercentage
        }
    })
    $bitlocker = ConvertTo-Json -InputObject $bl -Compress
} catch {
    $bitlocker = 'null'
    $erreurs += "BitLocker : $_"
}

$json = '{"collecte":' + (ConvertTo-Json ((Get-Date).ToUniversalTime().ToString('o'))) +
        ',"disques":[' + ($disques -join ',') + ']' +
        ',"crystaldiskinfo":' + $cdiTexte +
        ',"bitlocker":' + $bitlocker +
        ',"erreurs":' + (ConvertTo-Json -InputObject @($erreurs) -Compress) + '}'

New-Item -ItemType Directory -Force $dossier | Out-Null
$tmp = "$sortie.tmp"
[IO.File]::WriteAllText($tmp, $json, (New-Object Text.UTF8Encoding $false))
Move-Item -Force $tmp $sortie
