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
