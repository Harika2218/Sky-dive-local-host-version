$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    Write-Host "Creating Python 3.11 virtual environment..."
    $py311 = "C:\Users\evuri\AppData\Local\Programs\Python\Python311\python.exe"
    if (Test-Path $py311) {
        & $py311 -m venv .venv
    } else {
        py -3.11 -m venv .venv
    }
}

$env:PYTHONPATH = Join-Path $PSScriptRoot "src"
& $venvPython -m skydive.app
