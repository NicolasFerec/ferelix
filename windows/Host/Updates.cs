using System.Diagnostics;
using System.Security.Cryptography;
using System.ServiceProcess;
using System.Text.Json;
using NuGet.Versioning;
using static Ferelix.Program;

namespace Ferelix;

internal static class Updates
{
    const string Repo = "NicolasFerec/ferelix-server";
    static readonly string Root = Path.GetFullPath(Path.Combine(Bundle, "..", ".."));
    static readonly string Cache = Path.Combine(Root, "updates");
    static readonly HttpClient Http = new() { Timeout = TimeSpan.FromMinutes(10) };
    static string Read(string path, string fallback) => File.Exists(path) ? File.ReadAllText(path).Trim() : fallback;
    static readonly string State = Path.Combine(Cache, "status.json");
    static void Save(object value)
    {
        File.WriteAllText(State + ".tmp", JsonSerializer.Serialize(value));
        File.Move(State + ".tmp", State, true);
    }

    // Only the privileged scheduled task writes to Cache. No URL, filename or
    // executable path is ever taken from the web server or its writable data.
    public static int Check()
    {
        if (Install.Recover()) return 0;
        using var svc = new ServiceController(Program.Name);
        if (svc.Status != ServiceControllerStatus.Running) return 0;
        using var build = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(Bundle, "build.json")));
        var settings = Path.Combine(Data, "config", "updates.json");
        using var options = JsonDocument.Parse(Read(settings, "{}"));
        var opts = options.RootElement;
        bool automatic = !opts.TryGetProperty("automatic", out var a) || a.GetBoolean();
        var channel = ReleaseChannel.Read(opts, build.RootElement);
        var request = opts.TryGetProperty("request", out var r) ? r.GetString() : "";
        Directory.CreateDirectory(Cache);
        using var previous = JsonDocument.Parse(Read(State, "{}"));
        var last = previous.RootElement;
        bool manual = !string.IsNullOrEmpty(request) && (!last.TryGetProperty("request", out var prior) || prior.GetString() != request);
        bool waiting = last.TryGetProperty("status", out var status) && status.GetString() == "waiting";
        bool install = (manual || waiting) && opts.TryGetProperty("install", out var flag) && flag.GetBoolean();
        if (!manual && !waiting && File.GetLastWriteTimeUtc(State) > DateTime.UtcNow.AddHours(-12)) return 0;
        var now = DateTime.UtcNow;
        try {
            Http.DefaultRequestHeaders.UserAgent.ParseAdd("Ferelix-Updater/1");
            NuGetVersion? best = null;
            bool rolling = channel.Name == "rolling";
            string tagName = "windows/rolling";
            string notes = "";
            for (int page = 1; !rolling && page <= 10; page++) {
                using var results = JsonDocument.Parse(Http.GetByteArrayAsync($"https://api.github.com/repos/{Repo}/releases?per_page=100&page={page}").Result);
                foreach (var release in results.RootElement.EnumerateArray()) {
                    var tag = release.GetProperty("tag_name").GetString()!;
                    if (release.GetProperty("draft").GetBoolean()) continue;
                    var version = channel.Match(tag, release.GetProperty("prerelease").GetBoolean());
                    if (version == null || (best != null && version <= best)) continue;
                    if (!release.GetProperty("assets").EnumerateArray().Any(asset => asset.GetProperty("name").GetString() == "windows-x64.json")) continue;
                    best = version;
                    tagName = tag;
                    notes = release.GetProperty("body").GetString() ?? "";
                }
                if (results.RootElement.GetArrayLength() < 100) break;
            }
            if (!rolling && best == null) { Save(new { status = "unpublished", request, checkedAt = now }); return 0; }
            void Current() => Save(new { status = "current", request, checkedAt = now });
            if (best == channel.Current) { Current(); return 0; }
            var prefix = $"https://github.com/{Repo}/releases/download/{Uri.EscapeDataString(tagName)}/";
            using var response = Http.GetAsync(prefix + "windows-x64.json").GetAwaiter().GetResult();
            if (rolling && response.StatusCode == System.Net.HttpStatusCode.NotFound) {
                Save(new { status = "unpublished", request, checkedAt = now });
                return 0;
            }
            var manifest = response.EnsureSuccessStatusCode().Content.ReadAsByteArrayAsync().Result;
            var signature = Http.GetByteArrayAsync(prefix + "windows-x64.json.sig").Result;
            using var rsa = RSA.Create();
            rsa.ImportFromPem(File.ReadAllText(Path.Combine(Bundle, "updates.pem")));
            if (!rsa.VerifyData(manifest, signature, HashAlgorithmName.SHA256, RSASignaturePadding.Pkcs1))
                throw new InvalidDataException("Invalid update signature");
            using var json = JsonDocument.Parse(manifest);
            var info = json.RootElement;
            if (rolling) best = NuGetVersion.Parse(info.GetProperty("version").GetString()!);
            var available = best!.ToNormalizedString();
            var file = rolling ? "Ferelix-Server-rolling-win-x64.exe" : $"Ferelix-Server-{available}-win-x64.exe";
            if (info.GetProperty("version").GetString() != available || info.GetProperty("file").GetString() != file)
                throw new InvalidDataException("Release mismatch");
            var sequence = info.GetProperty("sequence").GetInt64();
            if (!channel.IsUpgrade(best, sequence)) {
                if (sequence < channel.Sequence)
                    Save(new { status = "ahead", request, checkedAt = now });
                else Current();
                return 0;
            }
            var size = info.GetProperty("size").GetInt64();
            void Report(string state) => Save(new { status = state, request, checkedAt = now, available, notes, size });
            if (!automatic && !install) { Report("available"); return 0; }
            var exe = Path.Combine(Cache, file);
            bool Valid() {
                if (!File.Exists(exe) || new FileInfo(exe).Length != size) return false;
                using var stream = File.OpenRead(exe);
                return Convert.ToHexString(SHA256.HashData(stream)).Equals(info.GetProperty("sha256").GetString(), StringComparison.OrdinalIgnoreCase);
            }
            if (!Valid()) {
                Report("downloading");
                using var download = Http.GetStreamAsync(prefix + file).Result;
                using var target = File.Create(exe);
                byte[] buffer = new byte[81920];
                int read;
                while ((read = download.Read(buffer)) != 0) {
                    if (target.Position + read > size) throw new InvalidDataException("Unexpected installer size");
                    target.Write(buffer, 0, read);
                }
            }
            if (!Valid()) throw new InvalidDataException("Invalid update hash");
            // Authenticode validation in addition to the signed release manifest.
            var verify = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe")) { UseShellExecute = false };
            verify.Environment["FERELIX_INSTALLER"] = exe;
            verify.ArgumentList.Add("-NoProfile");
            verify.ArgumentList.Add("-Command");
            verify.ArgumentList.Add("if ((Get-AuthenticodeSignature -LiteralPath $env:FERELIX_INSTALLER).Status -ne 'Valid') {exit 1}");
            using var proc = Process.Start(verify)!;
            proc.WaitForExit();
            if (proc.ExitCode != 0) throw new InvalidDataException("Untrusted installer");
            if (Request("status") != "0") { Report("waiting"); return 0; }
            svc.Refresh();
            if (Read(settings, "{}") != opts.GetRawText() || svc.Status != ServiceControllerStatus.Running) return 0;
            Report("installing");
            using var setup = Process.Start(new ProcessStartInfo(exe, "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /AUTOMATIC") { UseShellExecute = false })!;
            setup.WaitForExit();
            if (setup.ExitCode != 0) { Report(setup.ExitCode == 2 ? "waiting" : "error"); return 1; }
            Save(new { status = "current", request, checkedAt = now });
            File.Delete(exe);
            return 0;
        } catch (Exception ex) {
            Save(new { status = "error", request, checkedAt = now });
            Console.Error.WriteLine(ex.Message);
            return 1;
        }
    }
}
