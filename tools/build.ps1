param([string]$Version = '0.1.2')
$ErrorActionPreference = 'Stop'
if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw 'Invalid version' }
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
& ./.venv/Scripts/python.exe -m pytest -q
if ($LASTEXITCODE -ne 0) { throw 'Tests failed' }
& ./.venv/Scripts/python.exe -m PyInstaller --noconfirm --windowed --onedir --name VoiceKnob --paths src --collect-all sherpa_onnx --distpath "releases/$Version" --workpath "build/$Version" run.py
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
$modelSource = Join-Path (Get-Location) 'models/sherpa-onnx-streaming-zipformer-zh-int8-2025-06-30'
$modelDestination = Join-Path (Get-Location) "releases/$Version/VoiceKnob/models"
New-Item -ItemType Directory -Force -Path $modelDestination | Out-Null
Copy-Item -LiteralPath $modelSource -Destination $modelDestination -Recurse -Force
Copy-Item -LiteralPath 'docs/user-guide.md' -Destination "releases/$Version/VoiceKnob/README.md" -Force
Copy-Item -LiteralPath 'docs/device-protocol.md' -Destination "releases/$Version/VoiceKnob/device-protocol.md" -Force
