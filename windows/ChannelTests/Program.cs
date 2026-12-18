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
