# Collects the data that needs administrator rights: SMART of the drives (smartctl) and BitLocker state.
# Run by the scheduled task « Supervision - collecte admin » (SYSTEM account).
# Writes C:\ProgramData\supervision\admin.json, which the service reads without any particular right.
#
# Installed in C:\Program Files\supervision\ (writable by administrators only): a script run as SYSTEM must never
# be writable by a plain user.

$ErrorActionPreference = 'Continue'
$smartctl = 'C:\Program Files\smartmontools\bin\smartctl.exe'
$folder = 'C:\ProgramData\supervision'
$output = Join-Path $folder 'admin.json'

$drives = @()
$errors = @()
if (Test-Path $smartctl) {
    $scan = (& $smartctl --scan -j) -join "`n" | ConvertFrom-Json
    foreach ($d in $scan.devices) {
        # smartctl JSON output kept as is (avoids the depth limits of ConvertTo-Json).
        $j = (& $smartctl -a -j -d $d.type $d.name) -join "`n"
        if ($j.Trim().StartsWith('{')) { $drives += $j } else { $errors += "smartctl $($d.name) : sortie illisible" }
    }
} else {
    $errors += "smartctl absent ($smartctl)"
}

# CrystalDiskInfo, when installed: it reads the SMART of NVMe drives behind an Intel RST/VMD controller, which
# smartctl cannot do on Windows. "/CopyExit" writes DiskInfo.txt in its folder, then quits.
$cdi = 'C:\Program Files\CrystalDiskInfo\DiskInfo64.exe'
$cdiText = 'null'
if (Test-Path $cdi) {
    $report = Join-Path (Split-Path $cdi) 'DiskInfo.txt'
    Remove-Item $report -ErrorAction SilentlyContinue
    $p = Start-Process $cdi -ArgumentList '/CopyExit' -PassThru -WindowStyle Hidden
    if (-not $p.WaitForExit(120000)) { $p.Kill(); $errors += 'CrystalDiskInfo : délai dépassé' }
    if (Test-Path $report) {
        # ReadAllText and not Get-Content -Raw: the latter adds properties (PSPath…) that ConvertTo-Json serializes.
        $cdiText = ConvertTo-Json -InputObject ([IO.File]::ReadAllText($report)) -Compress
    } else {
        $errors += 'CrystalDiskInfo : DiskInfo.txt absent'
    }
}

try {
    $bl = @(Get-BitLockerVolume -ErrorAction Stop | ForEach-Object {
        [ordered]@{
            volume     = $_.MountPoint
            state      = "$($_.VolumeStatus)"
            protection = "$($_.ProtectionStatus)"
            percentage = $_.EncryptionPercentage
        }
    })
    $bitlocker = ConvertTo-Json -InputObject $bl -Compress
} catch {
    $bitlocker = 'null'
    $errors += "BitLocker : $_"
}

$json = '{"collect":' + (ConvertTo-Json ((Get-Date).ToUniversalTime().ToString('o'))) +
        ',"drives":[' + ($drives -join ',') + ']' +
        ',"crystaldiskinfo":' + $cdiText +
        ',"bitlocker":' + $bitlocker +
        ',"errors":' + (ConvertTo-Json -InputObject @($errors) -Compress) + '}'

New-Item -ItemType Directory -Force $folder | Out-Null
$tmp = "$output.tmp"
[IO.File]::WriteAllText($tmp, $json, (New-Object Text.UTF8Encoding $false))
Move-Item -Force $tmp $output
