# Every release requires a signed update manifest. Authenticode is optional.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$build = Get-Content dist/build.json | ConvertFrom-Json
$version = $build.version
if (!$env:WINDOWS_UPDATE_KEY) { throw 'WINDOWS_UPDATE_KEY is required' }
if ([bool]$env:WINDOWS_PFX -ne [bool]$env:WINDOWS_PFX_PASSWORD) { throw 'Incomplete Authenticode credentials' }
$authenticode = [bool]$env:WINDOWS_PFX
$cert = $null
$pfx = Join-Path $env:RUNNER_TEMP 'windows.pfx'
$key = [Security.Cryptography.RSA]::Create()
try {
    $key.ImportFromPem($env:WINDOWS_UPDATE_KEY)
    if ($key.KeySize -lt 3072) { throw 'Expected RSA 3072 or larger' }
    $key.ExportSubjectPublicKeyInfoPem() | Set-Content dist/updates.pem -Encoding ascii
    Remove-Item Env:WINDOWS_UPDATE_KEY
    $build | Add-Member -NotePropertyName authenticode -NotePropertyValue $authenticode -Force
    $build | ConvertTo-Json | Set-Content dist/build.json -Encoding utf8NoBOM
    $options = @()
    if ($authenticode) {
        $tool = (Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\signtool.exe" | Sort-Object FullName -Descending | Select-Object -First 1).FullName
        if (!$tool) { throw 'Missing Windows signing tools' }
        [IO.File]::WriteAllBytes($pfx, [Convert]::FromBase64String($env:WINDOWS_PFX))
        $password = ConvertTo-SecureString $env:WINDOWS_PFX_PASSWORD -AsPlainText -Force
        Remove-Item Env:WINDOWS_PFX,Env:WINDOWS_PFX_PASSWORD
        $cert = Import-PfxCertificate -FilePath $pfx -Password $password -CertStoreLocation Cert:\CurrentUser\My | Where-Object HasPrivateKey
        if (@($cert).Count -ne 1) { throw 'Expected one signing identity' }
        $sign = @('sign','/sha1',$cert.Thumbprint,'/fd','SHA256','/tr','http://timestamp.digicert.com','/td','SHA256')
        & $tool @sign dist/host/Ferelix.exe Prepare.exe
        if ($LASTEXITCODE) { throw 'Host signing failed' }
        $command = '/Sferelix=$q' + $tool + '$q ' + ($sign -join ' ') + ' $f'
        $options = @('/DSigned', $command)
    }
    & "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" /Qp "/DVersion=$version" @options setup.iss
    if ($LASTEXITCODE) { throw 'Installer build failed' }
    $name = "Ferelix-Server-$version-win-x64.exe"
    if ($version -like '0.0.0-rolling.*') {
        Rename-Item "output/$name" 'Ferelix-Server-rolling-win-x64.exe'
        $name = 'Ferelix-Server-rolling-win-x64.exe'
    }
    if ($authenticode) {
        foreach ($path in @("output/$name",'dist/host/Ferelix.exe','Prepare.exe')) {
            $auth = Get-AuthenticodeSignature -FilePath $path
            if ($auth.Status -ne 'Valid' -or !$auth.TimeStamperCertificate -or $auth.SignerCertificate.Thumbprint -ne $cert.Thumbprint) { throw "Untrusted signature on $path" }
        }
    }
    $hash = (Get-FileHash "output/$name" -Algorithm SHA256).Hash.ToLowerInvariant()
    "$hash  $name" | Set-Content "output/$name.sha256" -Encoding ascii
    $manifest = Join-Path $PSScriptRoot 'output/windows-x64.json'
    $parts = uv run --no-project --python 3.15.3 parts.py "output/$name" | ConvertFrom-Json
    if ($LASTEXITCODE -or $parts.Count -ne 5) { throw 'Installer split failed' }
    @{authenticode=$authenticode; parts=$parts; version=$version; file=$name; sha256=$hash; size=(Get-Item "output/$name").Length; revision=$build.revision; sequence=$build.sequence} |
        ConvertTo-Json -Depth 6 -Compress | Set-Content $manifest -Encoding utf8NoBOM
    $signature = $key.SignData([IO.File]::ReadAllBytes($manifest),[Security.Cryptography.HashAlgorithmName]::SHA256,[Security.Cryptography.RSASignaturePadding]::Pkcs1)
    [IO.File]::WriteAllBytes("$manifest.sig",$signature)
} finally {
    $key.Dispose()
    Remove-Item $pfx -Force -ErrorAction SilentlyContinue
    if ($cert) { $cert | Remove-Item -DeleteKey }
}
