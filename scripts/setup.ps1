# Setup / doctor for atlas-plugin-video-notes (Windows). Safe to re-run.
# Installs the plugin venv (downloaders + faster-whisper; CUDA wheels only when the Atlas machine profile says CUDA),
# then prints what this machine resolves to (scripts/config.py). Nothing here names a path on one PC.
$ErrorActionPreference = "Stop"
$pluginDir = Split-Path -Parent $PSScriptRoot
$dataDir = Join-Path $env:USERPROFILE ".xpanel\plugins\data\video-notes"
New-Item -ItemType Directory -Force -Path $dataDir | Out-Null
$mirror = @("-i", "https://pypi.tuna.tsinghua.edu.cn/simple")

$venvPy = Join-Path $pluginDir ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
  Write-Host "Creating plugin venv..."
  python -m venv (Join-Path $pluginDir ".venv")
}
& $venvPy -m pip install -U playwright httpx yt-dlp @mirror

# Whisper: skip when this machine points asr.python at its own Whisper venv (state.json)
$state = Join-Path $dataDir "state.json"
$asrPy = ""
if (Test-Path $state) { $asrPy = ((Get-Content $state -Raw | ConvertFrom-Json).asr).python }
if ($asrPy) {
  Write-Host "Whisper: using $asrPy (state.json asr.python), not installing into the plugin venv"
} else {
  & $venvPy -m pip install -U faster-whisper numpy @mirror
  $profilePath = Join-Path $env:USERPROFILE ".xpanel\machine.json"
  $cuda = (Test-Path $profilePath) -and (Get-Content $profilePath -Raw | ConvertFrom-Json).cuda
  if ($cuda) {
    Write-Host "CUDA machine: installing cuBLAS / cuDNN wheels (large download)"
    & $venvPy -m pip install -U nvidia-cublas-cu12 nvidia-cudnn-cu12 @mirror
  }
}

& $venvPy (Join-Path $PSScriptRoot "config.py")
