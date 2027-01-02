param([string]$Destination = '.')
$ErrorActionPreference = 'Stop'
# Same stock release and x64 variants as jellyfin/jellyfin-desktop.
$version = '20261108-git-55d3feb45c'
$release = $version.Split('-')[0]
$hashes = @{
    'aarch64' = 'f7d3b2d97d07b5758cb277412ed95dc55aac2112397b6d06161d0b58c3e941fc'
    'x86_64' = '7c147cb7ceaba717414e782ef4398de728f679db6e86daaa8aeb175670cb7994'
    'x86_64-v3' = '821a0b08b2424c8bb5972f3a5fc3be42c377a8646f815b55f42f1f0b125ad821'
}
$cpu = node -p process.arch
if ($cpu -eq 'arm64') {
    $variants = @{ 'aarch64' = 'libmpv-2.dll' }
} elseif ($cpu -eq 'x64') {
    $variants = @{ 'x86_64' = 'libmpv-2.dll'; 'x86_64-v3' = 'libmpv-v3.dll' }
} else { throw 'Unsupported CPU' }

$temp = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $temp | Out-Null
try {
    foreach ($platform in $variants.Keys) {
        $archive = Join-Path $temp "mpv-dev-$platform-$version.7z"
        $url = "https://github.com/shinchiro/mpv-winbuild-cmake/releases/download/$release/mpv-dev-$platform-$version.7z"
        Invoke-WebRequest $url -OutFile $archive
        if ((Get-FileHash $archive -Algorithm SHA256).Hash -ne $hashes[$platform]) {
            throw "Invalid libmpv download for $platform"
        }
        7z e -y $archive "-o$temp" libmpv-2.dll
        $dll = Join-Path $temp 'libmpv-2.dll'
        if ($LASTEXITCODE -ne 0 -or !(Test-Path $dll)) { throw "Missing libmpv for $platform" }
        Move-Item -Force $dll (Join-Path $Destination $variants[$platform])
    }
} finally {
    Remove-Item -Recurse -Force $temp
}
