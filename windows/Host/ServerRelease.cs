using System.Runtime.InteropServices;
using System.Text.Json;
using System.Text.RegularExpressions;
using NuGet.Versioning;

namespace Ferelix;

internal record ServerRelease(NuGetVersion Current, long Sequence)
{
    internal static string Arch => RuntimeInformation.ProcessArchitecture switch {
        Architecture.X64 => "x64",
        Architecture.Arm64 => "arm64",
        _ => throw new PlatformNotSupportedException()
    };
    internal static string Manifest => $"windows-{Arch}.json";

    internal static ServerRelease Read(JsonElement build) => new(
        NuGetVersion.Parse(build.GetProperty("version").GetString()!),
        build.TryGetProperty("sequence", out var value) ? value.GetInt64() : 0);

    internal NuGetVersion? Match(string tag, bool prerelease)
    {
        if (prerelease != Current.IsPrerelease ||
            !Regex.IsMatch(tag, @"^server/v[0-9]+\.[0-9]+\.[0-9]+(?:-(?:alpha|beta|rc)\.[1-9][0-9]*)?\z") ||
            !NuGetVersion.TryParse(tag[8..], out var version) || version.IsPrerelease != prerelease ||
            version.ToNormalizedString() != tag[8..]) return null;
        return version;
    }

    internal bool IsUpgrade(NuGetVersion candidate, long sequence) =>
        candidate.IsPrerelease == Current.IsPrerelease && sequence >= Sequence && candidate > Current;
}
