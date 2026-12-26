# Run again in a fresh folder while keeping the submitted evidence untouched.
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONUTF8="1"
$env:CUDA_VISIBLE_DEVICES=""
$dest = Join-Path $PSScriptRoot ("reruns/" + (Get-Date -Format "yyyyMMdd-HHmmss-fff"))
New-Item -ItemType Directory -Path $dest | Out-Null
foreach($name in 'scalereplay','examples','tests','experiment.py','baseline.py','prefetch_demo.py','verify.py','dlio_run.py') {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination $dest -Recurse
}
foreach($name in 'upstream','.deps'){
    New-Item -ItemType Junction -Path (Join-Path $dest $name) -Target (Join-Path $PSScriptRoot $name) | Out-Null
}
function Invoke-ReplayPython {
    & python @args
    if($LASTEXITCODE -ne 0){throw "Python stopped with code $LASTEXITCODE"}
}
Push-Location -LiteralPath $dest
try {
    Invoke-ReplayPython baseline.py
    Invoke-ReplayPython dlio_run.py 6
    Invoke-ReplayPython dlio_run.py 20
    Invoke-ReplayPython experiment.py 5
    Invoke-ReplayPython prefetch_demo.py
    Invoke-ReplayPython -m scalereplay run examples/projection.py --copies 40
    Invoke-ReplayPython -m unittest discover -s tests -v
    Invoke-ReplayPython verify.py
    Write-Output "New measurements saved in $dest/results"
} finally {
    Pop-Location
}
