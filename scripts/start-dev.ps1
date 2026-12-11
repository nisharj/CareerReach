param([switch]$NoBrowser)

$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $careerreachArgs = @('web')
    if ($NoBrowser) { $careerreachArgs += '--no-browser' }
    uv run --locked --no-sync careerreach @careerreachArgs
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
finally { Pop-Location }
