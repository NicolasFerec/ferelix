using System.Diagnostics;
using System.Text.Json;
using System.Net;
using System.Net.Sockets;
using System.ServiceProcess;
using Microsoft.Win32;
using static Ferelix.Program;

namespace Ferelix;

internal static class Install
{
    static readonly string Root = Directory.GetParent(Bundle)!.Parent!.FullName;
    static readonly string Current = Application.ExecutablePath;
    const string TaskName = "Ferelix Updates";
    static bool Exists => ServiceController.GetServices().Any(s => s.ServiceName == Program.Name);
    static string? Previous => Registry.GetValue(Key, "Active", null) as string;

    static int Run(string name, params string[] args)
    {
        var info = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, name + ".exe")) {
            UseShellExecute = false, CreateNoWindow = true
        };
        foreach (var arg in args) info.ArgumentList.Add(arg);
        using var proc = Process.Start(info)!;
        proc.WaitForExit();
        return proc.ExitCode;
    }

    static void Require(string name, params string[] args)
    {
        int result = Run(name, args);
        if (result != 0) throw new InvalidOperationException($"{name} exited with {result}");
    }

    static void Stop()
    {
        using var svc = new ServiceController(Program.Name);
        if (svc.Status == ServiceControllerStatus.Running) svc.Stop();
        svc.WaitForStatus(ServiceControllerStatus.Stopped, TimeSpan.FromSeconds(60));
    }

    static void Configure(string exe)
    {
        Require("sc", "config", Program.Name, "binPath=", $"\"{exe}\" service", "start=", "auto");
        Run("netsh", "advfirewall", "firewall", "delete", "rule", "name=Ferelix HTTP");
        Run("netsh", "advfirewall", "firewall", "delete", "rule", "name=Ferelix mDNS");
        if (!Lan) return;
        var python = Path.GetFullPath(Path.Combine(Path.GetDirectoryName(exe)!, "../python/python.exe"));
        Require("netsh", "advfirewall", "firewall", "add", "rule", "name=Ferelix mDNS",
            "dir=in", "action=allow", "protocol=UDP", "localport=5353", "profile=private", "remoteip=LocalSubnet",
            "program=" + python);
        Require("netsh", "advfirewall", "firewall", "add", "rule", "name=Ferelix HTTP",
            "dir=in", "action=allow", "protocol=TCP", "localport=" + Port, "profile=private", "remoteip=LocalSubnet",
            "program=" + python);
    }

    static void Start()
    {
        using var svc = new ServiceController(Program.Name);
        svc.Start();
        svc.WaitForStatus(ServiceControllerStatus.Running, TimeSpan.FromSeconds(30));
        for (int i = 0; i < 45; i++) {
            svc.Refresh();
            if (svc.Status == ServiceControllerStatus.Stopped) break;
            try {
                if (int.TryParse(Request("status"), out var n) && n >= 0) return;
            } catch (Exception ex) when (ex is IOException or System.TimeoutException) { }
            Thread.Sleep(1000);
        }
        throw new InvalidOperationException("Server startup failed");
    }

    static void Backup(string exe, string action)
    {
        using var child = Process.Start(new ProcessStartInfo(exe, action) { UseShellExecute = false })!;
        child.WaitForExit();
        if (child.ExitCode != 0) throw new InvalidOperationException(action + " failed");
    }

    static void Activate(string exe)
    {
        Require("schtasks", "/Create", "/TN", TaskName, "/SC", "MINUTE", "/MO", "1",
            "/TR", $"\"{exe}\" update", "/RU", "SYSTEM", "/F");
        Registry.SetValue(Key, "Active", exe);
        Registry.SetValue(@"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows\CurrentVersion\Run", Program.Name, $"\"{exe}\" login");
    }

    record Rollback(string Exe, int Port, bool Lan, bool Backup);
    static string? Pending => Registry.GetValue(Key, "Rollback", null) as string;
    static FileStream Lock() => new(Path.Combine(Root, "install.lock"), FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
    static void Commit() => Registry.SetValue(Key, "Rollback", "");

    // The existing scheduled task survives an interrupted upgrade. Recover
    // under the same exclusive lock even when the new service cannot start.
    public static bool Recover()
    {
        if (string.IsNullOrEmpty(Pending)) return false;
        using var guard = Lock();
        if (string.IsNullOrEmpty(Pending)) return false;
        Restore(JsonSerializer.Deserialize<Rollback>(Pending)!);
        return true;
    }

    static void Restore(Rollback old)
    {
        Stop();
        Registry.SetValue(Key, "Port", old.Port);
        Registry.SetValue(Key, "Lan", old.Lan ? 1 : 0);
        if (old.Backup) Backup(old.Exe, "restore");
        Configure(old.Exe);
        Start();
        Activate(old.Exe);
        Commit();
    }

    public static int Apply(int port, bool lan)
    {
        if (port < 1024 || port > 65535) return 1;
        using var guard = Lock();
        if (!string.IsNullOrEmpty(Pending)) throw new InvalidOperationException("Recovery pending");
        var old = Previous;
        bool existing = Exists;
        if (existing && old == null) throw new InvalidOperationException("Service name in use");
        if (!existing) {
            var listener = new TcpListener(IPAddress.Any, port);
            listener.Start();
            listener.Stop();
            Require("sc", "create", Program.Name, "binPath=", $"\"{Current}\" service", "start=", "demand",
                "obj=", @"NT SERVICE\Ferelix", "DisplayName=", "Ferelix Server");
            Require("sc", "sidtype", Program.Name, "unrestricted");
            Require("sc", "failure", Program.Name, "reset=", "86400", "actions=", "restart/10000/restart/60000");
        } else {
            using var svc = new ServiceController(Program.Name);
            if (svc.Status == ServiceControllerStatus.Running && Request("drain") != "idle") return 2;
            Stop();
        }
        bool saved = false;
        int previousPort = Port;
        bool previousLan = Lan;
        try {
            Directory.CreateDirectory(Data);
            Require("icacls", Data, "/inheritance:r", "/grant:r", "*S-1-5-18:(OI)(CI)F",
                "*S-1-5-32-544:(OI)(CI)F", @"NT SERVICE\Ferelix:(OI)(CI)M");
            Directory.CreateDirectory(Path.Combine(Data,"logs"));
            if (File.Exists(Path.Combine(Data, "database", "ferelix.db"))) {
                Backup(old ?? Current, "backup");
                saved = true;
            }
            if (old != null)
                Registry.SetValue(Key, "Rollback", JsonSerializer.Serialize(new Rollback(old, previousPort, previousLan, saved)));
            Registry.SetValue(Key, "Port", port);
            Registry.SetValue(Key, "Lan", lan ? 1 : 0);
            Configure(Current);
            Start();
            Activate(Current);
            Commit();
            return 0;
        } catch {
            if (old != null) Restore(new Rollback(old, previousPort, previousLan, saved));
            else {
                Remove();
                if (saved) Backup(Current, "restore");
            }
            throw;
        }
    }

    public static void Remove()
    {
        if (Exists) {
            Stop();
            Require("sc", "delete", Program.Name);
        }
        Run("schtasks", "/Delete", "/TN", TaskName, "/F");
        Run("netsh", "advfirewall", "firewall", "delete", "rule", "name=Ferelix HTTP");
        Run("netsh", "advfirewall", "firewall", "delete", "rule", "name=Ferelix mDNS");
        using var key = Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion\Run", true);
        key?.DeleteValue(Program.Name, false);
        Registry.LocalMachine.DeleteSubKeyTree(@"SOFTWARE\Ferelix", false);
    }
}
