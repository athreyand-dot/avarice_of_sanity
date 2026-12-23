# One operator interface for the versioned observation and integrated candidates.
[CmdletBinding()]
param(
    [ValidateSet('Verify', 'Custody', 'Release-Draft', 'Enroll', 'Trust-Draft', 'Install-Trust',
        'Eligibility-Form', 'Bind-Credential', 'Approve', 'First-Slot-Draft', 'Inspect', 'Observe',
        'Show', 'Review-Form', 'Publish-Review', 'Continuation-Draft', 'Publish-Continuation',
        'Qualify-Observation', 'Integrated-Verify', 'Integrated-Draft', 'Integrated-Inspect', 'Integrated-Run')]
    [string]$Action = 'Verify',

    [string]$Work,
    [string]$ObservationWork,
    [string]$Python,
    [string]$Key,
    [string]$Name,
    [ValidateSet('release_owner', 'release_reviewer', 'execution_owner', 'account_owner', 'reviewer', 'continuation_authorizer')]
    [string]$Role,
    [ValidateSet('observation-release', 'observation-eligibility', 'observation-first-slot',
        'observation-continuation-eligibility', 'integrated-release', 'integrated-execution', 'integrated-eligibility')]
    [string]$Approval,
    [ValidateSet('A', 'B', 'C', 'D')]
    [string]$Arm,
    [ValidateRange(1, 12)]
    [int]$Slot = 1,
    [string]$RunId,
    [string]$Expiry,
    [switch]$Continuation
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$backend = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
if (-not $Python) {
    $Python = Join-Path (Split-Path -Parent $backend) '.venv\Scripts\python.exe'
}
$Python = (Resolve-Path -LiteralPath $Python).Path
$observationModule = 'scripts.review_eval.observation_release_v1'
$integratedModule = 'scripts.review_eval.integrated_release_v1'

function Get-RequiredPath([string]$Value, [string]$ParameterName) {
    if ([string]::IsNullOrWhiteSpace($Value)) {
        throw "Supply -$ParameterName."
    }
    $path = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Value)
    if ($path -match '(^|[\\/])\.env(?:\.[^\\/]*)?([\\/]|$)') {
        throw "The path for -$ParameterName must be outside secret files."
    }
    return $path
}

function Invoke-ReleasePython([string]$Module, [string[]]$Arguments) {
    $previousDotenv = $env:PYTHON_DOTENV_DISABLED
    $env:PYTHON_DOTENV_DISABLED = '1'
    Push-Location -LiteralPath $backend
    try {
        & $Python -B -m $Module @Arguments
        if ($LASTEXITCODE -ne 0) {
            throw "$Module exited with code $LASTEXITCODE."
        }
    }
    finally {
        Pop-Location
        $env:PYTHON_DOTENV_DISABLED = $previousDotenv
    }
}

function Write-NewJson([string]$Path, [object]$Value) {
    $json = $Value | ConvertTo-Json -Depth 12
    $file = [IO.File]::Open($Path, [IO.FileMode]::CreateNew)
    try {
        $bytes = [Text.UTF8Encoding]::new($false).GetBytes($json + [Environment]::NewLine)
        $file.Write($bytes, 0, $bytes.Length)
    }
    finally {
        $file.Dispose()
    }
}

if ($Action -in @('Verify', 'Custody', 'Integrated-Verify')) {
    switch ($Action) {
        'Verify' { Invoke-ReleasePython $observationModule @('verify') }
        'Custody' { Invoke-ReleasePython $observationModule @('custody') }
        'Integrated-Verify' { Invoke-ReleasePython $integratedModule @('verify') }
    }
    return
}

$Work = Get-RequiredPath $Work 'Work'
[void][IO.Directory]::CreateDirectory($Work)
if ($Key) { $Key = Get-RequiredPath $Key 'Key' }
$observationArgs = @('--work', $Work)
$reviewForm = Join-Path $Work ('review-{0:D2}.draft.json' -f $Slot)
$continuationForm = Join-Path $Work 'continuation.draft.json'
$eligibilityName = if ($Continuation) { 'continuation-eligibility' } else { 'eligibility' }
$consoleForm = Join-Path $Work "$eligibilityName.console.json"
$boundEligibility = Join-Path $Work "$eligibilityName.json"

switch ($Action) {
    'Release-Draft' { Invoke-ReleasePython $observationModule (@('release-draft') + $observationArgs) }
    'Enroll' {
        if (-not $Role -or -not $Name -or -not $Key) { throw 'Supply -Role, -Name and -Key.' }
        $record = Join-Path $Work "$Role-enrollment.json"
        Invoke-ReleasePython $observationModule @('enroll', '--role', $Role, '--name', $Name, '--key', $Key, '--form', $record)
    }
    'Trust-Draft' {
        Invoke-ReleasePython $observationModule (@('trust-draft', '--output', (Join-Path $Work 'trust.json')) + $observationArgs)
    }
    'Install-Trust' {
        $principal = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
        if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
            throw 'Machine trust installation requires an elevated 64-bit Windows PowerShell session.'
        }
        if (-not [Environment]::Is64BitProcess) { throw 'Use 64-bit Windows PowerShell.' }
        $verified = Join-Path $Work 'trust-installation.json'
        Invoke-ReleasePython $observationModule (@('trust-draft', '--output', $verified) + $observationArgs)
        $registry = 'HKLM:\SOFTWARE\Kalai\ValidationReleaseV1'
        if (Test-Path -LiteralPath $registry) { throw 'Machine trust already exists.' }
        $trust = Get-Content -LiteralPath $verified -Raw
        [void](New-Item -Path $registry)
        [void](New-ItemProperty -LiteralPath $registry -Name TrustJson -Value $trust -PropertyType String)
    }
    'Eligibility-Form' {
        Write-NewJson $consoleForm ([ordered]@{
            plan = 'Free'
            organization = $null
            project = $null
            checked_at = $null
            verified_in_console = $false
            process_key_matches_project = $false
            model_available_in_project = $false
            console_evidence_reference = $null
            model_limits = @{ 'openai/gpt-oss-120b' = @{ rpm = 0; rpd = 0; tpm = 0; tpd = 0 } }
            model_wire_limits = @{ context_tokens = 0; max_completion_tokens = 0 }
            console_remaining = @{ daily_requests = 0; daily_tokens = 0 }
        })
        Write-Output $consoleForm
    }
    'Bind-Credential' {
        Invoke-ReleasePython $observationModule @('credential-bind', '--form', $consoleForm, '--output', $boundEligibility)
    }
    'Approve' {
        if (-not $Approval -or -not $Role -or -not $Key) { throw 'Supply -Approval, -Role and -Key.' }
        $draft = Join-Path $Work "$Approval.draft.json"
        Invoke-ReleasePython $observationModule (@('sign', '--form', $draft, '--role', $Role, '--key', $Key) + $observationArgs)
    }
    'First-Slot-Draft' {
        if (-not $RunId -or -not $Expiry) { throw 'Supply -RunId and -Expiry.' }
        Invoke-ReleasePython $observationModule (@('first-draft', '--run-id', $RunId, '--expiry', $Expiry) + $observationArgs)
    }
    'Inspect' { Invoke-ReleasePython $observationModule (@('inspect') + $observationArgs) }
    'Observe' { Invoke-ReleasePython $observationModule (@('run') + $observationArgs) }
    'Show' { Invoke-ReleasePython $observationModule (@('show', '--slot', $Slot) + $observationArgs) }
    'Review-Form' { Invoke-ReleasePython $observationModule (@('form', '--slot', $Slot, '--form', $reviewForm) + $observationArgs) }
    'Publish-Review' {
        if (-not $Key) { throw 'Supply the reviewer -Key.' }
        Invoke-ReleasePython $observationModule (@('review-sign', '--slot', $Slot, '--form', $reviewForm, '--key', $Key) + $observationArgs)
    }
    'Continuation-Draft' {
        Invoke-ReleasePython $observationModule (@('draft-continuation', '--form', $continuationForm) + $observationArgs)
    }
    'Publish-Continuation' {
        if (-not $Key) { throw 'Supply the continuation authorizer -Key.' }
        Invoke-ReleasePython $observationModule (@('continue', '--form', $continuationForm, '--key', $Key) + $observationArgs)
    }
    'Qualify-Observation' { Invoke-ReleasePython $observationModule (@('qualify') + $observationArgs) }
    { $_ -in @('Integrated-Draft', 'Integrated-Inspect', 'Integrated-Run') } {
        if (-not $RunId -or -not $Expiry -or -not $Arm) { throw 'Supply -RunId, -Expiry and -Arm.' }
        $ObservationWork = Get-RequiredPath $ObservationWork 'ObservationWork'
        $command = $Action.Substring('Integrated-'.Length).ToLowerInvariant()
        Invoke-ReleasePython $integratedModule ($observationArgs + @($command, '--observation-work', $ObservationWork,
            '--run-id', $RunId, '--expiry', $Expiry, '--arm', $Arm))
    }
}
