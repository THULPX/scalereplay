param([switch]$Full)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

function Invoke-UpstreamGit {
    & git @args
    if ($LASTEXITCODE -ne 0) {
        throw "Git failed: $($args -join ' ')"
    }
}

$repositories = @(
    @{ Path = 'Phantora'; Owner = 'QDelta'; Name = 'Phantora'; Revision = '301d9d976a13067cc0f5438912395a11efba5f8e' }
)
if ($Full) {
    $repositories += @(
        @{ Path = 'Simulon'; Owner = 'tiberiuiancu'; Name = 'Simulon'; Revision = 'dc6235cc043a819a82f8d5e47772a7be9beb80cc' },
        @{ Path = 'dlio'; Owner = 'argonne-lcf'; Name = 'dlio_benchmark'; Revision = '6ab539d2ef964a718d8f55980575b7cfce227631' },
        @{ Path = 'pytorch-examples'; Owner = 'pytorch'; Name = 'examples'; Revision = 'acc295dc7b90714f1bf47f06004fc19a7fe235c4' },
        @{ Path = 'nanoGPT'; Owner = 'karpathy'; Name = 'nanoGPT'; Revision = '3adf61e154c3fe3fca428ad6bc3818b27a3b8291' }
    )
}
foreach ($repository in $repositories) {
    $destination = Join-Path 'upstream' $repository.Path
    $source = "https://github.com/$($repository.Owner)/$($repository.Name).git"
    if (Test-Path -LiteralPath (Join-Path $destination '.git')) {
        $current = Invoke-UpstreamGit -C $destination rev-parse HEAD
        if ($current -eq $repository.Revision) {
            continue
        }
        throw "Existing repository at a different revision: $destination"
    }
    if (Test-Path -LiteralPath $destination) {
        throw "Destination already exists: $destination"
    }
    Invoke-UpstreamGit init --quiet $destination
    Invoke-UpstreamGit -C $destination remote add origin $source
    Invoke-UpstreamGit -C $destination fetch --quiet --depth=1 origin $repository.Revision
    Invoke-UpstreamGit -C $destination checkout --quiet --detach FETCH_HEAD
}
