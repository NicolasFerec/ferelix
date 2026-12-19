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

    internal static NuGetVersion? Match(string tag, bool prerelease)
    {
        if (prerelease || !Regex.IsMatch(tag, @"^server/v\d+\.\d+\.\d+\z") ||
            !NuGetVersion.TryParse(tag[8..], out var version) || version.ToNormalizedString() != tag[8..]) return null;
        return version;
    }

    internal bool IsUpgrade(NuGetVersion candidate, long sequence) =>
        sequence >= Sequence && candidate > Current;
}
