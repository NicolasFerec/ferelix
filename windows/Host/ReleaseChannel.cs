using System.Text.Json;
using System.Text.RegularExpressions;
using NuGet.Versioning;

namespace Ferelix;

internal record ReleaseChannel(string Name, NuGetVersion Current, long Sequence)
{
    internal static ReleaseChannel Read(JsonElement options, JsonElement build)
    {
        var current = NuGetVersion.Parse(build.GetProperty("version").GetString()!);
        long sequence = build.TryGetProperty("sequence", out var value) ? value.GetInt64() : 0;
        var name = options.TryGetProperty("channel", out var channel) ? channel.GetString()
            : options.TryGetProperty("preview", out var preview) ? (preview.GetBoolean() ? "preview" : "latest")
            : current.Release.StartsWith("rolling.") ? "rolling" : current.IsPrerelease ? "preview" : "latest";
        if (name is not ("latest" or "preview" or "rolling")) throw new InvalidDataException("Unknown update channel");
        return new(name, current, sequence);
    }

    internal NuGetVersion? Match(string tag, bool prerelease)
    {
        if (Name == "rolling") return null;
        if (!Regex.IsMatch(tag, @"^server/v\d+\.\d+\.\d+(-(alpha|beta|rc)\.[1-9]\d*)?\z") ||
            !NuGetVersion.TryParse(tag[8..], out var version) || version.ToNormalizedString() != tag[8..]) return null;
        return Name == "latest" && (prerelease || version.IsPrerelease) ? null : version;
    }

    // Rolling and tagged releases use different version domains. Compare their
    // positions on main only after verifying the signed manifest.
    internal bool IsUpgrade(NuGetVersion candidate, long sequence)
    {
        if (Name == "rolling" && candidate.ToNormalizedString() != $"0.0.0-rolling.{sequence}")
            throw new InvalidDataException("Inconsistent rolling build number");
        if (sequence < Sequence) return false;
        if (Name == "rolling") return sequence > Sequence;
        return Current.Release.StartsWith("rolling.") || candidate > Current;
    }
}
