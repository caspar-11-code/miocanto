# Buduje instalator: wydanie\<nazwa>-<wersja>-setup.exe. Wymaga gotowego .exe (domyślnie bin_nowy\<nazwa>)
# i Inno Setup w tools\innosetup. Użycie:  powershell -ExecutionPolicy Bypass -File scripts\zbuduj_instalator.ps1
# -Offline: razem z dodatkiem do czytania zdjęć (na komputer bez internetu, duży plik *-offline-setup.exe, na własny użytek)
# -Out: folder na gotowy plik (domyślnie wydanie\)
param([string]$Exe = '', [string]$Out = '', [switch]$Offline)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$info = [IO.File]::ReadAllText((Join-Path $root 'altextractor\appinfo.py'))
$name = [regex]::Match($info, '(?m)^APP_NAME = "([^"]+)"').Groups[1].Value
$ver = [regex]::Match($info, '(?m)^VERSION = "([^"]+)"').Groups[1].Value
if (-not $Exe) { $Exe = Join-Path $root "bin_nowy\$name" }
if (-not (Test-Path (Join-Path $Exe "$name.exe"))) { throw "Brak $Exe\$name.exe – najpierw zbuduj program (PyInstaller)." }
$env:PYTHONIOENCODING = 'utf-8'
& (Join-Path $root '.venv\Scripts\python.exe') (Join-Path $PSScriptRoot 'licencje.py')
if ($LASTEXITCODE) { throw 'Licencje bibliotek nie pozwalają na wydanie.' }
$out = if ($Out) { $Out } else { Join-Path $root 'wydanie' }
$opts = @("/DAppName=$name", "/DAppVer=$ver", "/DExe=$Exe", "/DRoot=$root", "/DOut=$out", '/Qp')
if ($Offline) { $opts += '/DOffline' }
$pl = Join-Path $root 'LICENSE_pl.txt'; $en = Join-Path $root 'LICENSE.txt'
$draft = (Test-Path $pl) -and ([IO.File]::ReadAllText($pl) -match '\[[^\]a-z]{4,}\]')
if ($draft) { Write-Host 'UWAGA: licencja ma nieuzupełnione pola [ ] - instalator powstanie bez niej i NIE nadaje się do publikacji.' }
elseif ((Test-Path $pl) -and (Test-Path $en)) { $opts += "/DLicensePl=$pl", "/DLicenseEn=$en" }
& (Join-Path $root 'tools\innosetup\ISCC.exe') @opts (Join-Path $PSScriptRoot 'installer.iss')
if ($LASTEXITCODE) { throw "Inno Setup: kod $LASTEXITCODE" }
$f = Get-Item (Join-Path $out "$name-$ver$(if ($Offline) { '-offline' })-setup.exe")
Write-Host "$($f.FullName)  $([math]::Round($f.Length/1MB)) MB"
