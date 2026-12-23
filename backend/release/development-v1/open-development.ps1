param([Parameter(Mandatory = $true)][ValidatePattern('^kalai-dev-[a-z0-9-]{12,52}$')][string]$RunId)

$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../..')).Path
$Python = Join-Path $Root '.venv/Scripts/python.exe'
$Entry = Join-Path $PSScriptRoot 'kalai-development.py'
$env:PYTHON_DOTENV_DISABLED = '1'
& $Python -I -B $Entry run --run-id $RunId
$Exit = $LASTEXITCODE
Write-Host "Development console exited with code $Exit."
exit $Exit
