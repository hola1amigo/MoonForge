# Run from any directory. Forward --status, --version, --live, or the default desk.
$ErrorActionPreference = 'Stop'
$python = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
if ($env:MOONFORGE_PYTHON) {$python = $env:MOONFORGE_PYTHON}
if (-not (Test-Path -LiteralPath $python)) {
    if ($env:MOONFORGE_PYTHON) {throw 'Check MOONFORGE_PYTHON.'}
    $python = (Get-Command python.exe -CommandType Application -ErrorAction Stop).Source
}
$entry = Join-Path $PSScriptRoot 'trial.py'
if ($args.Count -gt 0 -and $args[0] -eq '--screen') {
    $rest = @($args | Select-Object -Skip 1)
    & $python -I -B (Join-Path $PSScriptRoot 'screen.py') @rest
    if ($LASTEXITCODE -ne 0) {throw 'MoonForge screening failed'}
    return
}
if ($MyInvocation.ExpectingInput) {
    $input | & $python -B -S $entry @args
} else {
    & $python -B -S $entry @args
}
if ($LASTEXITCODE -ne 0) {throw "MoonForge stopped with exit code $LASTEXITCODE"}
