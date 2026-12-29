# Run from any directory. Forward --status, --version, --live, or the default desk.
$ErrorActionPreference = 'Stop'
if ($args -contains '--project') {
    if ($args.Count -lt 2 -or $args[0] -ne '--project' -or @($args -eq '--project').Count -ne 1) {
        throw 'Put --project head, --project foot or --project path/to/profile.json first.'
    }
    $target = $args[1]
    $args = @($args | Select-Object -Skip 2)
    if (-not $args.Count) { $args = @('--status') }
    if ($target -eq 'foot') {
        $local = Join-Path $PSScriptRoot 'foot.ps1'
        if (-not (Test-Path -LiteralPath $local -PathType Leaf)) { throw 'Local foot project is not installed. Use your own profile.json.' }
        if ($args[0] -eq '--status') { $args[0] = 'status' }
        if ($args[0] -notin @('status','verify','live','stop','preview','study','match','recall','replay')) {
            throw 'Unsupported action for the foot project.'
        }
        & $local @args
        return
    } elseif ($target -like '*.json') {
        $mode = $args[0]
        if ($mode -eq '--status') { $mode = 'status' }
        if ($mode -notin @('status','preflight','screen','report')) { throw 'Unsupported action for a review profile.' }
        $args = @('--review', $mode, $target) + @($args | Select-Object -Skip 1)
    } elseif ($target -ne 'head' -or $args[0] -eq '--review') {
        throw 'Unknown project or action. Choose head, foot or an explicit review profile.json.'
    }
}
$python = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
if ($env:MOONFORGE_PYTHON) {$python = $env:MOONFORGE_PYTHON}
if (-not (Test-Path -LiteralPath $python)) {
    if ($env:MOONFORGE_PYTHON) {throw 'Check MOONFORGE_PYTHON.'}
    $python = (Get-Command python.exe -CommandType Application -ErrorAction Stop).Source
}
$entry = Join-Path $PSScriptRoot 'trial.py'
if ($args.Count -gt 0 -and $args[0] -eq '--review') {
    $rest = @($args | Select-Object -Skip 1)
    & $python -I -B -X utf8 (Join-Path $PSScriptRoot 'review.py') @rest
    if ($LASTEXITCODE -eq 2) {throw 'MoonForge review stopped. Check the selection and the saved guard report.'}
    if ($LASTEXITCODE -ne 0) {throw 'MoonForge review failed'}
    return
}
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
