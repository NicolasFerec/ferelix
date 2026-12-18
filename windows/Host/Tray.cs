using System.Diagnostics;
using System.ServiceProcess;
using static Ferelix.Program;

namespace Ferelix;

sealed class Tray : ApplicationContext
{
    readonly NotifyIcon icon = new() {
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath),
        Text = "Ferelix", ContextMenuStrip = new ContextMenuStrip()
    };
    readonly System.Windows.Forms.Timer timer = new() { Interval = 5000 };
    bool busy;
    int stoppedTicks;

    static bool Running()
    {
        using var svc = new ServiceController(Program.Name);
        return svc.Status != ServiceControllerStatus.Stopped;
    }

    static async Task<bool> Elevated(string action)
    {
        try {
            using var child = Process.Start(new ProcessStartInfo(Application.ExecutablePath, action) {
                UseShellExecute = true, Verb = "runas"
            })!;
            await child.WaitForExitAsync();
            return child.ExitCode == 0;
        } catch (System.ComponentModel.Win32Exception) { return false; }
    }

    internal static async Task Open()
    {
        if (!Running() && !await Elevated("start")) return;
        using var http = new HttpClient { Timeout = TimeSpan.FromSeconds(2) };
        for (int i = 0; i < 60; i++) {
            try {
                using var result = await http.GetAsync(Url + "/health");
                if (result.IsSuccessStatusCode) {
                    Process.Start(new ProcessStartInfo(Url) { UseShellExecute = true });
                    return;
                }
            } catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException) { }
            await Task.Delay(1000);
        }
        MessageBox.Show(T("Serveur indisponible. Consultez les journaux.", "Server unavailable. Check the logs."), Program.Name);
    }

    public Tray(bool open)
    {
        icon.ContextMenuStrip!.Items.Add(T("Ouvrir Ferelix", "Open Ferelix"), null, async (_, _) => await Open());
        icon.ContextMenuStrip.Items.Add(new ToolStripSeparator());
        icon.ContextMenuStrip.Items.Add(T("Fermer Ferelix", "Close Ferelix"), null, async (_, _) => {
            int n = await Count();
            if (n != 0 && MessageBox.Show(n < 0 ?
                T("État des lectures inconnu. Arrêter le serveur ?", "Playback status unknown. Stop the server?") :
                T($"Interrompre les lectures en cours ({n}) et arrêter le serveur ?", $"Interrupt active streams ({n}) and stop the server?"),
                Program.Name, MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) return;
            if (await Elevated(n == 0 ? "stop-idle" : "stop")) ExitThread();
        });
        icon.DoubleClick += async (_, _) => await Open();
        icon.Visible = true;
        timer.Tick += async (_, _) => {
            if (busy) return;
            busy = true;
            try {
                if (Microsoft.Win32.Registry.GetValue(Key, "Rollback", null) is string {Length: > 0}) return;
                if (Microsoft.Win32.Registry.GetValue(Key, "Active", null) is string active &&
                    !active.Equals(Application.ExecutablePath, StringComparison.OrdinalIgnoreCase)) {
                    Process.Start(new ProcessStartInfo(active, "relaunch") { UseShellExecute = false });
                    ExitThread();
                    return;
                }
                if (!Running()) {
                    if (++stoppedTicks >= 12) ExitThread();
                    return;
                }
                stoppedTicks = 0;
                int n = await Count();
                if (icon.Visible) icon.Text = $"Ferelix {Path.GetFileName(Bundle)} · " +
                    (n < 0 ? T("Démarrage…", "Starting…") : T($"Lectures en cours : {n}", $"Active streams: {n}"));
            } catch (InvalidOperationException) { ExitThread(); }
            finally { busy = false; }
        };
        timer.Start();
        if (open) Application.Idle += InitialOpen;
    }

    async void InitialOpen(object? sender, EventArgs e)
    {
        Application.Idle -= InitialOpen;
        await Open();
    }

    static Task<int> Count() => Task.Run(() => {
        try { return int.TryParse(Request("status"), out var n) ? n : -1; }
        catch { return -1; }
    });

    protected override void ExitThreadCore()
    {
        timer.Dispose();
        icon.Visible = false;
        icon.Dispose();
        base.ExitThreadCore();
    }
}
