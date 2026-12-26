param([string]$Destination=("reruns/v2-"+(Get-Date -Format 'yyyyMMdd-HHmmss-fff')))
$ErrorActionPreference="Stop"
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONUTF8='1'
$env:CUDA_VISIBLE_DEVICES=''
if(Test-Path -LiteralPath $Destination){throw "Choose a fresh results directory."}
New-Item -ItemType Directory -Path $Destination | Out-Null
function Invoke-ScaleReplayPython {
    & python @args
    if($LASTEXITCODE -ne 0){ throw "Simulation command failed: $args" }
}
Invoke-ScaleReplayPython bench_source.py "$Destination/source"
Invoke-ScaleReplayPython bench_joint.py $Destination
Invoke-ScaleReplayPython bench_scale.py $Destination
Invoke-ScaleReplayPython bench_storage.py $Destination
Invoke-ScaleReplayPython bench_reference.py $Destination
Invoke-ScaleReplayPython bench_startup.py $Destination
Invoke-ScaleReplayPython bench_combined.py $Destination
Invoke-ScaleReplayPython -m unittest discover -s tests -v
Invoke-ScaleReplayPython verify_v2.py $Destination
Write-Output "Results available in $Destination"
