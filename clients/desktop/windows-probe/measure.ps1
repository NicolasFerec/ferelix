$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force reports | Out-Null
Get-CimInstance Win32_VideoController | Select-Object Name,DriverVersion | ConvertTo-Json | Tee-Object reports/gpu.json
Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version,OSArchitecture | ConvertTo-Json | Tee-Object reports/os.json
Get-Item target/release/*.exe,target/release/*.dll | Select-Object Name,Length | ConvertTo-Json | Tee-Object reports/build.json
foreach ($line in Get-Content signals/SHA256SUMS) {
    $digest, $name = $line -split '  '
    if ((Get-FileHash "signals/$name").Hash -ne $digest) { throw "Signal mismatch $name" }
}
$errorsSeen = @()
foreach ($engine in 'samples','windows','mpv','software') {
    $exe = if ($engine -eq 'samples') { 'samples' } else { 'ferelix-windows-probe' }
    $base = "reports/$engine"
    Set-Content phase 'startup' -NoNewline
    $p = Start-Process "target/release/$exe.exe" -ArgumentList $engine -RedirectStandardOutput "$base.jsonl" -RedirectStandardError "$base.log" -PassThru
    $clock = [Diagnostics.Stopwatch]::StartNew()
    while (!$p.HasExited) {
        Start-Sleep -Milliseconds 400
        if ($clock.Elapsed.TotalSeconds -gt 145) {
            $p.Kill($true)
            break
        }
        $phase = Get-Content phase -Raw -ErrorAction SilentlyContinue
        if (!$phase -or $phase -in 'startup','transition') {continue}
        # Only count WebView2 processes descending from this Tauri instance.
        $children = @(Get-CimInstance Win32_Process -Filter "Name='msedgewebview2.exe'" -Property ParentProcessId,ProcessId)
        $ids = @($p.Id)
        do {
            $added = @($children | Where-Object { $_.ParentProcessId -in $ids -and $_.ProcessId -notin $ids } | ForEach-Object ProcessId)
            $ids += $added
        } while ($added.Count)
        $tree = @(Get-Process -Id $ids -ErrorAction SilentlyContinue)
        if (!$tree.Count) {continue}
        [pscustomobject]@{
            phase=$phase
            ms=$clock.ElapsedMilliseconds
            ids=($ids -join '-')
            privateBytes=($tree | Measure-Object PrivateMemorySize64 -Sum).Sum
            cpuSeconds=($tree | Measure-Object CPU -Sum).Sum
        } | Export-Csv "$base.csv" -Append -NoTypeInformation
    }
    $p.WaitForExit()
    Get-Content "$base.jsonl"
    Get-Content "$base.log" -Tail 10
    if ($p.ExitCode -ne 0 -or @(Get-Content "$base.jsonl" | Where-Object { $_ -match '^\{' }).Count -ne 11) { $errorsSeen += $engine }
}
if ($errorsSeen.Count) {throw "Incomplete probes $errorsSeen"}
