#Requires -Version 5.1
<#
.SYNOPSIS
    Sichert alle Dateien eines USB-Sticks in einen Ordner (Standard: iCloud Drive -> erscheint auf dem iPad),
    lädt die aktuelle Proxmox-VE-ISO und Rufus herunter und legt NUR diese beiden Dateien auf den Stick.

.DESCRIPTION
    Ablauf (der Stick wird erst angefasst, wenn alles heruntergeladen und geprüft ist):
      1. Laufwerk prüfen (kein Systemlaufwerk, Wechseldatenträger)
      2. Proxmox-VE-ISO herunterladen (neueste oder -Version) und per SHA256 gegen die offizielle Liste prüfen
      3. Rufus (portable .exe) von GitHub herunterladen und digitale Signatur prüfen
      4. Kompletten Stick-Inhalt in den Sicherungsordner kopieren und Vollständigkeit prüfen
      5. Nach Rückfrage: Stick leeren (kein Formatieren) und ISO + Rufus daraufkopieren
      6. ISO-Prüfsumme auf dem Stick erneut prüfen

.PARAMETER DriveLetter
    Laufwerksbuchstabe des USB-Sticks, z. B. E

.PARAMETER BackupPath
    Zielordner für die Sicherung. Standard: %USERPROFILE%\iCloudDrive\USB-Stick-Backup_<Datum>
    (falls iCloud für Windows installiert ist), sonst Dokumente\USB-Stick-Backup_<Datum>.

.PARAMETER Version
    Bestimmte Proxmox-VE-Version, z. B. 9.3-1. Standard: neueste.

.PARAMETER AllowFixedDrive
    Auch Laufwerke zulassen, die Windows nicht als Wechseldatenträger meldet (z. B. USB-SSDs).

.EXAMPLE
    .\Prepare-ProxmoxStick.ps1 -DriveLetter E

.EXAMPLE
    .\Prepare-ProxmoxStick.ps1 -DriveLetter E -BackupPath D:\Sicherung\Stick -Version 9.3-1 -Confirm:$false
#>
[CmdletBinding(SupportsShouldProcess = $true, ConfirmImpact = 'High')]
param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[A-Za-z]:?$')]
    [string]$DriveLetter,

    [string]$BackupPath,

    [ValidatePattern('^\d+\.\d+-\d+$')]
    [string]$Version,

    [string]$DownloadDir = (Join-Path $env:USERPROFILE 'Downloads\Proxmox'),

    [switch]$AllowFixedDrive
)

$ErrorActionPreference = 'Stop'
$ProgressPreference    = 'SilentlyContinue'   # macht Invoke-WebRequest in PowerShell 5.1 deutlich schneller
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

$ProxmoxIsoBase = 'https://enterprise.proxmox.com/iso/'
$RufusApi       = 'https://api.github.com/repos/pbatard/rufus/releases/latest'
$UserAgent      = 'Prepare-ProxmoxStick'
$SkipDirs       = @('System Volume Information', '$RECYCLE.BIN')

function Write-Step([string]$Text) { Write-Host "`n==> $Text" -ForegroundColor Cyan }

function Get-StickFiles([string]$Root) {
    Get-ChildItem -LiteralPath $Root -Force |
        Where-Object { $SkipDirs -notcontains $_.Name } |
        ForEach-Object {
            if ($_.PSIsContainer) { Get-ChildItem -LiteralPath $_.FullName -Recurse -Force -File } else { $_ }
        }
}

function Get-ByteSum($Files) {
    $sum = ($Files | Measure-Object -Property Length -Sum).Sum
    if ($sum) { [int64]$sum } else { [int64]0 }
}

function Get-WebText([string]$Url) {
    # SHA256SUMS wird als application/octet-stream ausgeliefert -> Content kann byte[] sein
    $c = (Invoke-WebRequest -UseBasicParsing -UserAgent $UserAgent -Uri $Url).Content
    if ($c -is [byte[]]) { [Text.Encoding]::UTF8.GetString($c) } else { [string]$c }
}

function Test-Sha256([string]$Path, [string]$Expected) {
    if (-not (Test-Path -LiteralPath $Path)) { return $false }
    (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash -ieq $Expected
}

function Save-Url([string]$Url, [string]$OutFile) {
    $curl = Get-Command curl.exe -ErrorAction SilentlyContinue
    if ($curl) {
        # curl.exe ist ab Windows 10 dabei: Fortschrittsanzeige + Fortsetzen abgebrochener Downloads
        & $curl.Source -L --fail --retry 3 -C - -A $UserAgent -o $OutFile $Url
        if ($LASTEXITCODE -ne 0) { throw "Download fehlgeschlagen (curl Exit $LASTEXITCODE): $Url" }
    } else {
        Invoke-WebRequest -UseBasicParsing -UserAgent $UserAgent -Uri $Url -OutFile $OutFile
    }
}

function Get-VerifiedFile([string]$Url, [string]$OutFile, [string]$Sha256) {
    if (Test-Sha256 $OutFile $Sha256) { Write-Host "Bereits vorhanden und geprüft: $OutFile"; return }
    for ($attempt = 1; $attempt -le 2; $attempt++) {
        try { Save-Url $Url $OutFile } catch { Write-Warning $_ }
        if (Test-Sha256 $OutFile $Sha256) { Write-Host "SHA256 OK: $OutFile" -ForegroundColor Green; return }
        Remove-Item -LiteralPath $OutFile -Force -ErrorAction SilentlyContinue -WhatIf:$false
    }
    throw "Prüfsumme stimmt nach 2 Versuchen nicht: $Url"
}

# --- 1. Laufwerk prüfen -------------------------------------------------------------------------
$letter = $DriveLetter.TrimEnd(':').ToUpper()
$root   = "${letter}:\"

Write-Step "Laufwerk $root prüfen"
if ("${letter}:" -ieq $env:SystemDrive) { throw "$root ist das Systemlaufwerk - Abbruch." }
$vol = Get-Volume -DriveLetter $letter
if ($vol.DriveType -ne 'Removable' -and -not $AllowFixedDrive) {
    throw "$root ist kein Wechseldatenträger (Typ: $($vol.DriveType)). Falls es wirklich der Stick ist: -AllowFixedDrive angeben."
}
$label = if ($vol.FileSystemLabel) { $vol.FileSystemLabel } else { '(ohne Namen)' }
Write-Host ("{0} {1}, {2}, {3:N1} GB" -f $root, $label, $vol.FileSystem, ($vol.Size / 1GB))

if (-not $BackupPath) {
    $stamp  = Get-Date -Format 'yyyy-MM-dd_HHmm'
    $icloud = Join-Path $env:USERPROFILE 'iCloudDrive'
    $base   = if (Test-Path -LiteralPath $icloud) { $icloud } else { [Environment]::GetFolderPath('MyDocuments') }
    $BackupPath = Join-Path $base "USB-Stick-Backup_$stamp"
}
$BackupFull = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($BackupPath)
if ($BackupFull.StartsWith($root, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Der Sicherungsordner darf nicht auf dem Stick selbst liegen: $BackupFull"
}

New-Item -ItemType Directory -Force -Path $DownloadDir -WhatIf:$false | Out-Null

# --- 2. Proxmox-VE-ISO ---------------------------------------------------------------------------
Write-Step 'Proxmox-VE-ISO ermitteln'
$listing = Get-WebText $ProxmoxIsoBase
$isos = [regex]::Matches($listing, 'proxmox-ve_(\d+\.\d+-\d+)\.iso') |
    ForEach-Object { $_.Groups[1].Value } | Sort-Object -Unique |
    Sort-Object { [version]($_ -replace '-', '.') }
if (-not $isos) { throw "Keine ISO in $ProxmoxIsoBase gefunden." }
if ($Version) {
    if ($isos -notcontains $Version) { throw "Version $Version nicht gefunden. Verfügbar: $($isos -join ', ')" }
} else {
    $Version = @($isos)[-1]
}
$isoName = "proxmox-ve_$Version.iso"

$sums = Get-WebText ($ProxmoxIsoBase + 'SHA256SUMS')
$m = [regex]::Match($sums, '(?m)^([0-9a-fA-F]{64})\s+\*?' + [regex]::Escape($isoName) + '\s*$')
if (-not $m.Success) { throw "Keine SHA256-Prüfsumme für $isoName gefunden." }
$isoSha  = $m.Groups[1].Value
$isoPath = Join-Path $DownloadDir $isoName

Write-Host "Version: $Version"
Write-Host "SHA256:  $isoSha"
Get-VerifiedFile ($ProxmoxIsoBase + $isoName) $isoPath $isoSha

# --- 3. Rufus ------------------------------------------------------------------------------------
Write-Step 'Rufus (portable) herunterladen'
$rel   = Invoke-RestMethod -UseBasicParsing -UserAgent $UserAgent -Uri $RufusApi
$asset = $rel.assets | Where-Object { $_.name -match '^rufus-[\d.]+p\.exe$' } | Select-Object -First 1
if (-not $asset) { $asset = $rel.assets | Where-Object { $_.name -match '^rufus-[\d.]+\.exe$' } | Select-Object -First 1 }
if (-not $asset) { throw 'Keine passende Rufus-.exe im neuesten Release gefunden.' }

$rufusPath = Join-Path $DownloadDir $asset.name
if ($asset.digest -match '^sha256:([0-9a-fA-F]{64})$') {
    Get-VerifiedFile $asset.browser_download_url $rufusPath $Matches[1]
} elseif (-not (Test-Path -LiteralPath $rufusPath)) {
    Save-Url $asset.browser_download_url $rufusPath
}
$sig = Get-AuthenticodeSignature -FilePath $rufusPath
if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Akeo') {
    Remove-Item -LiteralPath $rufusPath -Force -WhatIf:$false
    throw "Rufus-Signatur ungültig (Status: $($sig.Status)). Datei gelöscht."
}
Write-Host "Signatur OK: $($asset.name) ($($sig.SignerCertificate.Subject))" -ForegroundColor Green

$needed = (Get-Item -LiteralPath $isoPath).Length + (Get-Item -LiteralPath $rufusPath).Length + 16MB
if ($vol.Size -lt $needed) { throw ("Stick zu klein: {0:N1} GB benötigt." -f ($needed / 1GB)) }

# --- 4. Sicherung --------------------------------------------------------------------------------
Write-Step "Stick-Inhalt sichern nach $BackupFull"
$srcFiles = @(Get-StickFiles $root)
$srcBytes = Get-ByteSum $srcFiles
if ($srcFiles.Count -eq 0) {
    Write-Host 'Stick ist leer - nichts zu sichern.'
} else {
    Write-Host ("{0} Dateien, {1:N1} MB" -f $srcFiles.Count, ($srcBytes / 1MB))
    New-Item -ItemType Directory -Force -Path $BackupFull -WhatIf:$false | Out-Null
    robocopy $root $BackupFull /E /COPY:DAT /DCOPY:T /R:2 /W:2 /XJ /NP /NFL /NDL /XD $SkipDirs | Out-Host
    if ($LASTEXITCODE -ge 8) { throw "robocopy meldet Fehler (Exit $LASTEXITCODE). Der Stick wurde NICHT verändert." }

    $dstFiles = @(Get-ChildItem -LiteralPath $BackupFull -Recurse -Force -File)
    $dstBytes = Get-ByteSum $dstFiles
    if ($dstFiles.Count -lt $srcFiles.Count -or $dstBytes -lt $srcBytes) {
        throw ("Sicherung unvollständig ({0}/{1} Dateien, {2}/{3} Bytes). Der Stick wurde NICHT verändert." -f `
            $dstFiles.Count, $srcFiles.Count, $dstBytes, $srcBytes)
    }
    Write-Host "Sicherung vollständig: $($dstFiles.Count) Dateien" -ForegroundColor Green
}

# --- 5. Stick leeren und befüllen ----------------------------------------------------------------
if (-not $PSCmdlet.ShouldProcess($root, "ALLE Dateien löschen und nur $isoName + $($asset.name) daraufkopieren")) {
    Write-Host "`nAbgebrochen - der Stick ist unverändert. Downloads liegen in $DownloadDir" -ForegroundColor Yellow
    return
}

Write-Step "Stick leeren und befüllen"
Get-ChildItem -LiteralPath $root -Force |
    Where-Object { $SkipDirs -notcontains $_.Name } |
    Remove-Item -Recurse -Force -Confirm:$false
Copy-Item -LiteralPath $isoPath   -Destination $root -Confirm:$false
Copy-Item -LiteralPath $rufusPath -Destination $root -Confirm:$false

# --- 6. Abschlussprüfung -------------------------------------------------------------------------
Write-Step 'ISO auf dem Stick prüfen'
if (-not (Test-Sha256 (Join-Path $root $isoName) $isoSha)) { throw 'Die ISO auf dem Stick ist beschädigt - bitte Skript erneut starten.' }

Write-Host "`nFertig." -ForegroundColor Green
Write-Host "  Stick:     $root$isoName"
Write-Host "             $root$($asset.name)"
if ($srcFiles.Count -gt 0) { Write-Host "  Sicherung: $BackupFull" }
