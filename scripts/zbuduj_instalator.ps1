# Buduje instalator: wydanie\<nazwa>-<wersja>-setup.exe. Wymaga gotowego .exe (domyślnie bin_nowy\<nazwa>)
# i Inno Setup w tools\innosetup. Użycie:  powershell -ExecutionPolicy Bypass -File scripts\zbuduj_instalator.ps1
# -Reader: folder tools z czytnikiem zdjęć w wersji na PROCESOR (przygotowuje go scripts\czytnik.py). Wersji NVIDIA nie wolno
#          publikować (zamknięta licencja bibliotek), więc skrypt ją odrzuca.
# -Small: bez czytnika (plik *-small-setup.exe, czytnik pobiera się wtedy z okna programu)
# -Out: folder na gotowy plik (domyślnie wydanie\)
param([string]$Exe = '', [string]$Out = '', [string]$Reader = '', [switch]$Small)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$info = [IO.File]::ReadAllText((Join-Path $root 'altextractor\appinfo.py'))
$name = [regex]::Match($info, '(?m)^APP_NAME = "([^"]+)"').Groups[1].Value
$ver = [regex]::Match($info, '(?m)^VERSION = "([^"]+)"').Groups[1].Value
if (-not $Exe) { $Exe = Join-Path $root "bin_nowy\$name" }
if (-not (Test-Path (Join-Path $Exe "$name.exe"))) { throw "Brak $Exe\$name.exe – najpierw zbuduj program (PyInstaller)." }
$env:PYTHONIOENCODING = 'utf-8'
if (-not $Small) {
    $site = Join-Path $Reader 'omr\homr\Lib\site-packages'
    if (-not $Reader -or -not (Test-Path (Join-Path $site 'homr\main.py'))) { throw 'Podaj -Reader <folder tools z czytnikiem> albo -Small.' }
    if (Test-Path (Join-Path $site 'nvidia')) { throw 'Czytnik ma biblioteki NVIDIA: nie wolno ich publikować. Potrzebna wersja na procesor.' }
}
& (Join-Path $root '.venv\Scripts\python.exe') (Join-Path $PSScriptRoot 'licencje.py') $(if (-not $Small) { $site })
if ($LASTEXITCODE) { throw 'Licencje bibliotek nie pozwalają na wydanie.' }
$out = if ($Out) { $Out } else { Join-Path $root 'wydanie' }
$opts = @("/DAppName=$name", "/DAppVer=$ver", "/DExe=$Exe", "/DRoot=$root", "/DOut=$out", '/Qp')
if (-not $Small) { $opts += "/DReader=$Reader" }
$pl = Join-Path $root 'LICENSE_pl.txt'; $en = Join-Path $root 'LICENSE.txt'
$draft = (Test-Path $pl) -and ([IO.File]::ReadAllText($pl) -match '\[[^\]a-z]{4,}\]')
if ($draft) { Write-Host 'UWAGA: licencja ma nieuzupełnione pola [ ] - instalator powstanie bez niej i NIE nadaje się do publikacji.' }
elseif ((Test-Path $pl) -and (Test-Path $en)) { $opts += "/DLicensePl=$pl", "/DLicenseEn=$en" }
& (Join-Path $root 'tools\innosetup\ISCC.exe') @opts (Join-Path $PSScriptRoot 'installer.iss')
if ($LASTEXITCODE) { throw "Inno Setup: kod $LASTEXITCODE" }
$f = Get-Item (Join-Path $out "$name-$ver$(if ($Small) { '-small' })-setup.exe")
Write-Host "$($f.FullName)  $([math]::Round($f.Length/1MB)) MB"
