# Windows one-command start:  powershell -ExecutionPolicy Bypass -File run.ps1   (add "test" to run tests)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path .venv)) { python -m venv .venv }
$py = ".\.venv\Scripts\python.exe"
if (-not (Test-Path .venv\.deps-ok)) {
  & $py -m pip install -q --upgrade pip
  & $py -m pip install -q -r requirements.txt
  if ($env:JOBPILOT_LITE -ne "1") {
    & $py -m pip install -q -r requirements-ml.txt --extra-index-url https://download.pytorch.org/whl/cpu
    if ($LASTEXITCODE -ne 0) { Write-Host "sentence-transformers failed; using built-in TF-IDF embeddings." }
  }
  New-Item .venv\.deps-ok -ItemType File | Out-Null
}
if (-not (Test-Path .env)) { Copy-Item .env.example .env; Write-Host "Created .env (mock mode)." }
$port = (Select-String -Path .env -Pattern '^PORT=(\d+)' | ForEach-Object { $_.Matches[0].Groups[1].Value }) ; if (-not $port) { $port = 8000 }
if ($args[0] -eq "test") { & $py -m pytest -q; exit $LASTEXITCODE }
Write-Host "JobPilot running at http://localhost:$port"
& $py -m uvicorn app.main:app --host 127.0.0.1 --port $port
