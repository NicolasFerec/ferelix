$ErrorActionPreference = 'Stop'
$root = "$env:ProgramFiles\Ferelix Test"
$arch = [Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString().ToLowerInvariant()
$version = (Get-Content "$PSScriptRoot\dist\build.json" | ConvertFrom-Json).version
$setup = "$PSScriptRoot\output\Ferelix-Server-$version-win-$arch.exe"
$manifest = "$PSScriptRoot\output\windows-$arch.json"
foreach ($path in @($setup, "$setup.sha256", $manifest, "$manifest.sig")) {
    if (!(Test-Path -LiteralPath $path -PathType Leaf)) { throw "Missing $arch asset: $path" }
}
try {
    if ($env:MIGRATE_ALPHA5 -eq 'true') {
        $legacy = "$env:RUNNER_TEMP\Ferelix-Server-0.1.0-alpha.5-win-$arch.exe"
        $digests = @{
            x64 = '8738b2bc5e63d5d72eecc1e906024a21ee9607f5794a654d6758ebd3933e9af8'
            arm64 = '8625aa3c8ca62fd62dfde2afca66f4d11d44487437530605d4cc65ebc184ea6c'
        }
        if ((Get-FileHash $legacy -Algorithm SHA256).Hash -ne $digests[$arch]) { throw 'Unexpected alpha 5 installer' }
        $old = Start-Process $legacy -Wait -PassThru -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR=`"$root`" /LOG=`"$env:TEMP\legacy.log`""
        if ($old.ExitCode -or (Get-Service Ferelix).Status -ne 'Running') { throw 'Alpha 5 installation failed' }
        Disable-ScheduledTask 'Ferelix Updates' | Out-Null
        Write-Host "Migrating the published alpha 5 service on $arch"
    }
    $install = Start-Process $setup -Wait -PassThru -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR=`"$root`" /LOG=`"$env:TEMP\install.log`""
    if ($install.ExitCode) { throw "Install failed: $($install.ExitCode)" }
    $discovery = Get-NetFirewallRule -DisplayName 'Ferelix Discovery'
    $filter = $discovery | Get-NetFirewallPortFilter
    $scope = $discovery | Get-NetFirewallAddressFilter
    if (@($discovery).Count -ne 1 -or $discovery.Profile -ne 'Private' -or
        $discovery.Direction -ne 'Inbound' -or $discovery.Action -ne 'Allow' -or
        $filter.Protocol -ne 'UDP' -or ($filter.LocalPort -join ',') -ne '45821' -or
        ($scope.RemoteAddress -join ',') -ne 'LocalSubnet') { throw 'Incorrect LAN discovery rule' }
    $shortcut = Join-Path ([Environment]::GetFolderPath('CommonPrograms')) 'Ferelix Server.lnk'
    if (!(Test-Path -LiteralPath $shortcut -PathType Leaf)) { throw "Missing Start menu shortcut: $shortcut" }
    if ((Get-Service Ferelix).Status -ne 'Running') { throw 'Service not running' }
    if ((Invoke-RestMethod http://127.0.0.1:8659/health).status -ne 'ok') { throw 'Unhealthy' }
    $api = 'http://127.0.0.1:8659/api/v1'
    $service = Get-CimInstance Win32_Service -Filter "Name='Ferelix'"
    if ($service.StartMode -ne 'Auto' -or $service.StartName -ne 'NT SERVICE\Ferelix') { throw 'Wrong service identity or startup' }
    if ((Get-ScheduledTask -TaskName 'Ferelix Updates').Principal.UserId -notmatch 'SYSTEM|S-1-5-18') { throw 'Missing update task' }
    $blocked = Invoke-WebRequest "$api/setup/status" -Headers @{Host='remote.invalid'} -SkipHttpErrorCheck
    if ($blocked.StatusCode -ne 503) { throw 'Setup allowed from an external host' }
    $body = @{ username = 'test'; password = [guid]::NewGuid().ToString() } | ConvertTo-Json
    $login = Invoke-RestMethod "$api/setup/admin" -Method Post -ContentType application/json -Body $body
    $auth = @{Authorization = "Bearer $($login.access_token)"}
    $startup = "$api/dashboard/startup"
    if ((Invoke-RestMethod $startup -Headers $auth).enabled -ne $true) { throw 'Startup unavailable' }
    Invoke-RestMethod $startup -Headers $auth -Method Put -ContentType application/json -Body '{"enabled":false}'
    $manual = Get-CimInstance Win32_Service -Filter "Name='Ferelix'"
    if ($manual.StartMode -ne 'Manual' -or $manual.ProcessId -ne $service.ProcessId) { throw 'Startup change interrupted service' }
    # Exercise the setup wizard against the installed service and its real storage paths.
    $remote = Invoke-RestMethod "$api/remote" -Headers $auth
    if ($remote.config.enabled -or $remote.config.automatic -or $remote.status.state -ne 'disabled') {
        throw 'Private network setup must not enable Internet access'
    }
    $drives = Invoke-RestMethod "$api/dashboard/browse?path=/" -Headers $auth
    if ($drives.path -notcontains [System.IO.Path]::GetPathRoot($env:ProgramData)) { throw 'Missing local drive' }
    $volumes = Invoke-RestMethod "$api/dashboard/storage/measure" -Headers $auth -Method Post
    foreach ($role in 'database', 'metadata', 'thumbnails', 'transcode') {
        $path = "$env:ProgramData\Ferelix\$role"
        if (!($volumes | Where-Object { $_.locations.$role -eq $path -and $_.total -gt 0 })) {
            throw "Storage diagnostic did not find $path"
        }
    }
    $windows = Invoke-RestMethod "$api/dashboard/windows" -Headers $auth
    if (!$windows.automatic -or !$windows.local_access) { throw 'Windows administration unavailable' }
    Invoke-RestMethod "$api/dashboard/windows" -Headers $auth -Method Put -ContentType application/json -Body '{"automatic":false}'
    $exe = (Get-ItemProperty HKLM:\SOFTWARE\Ferelix).Active
    $installed = Split-Path (Split-Path $exe)
    if ($exe -ne "$root\versions\$version\python\pythonw.exe" -or (Test-Path "$installed\host")) { throw 'Unexpected host' }
    if ($service.PathName -notlike '*pythonw.exe*ferelix_host service') { throw 'Wrong service command' }
    if ((Get-ScheduledTask -TaskName 'Ferelix Updates').Actions.Arguments -notlike '*ferelix_host update') { throw 'Wrong updater' }
    if ($env:MIGRATE_ALPHA5 -eq 'true' -and !(Test-Path "$env:ProgramData\Ferelix\backups\pre-update.db")) {
        throw 'Migration did not back up the previous database'
    }
    if ($env:MIGRATE_ALPHA5 -eq 'true') {
        # Simulate the old tray holding its per-session mutex during handover.
        $mutex = [Threading.Mutex]::new($true, 'Local\Ferelix.Tray')
        try {
            $legacyTray = Start-Process $exe -ArgumentList 'relaunch' -PassThru
            if (!$legacyTray.WaitForExit(5000) -or $legacyTray.ExitCode) { throw 'Legacy tray handover failed' }
            $child = Get-CimInstance Win32_Process -Filter "ParentProcessId=$($legacyTray.Id) AND Name='pythonw.exe'"
            if ($child.ExecutablePath -ne $exe -or $child.CommandLine -notlike '*-I -B -m ferelix_host relaunch') {
                throw 'Missing replacement tray'
            }
            Wait-Process -Id $child.ProcessId -Timeout 10
            Write-Host "Legacy tray handover passed on $arch"
        } finally {
            $mutex.ReleaseMutex()
            $mutex.Dispose()
        }
    }
    Write-Host "Installed $arch Python host. Installer size: $((Get-Item $setup).Length) bytes"
    & "$installed\python\python.exe" -I -B "$PSScriptRoot\verify_host.py" "$installed" "$PSScriptRoot\output"
    if ($LASTEXITCODE) { throw 'Installed update key rejected release manifest' }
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
    if ((Start-Process $exe -Wait -PassThru -ArgumentList '-I -B -m ferelix_host stop-idle').ExitCode -ne 2) { throw 'Playback interrupted' }
    Invoke-RestMethod "$api/playback-sessions/$($play.id)" -Method Delete -Headers $auth
    if ((Start-Process $exe -Wait -PassThru -ArgumentList '-I -B -m ferelix_host drain').ExitCode) { throw 'Cannot drain' }
    if ((Start-Process $exe -Wait -PassThru -ArgumentList '-I -B -m ferelix_host cancel').ExitCode) { throw 'Cannot cancel drain' }
    # Build a second test installer outside the release assets directory.
    $nextVersion = '999.0.0'
    $candidate = "$root\versions\$nextVersion\python\pythonw.exe"
    $build = Get-Content "$PSScriptRoot\dist\build.json" | ConvertFrom-Json
    Set-Content "$PSScriptRoot\dist\server\app\static\incremental-test.txt" 'Updated web client'
    $build.version = $nextVersion
    $build | ConvertTo-Json | Set-Content "$PSScriptRoot\dist\build.json" -Encoding utf8NoBOM
    & "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" /Q "/DVersion=$nextVersion" "/DArch=$($build.arch)" "/O$env:RUNNER_TEMP" "$PSScriptRoot\setup.iss"
    if ($LASTEXITCODE) { throw 'Upgrade build failed' }
    $upgrade = "$env:RUNNER_TEMP\Ferelix-Server-$nextVersion-win-$($build.arch).exe"
    $recipe = "$env:RUNNER_TEMP\recipe.json"
    uv run --no-project --python 3.15.3 "$PSScriptRoot\parts.py" $upgrade | Set-Content $recipe -Encoding utf8NoBOM
    if ($LASTEXITCODE) { throw 'Upgrade split failed' }
    & "$installed\python\python.exe" -I -B "$PSScriptRoot\verify_host.py" "$root\updates\base.bin" $upgrade $recipe
    if ($LASTEXITCODE) { throw 'Signed incremental update failed' }
    if ((Get-ItemProperty HKLM:\SOFTWARE\Ferelix).Active -ne $candidate) { throw 'Wrong version' }
    if (!(Test-Path "$root\versions\$nextVersion\preview")) { throw 'Preview subscription lost on stable update' }
    $preferences = Invoke-RestMethod "$api/dashboard/windows" -Headers $auth
    if ((Invoke-RestMethod $startup -Headers $auth).enabled -ne $false) { throw 'Startup preference lost during upgrade' }
    Invoke-RestMethod $startup -Headers $auth -Method Put -ContentType application/json -Body '{"enabled":true}'
    if ((Get-CimInstance Win32_Service -Filter "Name='Ferelix'").StartMode -ne 'Auto') { throw 'Startup not restored' }
    if ($preferences.automatic -ne $false) { throw 'Preference lost' }
    if (!(Test-Path "$env:ProgramData\Ferelix\backups\pre-update.db")) { throw 'Missing backup' }
    # Force startup failure after a real schema backup.
    $launcher = Join-Path (Split-Path (Split-Path $exe)) 'server\launch.py'
    # Use a broken module instead of a slow startup timeout.
    Set-Content $launcher "raise SystemExit(1)"
    if (!(Start-Process $exe -Wait -PassThru -ArgumentList '-I -B -m ferelix_host apply 8659 1').ExitCode) { throw 'Invalid build accepted' }
    if ((Get-ItemProperty HKLM:\SOFTWARE\Ferelix).Active -ne $candidate) { throw 'Rollback failed' }
    if ((Invoke-RestMethod "$api/dashboard/windows" -Headers $auth).version -ne $build.version) { throw 'Wrong restored version' }
    Stop-Service Ferelix
    # The failed build must not leave a delayed SCM restart racing the rollback.
    Start-Sleep 12
    if ((Get-Service Ferelix).Status -ne 'Stopped') { throw 'Unexpected restart after rollback' }
    Start-Service Ferelix
    $health = $null
    for ($i=0; $i -lt 30; $i++) {
        Start-Sleep 1
        try { $health = Invoke-RestMethod http://127.0.0.1:8659/health -TimeoutSec 2 } catch { continue }
        if ($health.status -eq 'ok') { break }
    }
    if ($health.status -ne 'ok') { throw 'Restored service did not restart' }
    $remove = Start-Process "$root\unins000.exe" -Wait -PassThru -ArgumentList '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART'
    if ($remove.ExitCode -or (Get-Service Ferelix -ErrorAction SilentlyContinue)) { throw 'Uninstall failed' }
    if (Get-NetFirewallRule -DisplayName 'Ferelix Discovery' -ErrorAction SilentlyContinue) { throw 'Discovery rule left behind' }
    if (!(Test-Path "$env:ProgramData\Ferelix\database\ferelix.db")) { throw 'Missing persistent data' }
} catch {
    Write-Host $_
    Get-Content "$root\host-error.log" -Tail 30 -ErrorAction SilentlyContinue
    sc.exe query Ferelix
    Get-WinEvent -FilterHashtable @{LogName="Application"; StartTime=(Get-Date).AddMinutes(-4)} -ErrorAction SilentlyContinue | Where-Object { $_.Message -match "Ferelix" } | Select-Object -First 2 -ExpandProperty Message
    Get-Content "$env:TEMP\upgrade.log" -Tail 10 -ErrorAction SilentlyContinue
    Get-Content "$env:TEMP\install.log" -Tail 10 -ErrorAction SilentlyContinue
    Get-Content "$env:ProgramData\Ferelix\logs\service.log" -Tail 25 -ErrorAction SilentlyContinue
    throw
}
