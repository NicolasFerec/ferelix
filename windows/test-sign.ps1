# PRs exercise the release code with a disposable key and never upload the result.
$ErrorActionPreference = 'Stop'
Remove-Item Env:WINDOWS_PFX,Env:WINDOWS_PFX_PASSWORD,Env:WINDOWS_UPDATE_KEY -ErrorAction SilentlyContinue
function Expect-Rejection([string]$message) {
    try { & "$PSScriptRoot\sign.ps1" }
    catch {
        if ($_.Exception.Message -ne $message) { throw }
        return
    }
    throw "Expected rejection: $message"
}
Expect-Rejection 'WINDOWS_UPDATE_KEY is required'
$key = [Security.Cryptography.RSA]::Create(3072)
try {
    $env:WINDOWS_UPDATE_KEY = $key.ExportPkcs8PrivateKeyPem()
    $env:WINDOWS_PFX = 'incomplete'
    Expect-Rejection 'Incomplete Authenticode credentials'
    Remove-Item Env:WINDOWS_PFX
    & "$PSScriptRoot\sign.ps1"
} finally {
    $key.Dispose()
    Remove-Item Env:WINDOWS_UPDATE_KEY -ErrorAction SilentlyContinue
}
