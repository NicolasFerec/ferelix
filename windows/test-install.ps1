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
    if ((Start-Process $exe -Wait -PassThru -ArgumentList 'drain').ExitCode) { throw 'Cannot drain' }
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
