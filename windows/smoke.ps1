$ErrorActionPreference = 'Stop'
$root = "$PSScriptRoot\dist"
$data = Join-Path $env:RUNNER_TEMP 'Ferelix données'
$arch = (Get-Content "$root\build.json" | ConvertFrom-Json).arch
$expected = if ($arch -eq 'arm64') { 0xaa64 } else { 0x8664 }
foreach ($binary in 'python\python.exe', 'ffmpeg\ffmpeg.exe', 'ffmpeg\ffprobe.exe') {
    $reader = [IO.BinaryReader]::new([IO.File]::OpenRead((Join-Path $root $binary)))
    try {
        $reader.BaseStream.Position = 0x3c
        $reader.BaseStream.Position = $reader.ReadUInt32() + 4
        if ($reader.ReadUInt16() -ne $expected) { throw "Wrong architecture for $binary" }
    } finally { $reader.Dispose() }
}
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
$check = @'
import os, sys
dll = os.add_dll_directory(os.path.join(sys.prefix, "packages", "pywin32_system32"))
import win32wnet, win32crypt, psutil
resource = win32wnet.NETRESOURCE()
resource.dwType = 1
cipher = win32crypt.CryptProtectData(b"test", "Ferelix", None, None, None, 1)
assert win32crypt.CryptUnprotectData(cipher, None, None, None, 1)[1] == b"test"
assert psutil.virtual_memory().total > 0

import asyncio
from app.services import background_process

async def check_analysis_priority():
    parent = psutil.Process()
    original = parent.nice(), parent.ionice()
    child = await background_process.spawn(
        sys.executable, "-c", "import sys; sys.stdin.read()", stdin=asyncio.subprocess.PIPE
    )
    try:
        process = psutil.Process(child.pid)
        assert process.nice() == psutil.BELOW_NORMAL_PRIORITY_CLASS
        assert process.ionice() == psutil.IOPRIO_VERYLOW
        assert (parent.nice(), parent.ionice()) == original
    finally:
        await child.communicate(b"")

asyncio.run(check_analysis_priority())
'@
& "$root\python\python.exe" -c $check
if ($LASTEXITCODE) { throw 'Windows runtime incomplete' }
& "$root\ffmpeg\ffmpeg.exe" -v error -f lavfi -i color=size=320x240 -frames:v 2 -c:v libx264 "$data\test.mp4"
if ($LASTEXITCODE) { throw 'Encoding failed' }
& "$root\ffmpeg\ffprobe.exe" -v error -show_streams "$data\test.mp4"
if ($LASTEXITCODE) { throw 'File probing failed' }
