// Compiled for the Windows 11 inbox .NET Framework. Run from Inno's protected
// temporary directory before the chosen path contains any executable code.
using System;
using System.IO;
using System.Linq;
using System.Security.AccessControl;
using System.Security.Principal;
using Microsoft.Win32;

static class Prepare
{
    static readonly SecurityIdentifier Admins = new SecurityIdentifier(WellKnownSidType.BuiltinAdministratorsSid, null);
    static readonly SecurityIdentifier SystemSid = new SecurityIdentifier(WellKnownSidType.LocalSystemSid, null);
    // NT SERVICE\TrustedInstaller and NT SERVICE\Ferelix. Names do not resolve after removal.
    const string TrustedInstaller = "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464";
    const string Service = "S-1-5-80-3188422098-73991056-1832637192-1442366597-289676231";

    static bool Trusted(IdentityReference sid)
    {
        return sid.Equals(Admins) || sid.Equals(SystemSid) || sid.Value == TrustedInstaller;
    }

    static void Check(DirectoryInfo dir, bool leaf, bool data)
    {
        var acl = dir.GetAccessControl();
        if ((dir.Attributes & FileAttributes.ReparsePoint) != 0 ||
            !Trusted(acl.GetOwner(typeof(SecurityIdentifier))))
            throw new UnauthorizedAccessException(dir.FullName);
        var mask = FileSystemRights.Delete | FileSystemRights.DeleteSubdirectoriesAndFiles |
            FileSystemRights.ChangePermissions | FileSystemRights.TakeOwnership;
        if (leaf) mask |= FileSystemRights.Write;
        foreach (FileSystemAccessRule rule in acl.GetAccessRules(true, true, typeof(SecurityIdentifier))) {
            if (rule.AccessControlType != AccessControlType.Allow ||
                (rule.PropagationFlags & PropagationFlags.InheritOnly) != 0 ||
                (rule.FileSystemRights & mask) == 0 || Trusted(rule.IdentityReference)) continue;
            if (data && leaf && rule.IdentityReference.Value == Service) continue;
            throw new UnauthorizedAccessException(dir.FullName + " writable by " + rule.IdentityReference);
        }
    }

    static void Protect(string path, bool data)
    {
        var target = new DirectoryInfo(path);
        if (target.Parent == null || !target.Parent.Exists || target.FullName.StartsWith(@"\\"))
            throw new ArgumentException(path);
        for (var dir = target.Parent; dir != null; dir = dir.Parent) Check(dir, false, false);
        if (!target.Exists) {
            var acl = new DirectorySecurity();
            acl.SetAccessRuleProtection(true, false);
            acl.SetOwner(Admins);
            var flags = InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit;
            foreach (var sid in new[] { Admins, SystemSid })
                acl.AddAccessRule(new FileSystemAccessRule(sid, FileSystemRights.FullControl,
                    flags, PropagationFlags.None, AccessControlType.Allow));
            if (!data) acl.AddAccessRule(new FileSystemAccessRule(
                new SecurityIdentifier(WellKnownSidType.AuthenticatedUserSid, null),
                FileSystemRights.ReadAndExecute, flags, PropagationFlags.None, AccessControlType.Allow));
            Directory.CreateDirectory(path, acl);
            target.Refresh();
        }
        Check(target, true, data);
        if (!data && target.EnumerateFileSystemInfos().Any()) {
            var active = Registry.GetValue(@"HKEY_LOCAL_MACHINE\SOFTWARE\Ferelix", "Active", null) as string;
            if (active == null || !active.StartsWith(target.FullName + @"\versions\", StringComparison.OrdinalIgnoreCase))
                throw new IOException("Choose an empty directory");
        }
    }

    static int Main(string[] args)
    {
        try {
            Protect(args[0], false);
            Protect(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData), "Ferelix"), true);
            return 0;
        } catch (Exception ex) {
            Console.Error.WriteLine(ex.Message);
            return 1;
        }
    }
}
