using System.Text.Json;
using System.Text.RegularExpressions;
using NuGet.Versioning;

namespace Ferelix;

internal record ServerRelease(NuGetVersion Current, long Sequence)
{
    internal static ServerRelease Read(JsonElement build) => new(
        NuGetVersion.Parse(build.GetProperty("version").GetString()!),
        build.TryGetProperty("sequence", out var value) ? value.GetInt64() : 0);

    internal static NuGetVersion? Match(string tag, bool prerelease)
    {
        if (prerelease || !Regex.IsMatch(tag, @"^server/v\d+\.\d+\.\d+\z") ||
            !NuGetVersion.TryParse(tag[8..], out var version) || version.ToNormalizedString() != tag[8..]) return null;
        return version;
    }

    internal static bool CanReuseStatus(JsonElement status) =>
        !status.TryGetProperty("available", out var value) ||
        Match($"server/v{value.GetString()}", false) != null;

    internal bool IsUpgrade(NuGetVersion candidate, long sequence) =>
        sequence >= Sequence && candidate > Current;
}
