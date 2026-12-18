using System.Diagnostics;
using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Principal;
using System.ServiceProcess;
using System.Text.Json;
using Microsoft.Win32;

namespace Ferelix;

internal static class Program
{
    internal const string Name = "Ferelix";
    internal const string Key = @"HKEY_LOCAL_MACHINE\SOFTWARE\Ferelix";
    internal static readonly string Data = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData), Name);
    internal static readonly string Bundle = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, ".."));
    internal static int Port => Registry.GetValue(Key, "Port", null) as int? ?? 8659;
    internal static bool Lan => Registry.GetValue(Key, "Lan", null) as int? == 1;
    internal static string Url => $"http://127.0.0.1:{Port}";
    internal static readonly bool French = System.Globalization.CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "fr";
    internal static string T(string fr, string en) => French ? fr : en;

    internal static void Log(string text)
    {
        try {
            Directory.CreateDirectory(Path.Combine(Data,"logs"));
            var path = Path.Combine(Data, "logs", "service.log");
            if (new FileInfo(path) is { Exists: true, Length: > 4_000_000 })
                File.Move(path, path + ".old", true);
            File.AppendAllText(path, $"{DateTime.UtcNow:O} {text}\n");
        } catch (IOException) { }
    }

    [STAThread]
    static int Main(string[] args)
    {
        try {
            switch (args.FirstOrDefault()) {
                case "apply": return Install.Apply(int.Parse(args[1]), args[2] == "1");
                case "uninstall": Install.Remove(); break;
                case "service": ServiceBase.Run(new Host()); break;
                case "update": return Updates.Check();
                case "backup": case "restore":
                    using (var child = Process.Start(Python(args[0]))!) {
                        child.WaitForExit();
                        return child.ExitCode;
                    }
                case "stop-idle":
                    if (Request("drain") != "idle") return 2;
                    args[0] = "stop";
                    goto case "stop";
                case "start": case "stop":
                    using (var svc = new ServiceController(Name)) {
                        if (args[0] == "start" && svc.Status == ServiceControllerStatus.Stopped) svc.Start();
                        if (args[0] == "stop" && svc.Status == ServiceControllerStatus.Running) svc.Stop();
                        svc.WaitForStatus(args[0] == "start" ? ServiceControllerStatus.Running : ServiceControllerStatus.Stopped, TimeSpan.FromSeconds(60));
                    }
                    break;
                case "drain": return Request("drain") == "idle" ? 0 : 1;
                case "cancel": Request("cancel"); break;
                default:
                    ApplicationConfiguration.Initialize();
                    using (var instance = new Mutex(true, @"Local\Ferelix.Tray", out bool first)) {
                        if (!first && args.FirstOrDefault() == "relaunch") {
                            try { first = instance.WaitOne(5000); }
                            catch (AbandonedMutexException) { first = true; }
                        }
                        if (!first) { if (args.FirstOrDefault() != "login") Tray.Open().GetAwaiter().GetResult(); break; }
                        using var tray = new Tray(args.Length == 0);
                        Application.Run(tray);
                    }
                    break;
            }
            return 0;
        } catch (Exception ex) {
            if (args.Length == 0) MessageBox.Show(ex.Message, Name);
            else { try { Log(ex.ToString()); } catch { } }
            return 1;
        }
    }

    internal static ProcessStartInfo Python(string? command = null)
    {
        var info = new ProcessStartInfo(Path.Combine(Bundle, "python", "python.exe")) {
            WorkingDirectory = Path.Combine(Bundle, "server"), UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = command == null, RedirectStandardError = command == null
        };
        foreach (var arg in new[] { Path.Combine(Bundle, "server", "launch.py"), Data, Port.ToString(), Lan ? "lan" : "local" })
            info.ArgumentList.Add(arg);
        if (command != null) info.ArgumentList.Add(command);
        return info;
    }

    internal static string Request(string command)
    {
        using var pipe = new NamedPipeClientStream(".", Name + ".status", PipeDirection.InOut, PipeOptions.Asynchronous, TokenImpersonationLevel.Identification);
        pipe.Connect(2000);
        pipe.WriteByte(command switch { "drain" => 1, "cancel" => 2, _ => 0 });
        using var reader = new StreamReader(pipe);
        return reader.ReadLineAsync().WaitAsync(TimeSpan.FromSeconds(8)).GetAwaiter().GetResult() ?? "";
    }
}

sealed class Host : ServiceBase
{
    readonly CancellationTokenSource done = new();
    readonly Process child = new() { StartInfo = Program.Python() };
    volatile int count = -1;
    volatile bool drained;
    long report;
    long acknowledged;
    long serial;

    public Host() { ServiceName = Program.Name; CanShutdown = true; }

    protected override void OnStart(string[] args)
    {
        Job.Bind();
        child.OutputDataReceived += (_, e) => {
            if (e.Data?.Split(' ') is ["FERELIX", var sessions, var state, var acknowledgement] &&
                int.TryParse(sessions, out int number) && long.TryParse(acknowledgement, out long id)) {
                count = number;
                drained = state == "1";
                Interlocked.Exchange(ref report, Environment.TickCount64);
                if (id > 0) Interlocked.Exchange(ref acknowledged, id);
            }
        };
        child.ErrorDataReceived += (_, e) => { if (e.Data != null) Program.Log(e.Data); };
        child.Start();
        child.BeginOutputReadLine();
        child.BeginErrorReadLine();
        Task.Run(async () => {
            await child.WaitForExitAsync();
            if (!done.IsCancellationRequested) Environment.Exit(1);
        });
        Task.Run(Listen);
    }

    async Task Listen()
    {
        var security = new PipeSecurity();
        security.AddAccessRule(new PipeAccessRule(new SecurityIdentifier(WellKnownSidType.NetworkSid, null), PipeAccessRights.FullControl, AccessControlType.Deny));
        security.AddAccessRule(new PipeAccessRule(WindowsIdentity.GetCurrent().User!, PipeAccessRights.FullControl, AccessControlType.Allow));
        security.AddAccessRule(new PipeAccessRule(new SecurityIdentifier(WellKnownSidType.AuthenticatedUserSid, null), PipeAccessRights.ReadWrite, AccessControlType.Allow));
        while (!done.IsCancellationRequested) {
            try {
                using var pipe = NamedPipeServerStreamAcl.Create(Program.Name + ".status", PipeDirection.InOut, 1, PipeTransmissionMode.Byte,
                    PipeOptions.Asynchronous | PipeOptions.FirstPipeInstance, 256, 256, security);
                await pipe.WaitForConnectionAsync(done.Token);
                var input = new byte[1];
                if (await pipe.ReadAsync(input, done.Token).AsTask().WaitAsync(TimeSpan.FromSeconds(2)) != 1) continue;
                if (input[0] != 0) {
                    bool allowed = false;
                    pipe.RunAsClient(() => allowed = new WindowsPrincipal(WindowsIdentity.GetCurrent()).IsInRole(WindowsBuiltInRole.Administrator));
                    if (!allowed) continue;
                    long id = ++serial;
                    child.StandardInput.WriteLine((input[0] == 2 ? "cancel " : "drain ") + id);
                    for (int i = 0; i < 50 && Interlocked.Read(ref acknowledged) != id; i++) await Task.Delay(100);
                    if (Interlocked.Read(ref acknowledged) != id) {
                        child.StandardInput.WriteLine("cancel 0");
                        continue;
                    }
                }
                string result = drained ? "idle" :
                    (Environment.TickCount64 - Interlocked.Read(ref report) > 10000 ? "-1" : count.ToString());
                await pipe.WriteAsync(System.Text.Encoding.ASCII.GetBytes(result + "\n"), done.Token);
                await pipe.ReadAsync(input, done.Token).AsTask().WaitAsync(TimeSpan.FromSeconds(2));
            } catch (OperationCanceledException) { return; }
              catch (Exception ex) { Program.Log(ex.Message); await Task.Delay(200); }
        }
    }

    protected override void OnShutdown() => OnStop();
    protected override void OnStop()
    {
        done.Cancel();
        RequestAdditionalTime(30000);
        if (child.HasExited) return;
        try { child.StandardInput.WriteLine("stop"); } catch (IOException) { }
        if (!child.WaitForExit(25000)) child.Kill(true);
    }
}

// One lifetime for the service, Python and every FFmpeg descendant, including crashes.
internal static partial class Job
{
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern IntPtr CreateJobObject(IntPtr attributes, string? name);
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool SetInformationJobObject(IntPtr job, int type, byte[] info, int size);
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
    internal static void Bind()
    {
        var job = CreateJobObject(IntPtr.Zero, null);
        // JOBOBJECT_EXTENDED_LIMIT_INFORMATION, x64, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        var info = new byte[144];
        BitConverter.GetBytes(0x2000).CopyTo(info, 16);
        if (job == IntPtr.Zero || !SetInformationJobObject(job, 9, info, info.Length)
            || !AssignProcessToJobObject(job, Process.GetCurrentProcess().Handle))
            throw new System.ComponentModel.Win32Exception();
    }
}
