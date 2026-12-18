using System.Diagnostics;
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
        if (Lan) Require("netsh", "advfirewall", "firewall", "add", "rule", "name=Ferelix HTTP",
            "dir=in", "action=allow", "protocol=TCP", "localport=" + Port, "profile=private", "remoteip=LocalSubnet",
            "program=" + Path.GetFullPath(Path.Combine(Path.GetDirectoryName(exe)!, "../python/python.exe")));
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
        Require("schtasks", "/Create", "/TN", TaskName, "/SC", "MINUTE", "/MO", "5",
            "/TR", $"\"{exe}\" update", "/RU", "SYSTEM", "/F");
        Registry.SetValue(Key, "Active", exe);
        Registry.SetValue(@"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows\CurrentVersion\Run", Program.Name, $"\"{exe}\" login");
    }

    public static int Apply(int port, bool lan)
    {
        var old = Previous;
        bool existing = Exists;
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
            Registry.SetValue(Key, "Port", port);
            Registry.SetValue(Key, "Lan", lan ? 1 : 0);
            Configure(Current);
            Start();
            Activate(Current);
            return 0;
        } catch {
            Stop();
            Registry.SetValue(Key, "Port", previousPort);
            Registry.SetValue(Key, "Lan", previousLan ? 1 : 0);
            if (saved) Backup(old ?? Current, "restore");
            if (old != null) {
                Configure(old);
                Start();
                Activate(old);
            } else Remove();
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
        using var key = Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion\Run", true);
        key?.DeleteValue(Program.Name, false);
        Registry.LocalMachine.DeleteSubKeyTree(@"SOFTWARE\Ferelix", false);
    }
}
