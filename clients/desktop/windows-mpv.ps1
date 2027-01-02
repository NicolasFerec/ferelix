$ErrorActionPreference = 'Stop'
$cpu = node -p process.arch
if ($cpu -eq 'arm64') {
    $platform = 'aarch64'
    $digest = '2d6c2be4386b90a7f93340df0382272b16769849e1002a055a85dbc7a31786d9'
} elseif ($cpu -eq 'x64') {
    $platform = 'x86_64'
    $digest = '9f7cb0c52e4e1297aa5ab2e33fe59273b81646a8d93b9361042d8d4c875d3af5'
} else { throw 'Unsupported CPU' }
Invoke-WebRequest "https://github.com/shinchiro/mpv-winbuild-cmake/releases/download/20261210/mpv-dev-$platform-20261210-git-afd386480c.7z" -OutFile mpv.7z
if ((Get-FileHash mpv.7z).Hash -ne $digest) { throw 'Invalid libmpv download' }
7z e -y mpv.7z -r libmpv-2.dll
if ($LASTEXITCODE -ne 0 -or !(Test-Path libmpv-2.dll)) { throw 'Missing libmpv' }
