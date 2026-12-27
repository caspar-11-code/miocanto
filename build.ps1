<#
  MioCanto – skrypt budowania / aktualizacji.
  Wszystko instaluje w katalogu projektu (tools\, .venv\). Nie wymaga uprawnień administratora.
  Nigdy nie usuwa danych użytkownika (folder MioCanto albo AltExtractor w Dokumentach).

  Użycie:
    powershell -ExecutionPolicy Bypass -File build.ps1              # pełna budowa
    powershell -ExecutionPolicy Bypass -File build.ps1 -SkipOMR     # bez silników OMR
    powershell -ExecutionPolicy Bypass -File build.ps1 -SkipExe     # bez .exe i skrótu
    powershell -ExecutionPolicy Bypass -File build.ps1 -OnlyExe     # tylko przebudowa .exe + skrót
    -CPU   : silniki OMR bez CUDA
    -Force : pobierz narzędzia ponownie
#>
param([switch]$SkipOMR, [switch]$SkipExe, [switch]$OnlyExe, [switch]$CPU, [switch]$Force)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Root  = $PSScriptRoot
$Tools = Join-Path $Root 'tools'
$Dl    = Join-Path $Tools '_downloads'
New-Item -ItemType Directory -Force $Tools, $Dl | Out-Null

# --- wersje narzędzi (przypięte) ---------------------------------------------
$UV_URL        = 'https://github.com/astral-sh/uv/releases/download/0.14.0/uv-x86_64-pc-windows-msvc.zip'
$PY_VERSION    = '3.12'
$LILY_URL      = 'https://gitlab.com/api/v4/projects/lilypond%2Flilypond/packages/generic/lilypond/2.26.0/lilypond-2.26.0-mingw-x86_64.zip'
$FLUID_URL     = 'https://github.com/FluidSynth/fluidsynth/releases/download/v2.6.4/fluidsynth-v2.6.4-win10-x64-cpp11.zip'
$FFMPEG_URL    = 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip'
$SF_URLS       = @{
  'GeneralUser-GS.sf2'     = 'https://github.com/mrbumpy409/GeneralUser-GS/raw/main/GeneralUser-GS.sf2'
  'MuseScore_General.sf3'  = 'https://ftp.osuosl.org/pub/musescore/soundfont/MuseScore_General/MuseScore_General.sf3'
}
$AUDIVERIS_URL = 'https://github.com/Audiveris/audiveris/releases/download/5.11.0/Audiveris-5.11.0-windowsConsole-x86_64.msi'

function Write-Step($msg) { Write-Host "`n=== $msg ===" -ForegroundColor Cyan }

# nazwa programu w jednym miejscu: altextractor\appinfo.py
$App = [regex]::Match([IO.File]::ReadAllText((Join-Path $PSScriptRoot 'altextractor\appinfo.py')), '(?m)^APP_NAME = "([^"]+)"').Groups[1].Value

function Get-File($url, $name) {
  $dest = Join-Path $Dl $name
  if ($Force -or -not (Test-Path $dest)) {
    Write-Host "  pobieram $name ..."
    Invoke-WebRequest $url -OutFile "$dest.part" -UseBasicParsing
    Move-Item "$dest.part" $dest -Force
  }
  return $dest
}

# Rozpakuj zip do katalogu docelowego; jeśli w zipie jest jeden katalog główny – spłaszcz go.
function Expand-Flat($zip, $target) {
  if ((Test-Path $target) -and -not $Force) { return }
  $tmp = "$target._tmp"
  if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
  New-Item -ItemType Directory -Force $tmp | Out-Null
  tar -xf $zip -C $tmp
  if ($LASTEXITCODE) { throw "Nie udało się rozpakować $zip" }
  $items = @(Get-ChildItem $tmp)
  $src = if ($items.Count -eq 1 -and $items[0].PSIsContainer) { $items[0].FullName } else { $tmp }
  if (Test-Path $target) { Remove-Item $target -Recurse -Force }
  Move-Item $src $target
  if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
}

function Invoke-Native {
  # prosta funkcja (bez param), żeby argumenty typu -r / --python trafiały do programu, nie do PowerShella
  $exe = $args[0]
  $rest = @(); if ($args.Count -gt 1) { $rest = $args[1..($args.Count - 1)] }
  $ErrorActionPreference = 'Continue'   # postęp na stderr nie jest błędem
  & $exe @rest
  if ($LASTEXITCODE) { throw "Polecenie nie powiodło się ($LASTEXITCODE): $exe $rest" }
}

# --- uv + Python --------------------------------------------------------------
$UV = Join-Path $Tools 'uv\uv.exe'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $Tools 'python'
$env:UV_CACHE_DIR          = Join-Path $Tools '_cache\uv'
$env:UV_PYTHON_PREFERENCE  = 'only-managed'
$env:UV_LINK_MODE          = 'copy'
$env:UV_PYTHON_BIN_DIR     = Join-Path $Tools 'python\bin'   # nie zaśmiecaj ~\.local\bin
$env:UV_NO_MODIFY_PATH     = '1'
$Venv = Join-Path $Root '.venv'
$Py   = Join-Path $Venv 'Scripts\python.exe'

if (-not $OnlyExe) {
  Write-Step 'uv + Python'
  if ($Force -or -not (Test-Path $UV)) { Expand-Flat (Get-File $UV_URL 'uv.zip') (Join-Path $Tools 'uv') }
  Invoke-Native $UV python install $PY_VERSION
  if (-not (Test-Path $Py)) { Invoke-Native $UV venv $Venv --python $PY_VERSION }
  Invoke-Native $UV pip install --python $Py -r (Join-Path $Root 'requirements.txt')
  Invoke-Native $UV pip install --python $Py -e $Root --no-deps

  Write-Step 'LilyPond'
  Expand-Flat (Get-File $LILY_URL 'lilypond.zip') (Join-Path $Tools 'lilypond')

  Write-Step 'FluidSynth'
  Expand-Flat (Get-File $FLUID_URL 'fluidsynth.zip') (Join-Path $Tools 'fluidsynth')

  Write-Step 'ffmpeg'
  Expand-Flat (Get-File $FFMPEG_URL 'ffmpeg.zip') (Join-Path $Tools 'ffmpeg')

  Write-Step 'SoundFont'
  $sfDir = Join-Path $Tools 'soundfonts'; New-Item -ItemType Directory -Force $sfDir | Out-Null
  foreach ($k in $SF_URLS.Keys) {
    $d = Join-Path $sfDir $k
    if ($Force -or -not (Test-Path $d)) { Copy-Item (Get-File $SF_URLS[$k] $k) $d -Force }
  }

  if (-not $SkipOMR) {
    Write-Step 'Silniki OMR'
    & (Join-Path $Root 'scripts\install_omr.ps1') -Tools $Tools -UV $UV -CPU:$CPU -Force:$Force -AudiverisUrl $AUDIVERIS_URL
    if ($LASTEXITCODE) { throw 'Instalacja silników OMR nie powiodła się' }
  }
}

if (-not $SkipExe) {
  Write-Step 'Budowa .exe (PyInstaller, onedir)'
  $ico = Join-Path $Root 'altextractor\app\theme\icon.ico'
  if (-not (Test-Path $ico)) { Invoke-Native $Py (Join-Path $Root 'scripts\make_icon.py') }
  if (Get-Process $App -ErrorAction SilentlyContinue) { throw "$App jest uruchomiony – zamknij program i uruchom build.ps1 ponownie." }
  Push-Location $Root
  try {
    Invoke-Native $Py -m PyInstaller --noconfirm --clean --log-level WARN --distpath (Join-Path $Root 'bin') --workpath (Join-Path $env:TEMP 'miocanto_pyinstaller') (Join-Path $Root 'altextractor.spec')
  } finally { Pop-Location }

  Write-Step 'Autotest programu'
  $st = Join-Path $Tools '_cache\selftest'
  $p = Start-Process -FilePath (Join-Path $Root "bin\$App\$App.exe") -ArgumentList '--selftest', "`"$st`"" -Wait -PassThru
  if ($p.ExitCode) { Write-Host "  UWAGA: autotest nie przeszedł – szczegóły: $st\selftest.json" -ForegroundColor Yellow }
  else { Write-Host '  autotest OK (PDF, MIDI, 2×MP3, MusicXML)' }

  Write-Step 'Skrót na pulpicie'
  $exe = Join-Path $Root "bin\$App\$App.exe"
  $desktop = [Environment]::GetFolderPath('Desktop')
  $ws = New-Object -ComObject WScript.Shell
  $lnk = $ws.CreateShortcut((Join-Path $desktop "$App.lnk"))
  $lnk.TargetPath = $exe
  $lnk.WorkingDirectory = Split-Path $exe
  $lnk.IconLocation = (Join-Path $Root 'altextractor\app\theme\icon.ico') + ',0'
  $lnk.Description = "$App – Twoja partia, Twoje tempo"
  $lnk.Save()
  Write-Host "  skrót: $(Join-Path $desktop "$App.lnk")"
}

Write-Host "`nGotowe." -ForegroundColor Green
