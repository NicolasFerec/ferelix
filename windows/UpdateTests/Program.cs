using Ferelix;
using System.Text.Json;
using NuGet.Versioning;

static void Check(bool success, string scenario)
{
    if (!success) throw new Exception(scenario);
}

var latest = ServerRelease.Read(JsonSerializer.SerializeToElement(new {version = "1.0.0", sequence = 42}));
Check(latest.Match("server/v1.1.0", false) != null, "stable");
Check(latest.Match("server/v1.1.0", true) == null, "flagged prerelease");
Check(latest.Match("server/v1.1.0-beta.1", false) == null, "preview excluded");
Check(latest.Match("android-tv/v3.0.0", false) == null, "ignore clients");
Check(!latest.IsUpgrade(NuGetVersion.Parse("1.2.0"), 41), "prevent rollback");
Check(!latest.IsUpgrade(NuGetVersion.Parse("0.9.0"), 43), "prevent version downgrade");
Check(latest.IsUpgrade(NuGetVersion.Parse("1.2.0"), 42), "stable caught up");

var preview = new ServerRelease(NuGetVersion.Parse("1.1.0-alpha.9"), 42);
Check(latest.Match("server/v1.1.0-beta.1", true) == null, "stable ignores preview");
Check(preview.Match("server/v1.1.0", false) == null, "preview ignores stable");
Check(preview.Match("server/v1.1.0", true) == null, "mislabeled stable");
Check(preview.Match("server/v1.1.0-alpha.10", false) == null, "mislabeled preview");
foreach (var suffix in new[] { "alpha.10", "beta.1", "rc.1" }) {
    var candidate = preview.Match("server/v1.1.0-" + suffix, true)!;
    Check(preview.IsUpgrade(candidate, 43), "preview upgrade " + suffix);
    Check(!preview.IsUpgrade(candidate, 41), "preview rollback");
}
foreach (var suffix in new[] { "dev.1", "alpha.0", "beta.01", "rc.1+build", "alpha.1/other" })
    Check(preview.Match("server/v1.1.0-" + suffix, true) == null, "invalid preview " + suffix);

// Exercise the actual updater against Inno Setup output on the Windows runner.
if (args.Length == 4) {
    var (cache, installer, recipe, destination) = (args[0], args[1], args[2], args[3]);
    var manifest = JsonSerializer.SerializeToElement(new {
        size = new FileInfo(installer).Length, sha256 = Digest(installer),
        parts = JsonSerializer.Deserialize<JsonElement>(File.ReadAllText(recipe))
    });
    var plan = new InstallerParts(cache, manifest);
    long downloaded = 0;
    plan.Assemble(destination, (name, _) => {
        Check(name == $"windows-{ServerRelease.Arch}-0.bin" || name == $"windows-{ServerRelease.Arch}-4.bin", "Unexpected download: " + name);
        var stream = File.OpenRead(Path.Combine(Path.GetDirectoryName(installer)!, name));
        downloaded += stream.Length;
        return stream;
    });
    Console.WriteLine($"Incremental download: {downloaded} of {new FileInfo(installer).Length} bytes");
    Check(downloaded == plan.TransferSize && downloaded > 0, "Incorrect estimate");
    Check(Digest(destination) == Digest(installer), "Installer reconstruction failed");
}

static string Digest(string file)
{
    using var stream = File.OpenRead(file);
    return Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(stream));
}

// An absent or damaged cache must never be treated as trusted input.
var temp = Directory.CreateTempSubdirectory("ferelix-blocks-");
try {
    var cache = Path.Combine(temp.FullName, "base.bin");
    var target = Path.Combine(temp.FullName, "setup.exe");
    byte[] Marker(string name) => System.Text.Encoding.ASCII.GetBytes($"Ferelix-block-v1:{name}:15882c610dab");
    byte[][] blocks = [new byte[128 * 1024 - 7], Marker("ffmpeg"), Marker("python"), Marker("dotnet"), Marker("app")];
    byte[] whole = blocks.SelectMany(b => b).ToArray();
    string Hash(byte[] bytes) => Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(bytes));
    var info = JsonSerializer.SerializeToElement(new {
        size = whole.Length, sha256 = Hash(whole),
        parts = blocks.Select((b, i) => new { size = b.Length, sha256 = Hash(b), source = i == 2 ? "1.0.0" : null })
    });
    var fallback = new InstallerParts(cache, info);
    Check(fallback.TransferSize == whole.Length, "Missing cache");
    fallback.Assemble(target, (file, _) => file == "setup.exe" ? new MemoryStream(whole) : throw new Exception(file));
    File.WriteAllBytes(cache, [..blocks[0], ..blocks[1], ..blocks[2], 42, ..blocks[3], ..blocks[4]]);
    var patch = new InstallerParts(cache, info);
    Check(patch.TransferSize == blocks[2].Length, "Changed Python block");
    patch.Assemble(target, (file, source) => source == "1.0.0" && file == $"windows-{ServerRelease.Arch}-2.bin" ? new MemoryStream(blocks[2]) : throw new Exception(file));
    Check(File.ReadAllBytes(target).SequenceEqual(whole), "Byte identical");
    foreach (byte[] bad in new byte[][] { [], new byte[blocks[2].Length], [..blocks[2], 0] }) {
        try {
            patch.Assemble(target, (_, _) => new MemoryStream(bad));
            throw new Exception("Corrupt block accepted");
        } catch (InvalidDataException) { }
    }
    patch.Assemble(target, (file, source) => source != null
        ? throw new HttpRequestException("Retired", null, System.Net.HttpStatusCode.NotFound)
        : file == "setup.exe" ? new MemoryStream(whole) : throw new Exception(file));
    Check(File.ReadAllBytes(target).SequenceEqual(whole), "Retired release fallback");
    File.WriteAllText(cache, "incomplete");
    Check(new InstallerParts(cache, info).TransferSize == whole.Length, "Truncated cache");
} finally {
    temp.Delete(true);
}

var unsigned = JsonSerializer.SerializeToElement(new { authenticode = false });
var signed = JsonSerializer.SerializeToElement(new { authenticode = true });
var legacy = JsonSerializer.SerializeToElement(new { });
Check(!UpdateTrust.RequiresAuthenticode(unsigned, unsigned), "Manifest-only update");
Check(UpdateTrust.RequiresAuthenticode(unsigned, signed), "Adopt Authenticode");
Check(UpdateTrust.RequiresAuthenticode(signed, unsigned), "Prevent silent downgrade");
Check(UpdateTrust.RequiresAuthenticode(legacy, unsigned), "Legacy install");
Check(UpdateTrust.RequiresAuthenticode(unsigned, legacy), "Legacy manifest");

if (args.Length == 2) {
    var pem = File.ReadAllText(Path.Combine(args[0], "updates.pem"));
    var path = Path.Combine(args[1], ServerRelease.Manifest);
    var manifest = File.ReadAllBytes(path);
    var signature = File.ReadAllBytes(path + ".sig");
    using var verified = UpdateTrust.Verify(pem, manifest, signature);
    using var build = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(args[0], "build.json")));
    var info = verified.RootElement;
    Check(build.RootElement.GetProperty("arch").GetString() == ServerRelease.Arch, "Host architecture mismatch");
    Check(info.GetProperty("file").GetString() == $"Ferelix-Server-{info.GetProperty("version").GetString()}-win-{ServerRelease.Arch}.exe", "Wrong installer");
    Check(info.GetProperty("authenticode").GetBoolean() == build.RootElement.GetProperty("authenticode").GetBoolean(), "Signing mode mismatch");
    Check(Digest(Path.Combine(args[1], info.GetProperty("file").GetString()!)).Equals(
        info.GetProperty("sha256").GetString(), StringComparison.OrdinalIgnoreCase), "Wrong release digest");
    void MustReject(byte[] data, byte[] sig) {
        try {
            using var invalid = UpdateTrust.Verify(pem, data, sig);
            throw new Exception("Untrusted update accepted");
        } catch (InvalidDataException) { }
    }
    MustReject(manifest, []);
    MustReject([..manifest, 32], signature);
    signature[0] ^= 1;
    MustReject(manifest, signature);
}
