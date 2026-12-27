# Podmienia program na nową wersję z folderu bin_nowy. Niczego nie kasuje: poprzednia wersja zostaje obok.
# Uruchom po zamknięciu programu:  powershell -ExecutionPolicy Bypass -File scripts\podmien_exe.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$app = [regex]::Match([IO.File]::ReadAllText((Join-Path $root 'altextractor\appinfo.py')), '(?m)^APP_NAME = "([^"]+)"').Groups[1].Value
$new = Join-Path $root "bin_nowy\$app"
$cur = Join-Path $root "bin\$app"
if (-not (Test-Path (Join-Path $new "$app.exe"))) { Write-Host 'Nie ma nowej wersji do podmiany (bin_nowy).'; exit 1 }
if (Get-Process $app, 'AltExtractor' -ErrorAction SilentlyContinue) { Write-Host 'Program jest otwarty – zamknij go i uruchom ponownie.'; exit 2 }
$old = $null
if (Test-Path $cur) {
  $old = Join-Path $root ("bin\${app}_poprzednia_" + (Get-Date -Format 'yyyy-MM-dd_HHmm'))
  Move-Item $cur $old
}
try { Move-Item $new $cur }
catch { if ($old) { Move-Item $old $cur }; throw }
# Skrót na pulpicie; skrót do programu pod starą nazwą zostaje zastąpiony, sam stary program zostaje w bin\AltExtractor
$desktop = [Environment]::GetFolderPath('Desktop')
$sh = New-Object -ComObject WScript.Shell
$lnk = $sh.CreateShortcut((Join-Path $desktop "$app.lnk"))
$lnk.TargetPath = Join-Path $cur "$app.exe"
$lnk.WorkingDirectory = $cur
$lnk.IconLocation = (Join-Path $cur "$app.exe") + ',0'
$lnk.Description = "$app – Twoja partia, Twoje tempo"
$lnk.Save()
$oldLnk = Join-Path $desktop 'AltExtractor.lnk'
if (($app -ne 'AltExtractor') -and (Test-Path $oldLnk) -and ($sh.CreateShortcut($oldLnk).TargetPath -eq (Join-Path $root 'bin\AltExtractor\AltExtractor.exe'))) {
  Remove-Item $oldLnk
}
Write-Host "Gotowe. Skrót $app na pulpicie otwiera nową wersję. Poprzednia: $old"
