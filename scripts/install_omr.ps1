# Instalacja silnikow OMR w osobnych srodowiskach (maja sprzeczne zaleznosci). Wywolywane z build.ps1.
param([string]$Tools, [string]$UV, [switch]$CPU, [switch]$Force, [string]$AudiverisUrl)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Omr = Join-Path $Tools 'omr'
New-Item -ItemType Directory -Force $Omr | Out-Null

function Invoke-Native {
  $exe = $args[0]; $rest = @(); if ($args.Count -gt 1) { $rest = $args[1..($args.Count - 1)] }
  $ErrorActionPreference = 'Continue'
  & $exe @rest
  if ($LASTEXITCODE) { throw "Polecenie nie powiodlo sie ($LASTEXITCODE): $exe $rest" }
}

function New-EngineVenv([string]$name, [string[]]$packages) {
  $dir = Join-Path $Omr $name
  $py = Join-Path $dir 'Scripts\python.exe'
  if ($Force -and (Test-Path $dir)) { Remove-Item $dir -Recurse -Force }
  if (-not (Test-Path $py)) { Invoke-Native $UV venv $dir --python 3.12 }
  Invoke-Native $UV pip install --python $py @packages
  return $py
}

Write-Host '--- homr'
$homrPkg = if ($CPU) { 'homr[cpu]' } else { 'homr[cuda]' }
$null = New-EngineVenv 'homr' @($homrPkg)

Write-Host '--- oemer'
# oemer 0.1.8: modele ONNX wymagaja onnxruntime <= 1.19 (nowsze odrzucaja ujemne 'pads')
[string[]]$oemerPkgs = @('oemer', 'onnxruntime-gpu==1.19.2', 'numpy<2', 'scipy<1.14', 'scikit-learn<1.6', 'opencv-python-headless<4.11')
if ($CPU) { $oemerPkgs = @('oemer', 'onnxruntime==1.19.2', 'numpy<2', 'scipy<1.14', 'scikit-learn<1.6', 'opencv-python-headless<4.11') }
$null = New-EngineVenv 'oemer' $oemerPkgs

Write-Host '--- Audiveris'
$aud = Join-Path $Tools 'audiveris'
if ($Force -or -not (Test-Path (Join-Path $aud 'Audiveris.exe'))) {
  $msi = Join-Path $Tools '_downloads\audiveris.msi'
  if (-not (Test-Path $msi)) { Invoke-WebRequest $AudiverisUrl -OutFile "$msi.part" -UseBasicParsing; Move-Item "$msi.part" $msi -Force }
  $tmp = Join-Path $Tools '_audiveris_extract'
  if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
  # instalacja administracyjna = samo rozpakowanie plikow, bez rejestru i bez uprawnien administratora
  $p = Start-Process msiexec.exe -ArgumentList @('/a', "`"$msi`"", '/qn', "TARGETDIR=`"$tmp`"") -Wait -PassThru
  if ($p.ExitCode -ne 0) { throw "Rozpakowanie Audiveris nie powiodlo sie (msiexec $($p.ExitCode))" }
  $exe = Get-ChildItem $tmp -Recurse -Filter 'Audiveris.exe' | Select-Object -First 1
  if (-not $exe) { throw 'Nie znaleziono Audiveris.exe po rozpakowaniu' }
  if (Test-Path $aud) { Remove-Item $aud -Recurse -Force }
  Move-Item $exe.Directory.FullName $aud
  Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host 'OMR: gotowe'
