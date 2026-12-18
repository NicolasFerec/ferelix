# Runs before any privileged executable is written to the selected directory.
param([Parameter(Mandatory)][string]$Destination)
$ErrorActionPreference = 'Stop'
$admins = 'S-1-5-32-544'
$system = 'S-1-5-18'
$trusted = @($admins, $system, 'S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464')
function Protect-Directory([string]$Path, [bool]$Public) {
    $target = [IO.DirectoryInfo]::new($Path)
    if (!$target.Parent -or $target.FullName.StartsWith('\\')) { throw 'A local subdirectory is required' }
    $rights = [Security.AccessControl.FileSystemRights]
    for ($dir = $target; $dir; $dir = $dir.Parent) {
        if (!$dir.Exists) { continue }
        if ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Junctions are not supported' }
        $acl = Get-Acl -LiteralPath $dir.FullName
        if ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -notin $trusted) {
            throw "Untrusted directory owner: $dir"
        }
        $mask = $rights::Delete -bor $rights::ChangePermissions -bor $rights::TakeOwnership -bor $rights::DeleteSubdirectoriesAndFiles
        if ($dir.FullName -eq $target.FullName) { $mask = $mask -bor $rights::Write }
        foreach ($rule in $acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])) {
            if ($rule.AccessControlType -eq 'Allow' -and !($rule.PropagationFlags -band [Security.AccessControl.PropagationFlags]::InheritOnly) -and
                ($rule.FileSystemRights -band $mask) -and $rule.IdentityReference.Value -notin $trusted) {
                if (!$Public -and $rule.IdentityReference.Value -eq 'S-1-5-80-3188422098-73991056-1832637192-1442366597-289676231') { continue }
                throw "Writable directory: $dir"
            }
        }
    }
    if ($target.Exists) {
        if ($Public -and (Get-ChildItem -LiteralPath $Path -Force) -and
            !(Test-Path -LiteralPath "$Path\unins000.exe")) { throw 'Choose an empty directory' }
        return
    }
    if (!$target.Parent.Exists) { throw 'Choose an existing parent directory' }
    $acl = New-Object Security.AccessControl.DirectorySecurity
    $acl.SetAccessRuleProtection($true,$false)
    $acl.SetOwner([Security.Principal.SecurityIdentifier]::new($admins))
    foreach ($sid in @($admins,$system)) {
        $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
            [Security.Principal.SecurityIdentifier]::new($sid),'FullControl','ContainerInherit,ObjectInherit','None','Allow'))
    }
    if ($Public) {
        $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
            [Security.Principal.SecurityIdentifier]::new('S-1-5-11'),'ReadAndExecute','ContainerInherit,ObjectInherit','None','Allow'))
    }
    [IO.Directory]::CreateDirectory($Path,$acl) | Out-Null
}
Protect-Directory $Destination $true
Protect-Directory "$env:ProgramData\Ferelix" $false
