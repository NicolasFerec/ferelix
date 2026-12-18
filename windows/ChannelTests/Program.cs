using Ferelix;
using System.Text.Json;
using NuGet.Versioning;

static ReleaseChannel Read(string options, string version = "1.0.0") =>
    ReleaseChannel.Read(JsonSerializer.Deserialize<JsonElement>(options),
        JsonSerializer.SerializeToElement(new {version, sequence = 42}));

static void Check(bool success, string scenario)
{
    if (!success) throw new Exception(scenario);
}

var latest = Read("{}");
var preview = Read("""{"preview":true}""");
var rolling = Read("""{"channel":"rolling"}""");
Check(latest.Match("server/v1.1.0", false) != null, "stable");
Check(latest.Match("server/v1.1.0", true) == null, "flagged prerelease");
Check(latest.Match("server/v1.1.0-beta.1", false) == null, "preview excluded");
Check(preview.Match("server/v1.1.0-beta.1", true) != null, "legacy preview");
Check(preview.Match("android-tv/v3.0.0", false) == null, "ignore clients");
Check(preview.Match("server/v0.0.0-rolling.51", true) == null, "ignore rolling");
Check(rolling.Match("server/v2.0.0", false) == null, "separate feed");
Check(!rolling.IsUpgrade(NuGetVersion.Parse("0.0.0-rolling.42"), 42), "same commit");
Check(rolling.IsUpgrade(NuGetVersion.Parse("0.0.0-rolling.43"), 43), "next commit");
var back = Read("""{"channel":"latest"}""", "0.0.0-rolling.42");
Check(!back.IsUpgrade(NuGetVersion.Parse("1.2.0"), 41), "prevent rollback");
Check(back.IsUpgrade(NuGetVersion.Parse("1.2.0"), 42), "stable caught up");
Check(Read("{}", "0.0.0-rolling.42").Name == "rolling", "rolling install");
Check(Read("{}", "1.1.0-rc.1").Name == "preview", "preview install");

// Exercise the actual updater against Inno Setup output on the Windows runner.
if (args.Length == 4) {
    var (cache, installer, recipe, destination) = (args[0], args[1], args[2], args[3]);
    var manifest = JsonSerializer.SerializeToElement(new {
        size = new FileInfo(installer).Length, sha256 = Digest(installer),
        parts = JsonSerializer.Deserialize<JsonElement>(File.ReadAllText(recipe))
    });
    var plan = new InstallerParts(cache, manifest);
    long downloaded = 0;
    plan.Assemble(destination, name => {
        Check(name is "windows-x64-0.bin" or "windows-x64-4.bin", "Unexpected download: " + name);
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
        parts = blocks.Select(b => new { size = b.Length, sha256 = Hash(b) })
    });
    var fallback = new InstallerParts(cache, info);
    Check(fallback.TransferSize == whole.Length, "Missing cache");
    fallback.Assemble(target, file => file == "setup.exe" ? new MemoryStream(whole) : throw new Exception(file));
    File.WriteAllBytes(cache, [..blocks[0], ..blocks[1], ..blocks[2], 42, ..blocks[3], ..blocks[4]]);
    var patch = new InstallerParts(cache, info);
    Check(patch.TransferSize == blocks[2].Length, "Changed Python block");
    patch.Assemble(target, file => file == "windows-x64-2.bin" ? new MemoryStream(blocks[2]) : throw new Exception(file));
    Check(File.ReadAllBytes(target).SequenceEqual(whole), "Byte identical");
    foreach (byte[] bad in new byte[][] { [], new byte[blocks[2].Length], [..blocks[2], 0] }) {
        try {
            patch.Assemble(target, _ => new MemoryStream(bad));
            throw new Exception("Corrupt block accepted");
        } catch (InvalidDataException) { }
    }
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
    var path = Path.Combine(args[1], "windows-x64.json");
    var manifest = File.ReadAllBytes(path);
    var signature = File.ReadAllBytes(path + ".sig");
    using var verified = UpdateTrust.Verify(pem, manifest, signature);
    using var build = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(args[0], "build.json")));
    var info = verified.RootElement;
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
