$ErrorActionPreference = 'Stop'
$root = "$PSScriptRoot\dist"
$data = Join-Path $env:RUNNER_TEMP 'Ferelix données'
$proc = [Diagnostics.ProcessStartInfo]::new("$root\python\python.exe")
$proc.UseShellExecute = $false
$proc.RedirectStandardInput = $true
foreach ($item in @("$root\server\launch.py", $data, "18659", "local")) { $proc.ArgumentList.Add($item) }
$p = [Diagnostics.Process]::Start($proc)
try {
    for ($i=0; $i -lt 90; $i++) {
        if ($p.HasExited) { throw "Server exited: $($p.ExitCode)" }
        try { if ((Invoke-RestMethod http://127.0.0.1:18659/health).status -eq 'ok') { break } } catch {}
        Start-Sleep 1
    }
    if ((Invoke-WebRequest http://127.0.0.1:18659/).Content -notmatch 'id="app"') { throw 'Web client missing' }
    if ((Invoke-RestMethod http://127.0.0.1:18659/api/v1/setup/status).setup_complete) { throw 'Unexpected admin' }
} finally {
    if (!$p.HasExited) { $p.StandardInput.WriteLine('stop'); if (!$p.WaitForExit(30000)) { $p.Kill($true); throw 'Shutdown failed' } }
}
if ($p.ExitCode -ne 0) { throw 'Server failed' }
