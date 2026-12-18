$ErrorActionPreference = 'Stop'
$root = "$env:ProgramFiles\Ferelix Test"
$setup = (Get-ChildItem "$PSScriptRoot\output\*.exe")[0].FullName
try {
    $install = Start-Process $setup -Wait -PassThru -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR=`"$root`" /LOG=`"$env:TEMP\install.log`""
    if ($install.ExitCode) { throw "Install failed: $($install.ExitCode)" }
    if ((Get-Service Ferelix).Status -ne 'Running') { throw 'Service not running' }
    if ((Invoke-RestMethod http://127.0.0.1:8659/health).status -ne 'ok') { throw 'Unhealthy' }
    $api = 'http://127.0.0.1:8659/api/v1'
    $body = @{ username = 'test'; password = [guid]::NewGuid().ToString() } | ConvertTo-Json
    $login = Invoke-RestMethod "$api/setup/admin" -Method Post -ContentType application/json -Body $body
    $auth = @{Authorization = "Bearer $($login.access_token)"}
    $windows = Invoke-RestMethod "$api/dashboard/windows" -Headers $auth
    if (!$windows.automatic -or !$windows.local_access) { throw 'Windows administration unavailable' }
    Invoke-RestMethod "$api/dashboard/windows" -Headers $auth -Method Put -ContentType application/json -Body '{"automatic":false}'
    $exe = (Get-ItemProperty HKLM:\SOFTWARE\Ferelix).Active
    $movies = "$env:ProgramData\Ferelix\Films test"
    New-Item -ItemType Directory $movies | Out-Null
    Copy-Item "$env:RUNNER_TEMP\Ferelix données\test.mp4" "$movies\Cinéma (2024).mp4"
    $library = @{name='Films'; path=$movies} | ConvertTo-Json
    Invoke-RestMethod "$api/dashboard/libraries" -Headers $auth -Method Post -ContentType application/json -Body $library | Out-Null
    for ($i=0; $i -lt 45; $i++) {
        $items = Invoke-RestMethod "$api/dashboard/libraries" -Headers $auth
        if ($items[0].title_count -eq 1) { break }
        Start-Sleep 1
    }
    if ($items[0].title_count -ne 1) { throw 'No local title indexed' }
    $play = Invoke-RestMethod "$api/playback-sessions" -Headers $auth -Method Post -ContentType application/json -Body '{"media_file_id":1}'
    $range = Invoke-WebRequest "$api/stream/1?session_id=$($play.id)" -Headers @{Authorization=$auth.Authorization; Range='bytes=0-63'}
    if ($range.StatusCode -ne 206 -or $range.RawContentLength -ne 64) { throw 'Direct playback failed' }
    if ((Start-Process $exe -Wait -PassThru -ArgumentList 'stop-idle').ExitCode -ne 2) { throw 'Playback interrupted' }
    Invoke-RestMethod "$api/playback-sessions/$($play.id)" -Method Delete -Headers $auth
    if ((Start-Process $exe -Wait -PassThru -ArgumentList 'drain').ExitCode) { throw 'Cannot drain' }
    if ((Start-Process $exe -Wait -PassThru -ArgumentList 'cancel').ExitCode) { throw 'Cannot cancel drain' }
    $next = "$root\versions\0.0.0-beta.2"
    Copy-Item (Split-Path (Split-Path $exe)) $next -Recurse
    $candidate = "$next\host\Ferelix.exe"
    $build = Get-Content "$next\build.json" | ConvertFrom-Json
    $build.version = '0.0.0-beta.2'
    $build | ConvertTo-Json | Set-Content "$next\build.json" -Encoding utf8NoBOM
    if ((Start-Process $candidate -Wait -PassThru -ArgumentList 'apply 8659 1').ExitCode) { throw 'Upgrade failed' }
    if ((Get-ItemProperty HKLM:\SOFTWARE\Ferelix).Active -ne $candidate) { throw 'Wrong version' }
    if ((Invoke-RestMethod "$api/dashboard/windows" -Headers $auth).automatic) { throw 'Preference lost' }
    if (!(Test-Path "$env:ProgramData\Ferelix\backups\pre-update.db")) { throw 'Missing backup' }
    # Force startup failure after a real schema backup.
    $launcher = Join-Path (Split-Path (Split-Path $exe)) 'server\launch.py'
    # Use a broken module instead of a slow startup timeout.
    Set-Content $launcher "raise SystemExit(1)"
    if (!(Start-Process $exe -Wait -PassThru -ArgumentList 'apply 8659 1').ExitCode) { throw 'Invalid build accepted' }
    if ((Get-ItemProperty HKLM:\SOFTWARE\Ferelix).Active -ne $candidate) { throw 'Rollback failed' }
    if ((Invoke-RestMethod "$api/dashboard/windows" -Headers $auth).version -ne $build.version) { throw 'Wrong restored version' }
    Restart-Service Ferelix
    Start-Sleep 5
    $remove = Start-Process "$root\unins000.exe" -Wait -PassThru -ArgumentList '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART'
    if ($remove.ExitCode -or (Get-Service Ferelix -ErrorAction SilentlyContinue)) { throw 'Uninstall failed' }
    if (!(Test-Path "$env:ProgramData\Ferelix\database\ferelix.db")) { throw 'Missing persistent data' }
} catch {
    sc.exe query Ferelix
    Get-WinEvent -FilterHashtable @{LogName="Application"; StartTime=(Get-Date).AddMinutes(-4)} -ErrorAction SilentlyContinue | Where-Object { $_.Message -match "Ferelix" } | Select-Object -First 2 -ExpandProperty Message
    Get-Content "$env:TEMP\install.log" -Tail 10 -ErrorAction SilentlyContinue
    Get-Content "$env:ProgramData\Ferelix\logs\service.log" -Tail 25 -ErrorAction SilentlyContinue
    throw
}
