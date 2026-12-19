using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace Ferelix;

// Only slices of an installer described by a signed manifest are reused. Neither cache nor remote parts
// are executable until the entire installer passes the normal trust checks.
internal sealed class InstallerParts
{
    internal record Block(long Size, string Sha256);
    static readonly string[] Groups = ["ffmpeg", "python", "dotnet", "app"];
    readonly Block[] parts;
    readonly long?[] offsets;
    readonly string cache;
    public long TransferSize => parts.Where((_, i) => offsets[i] == null).Sum(p => p.Size);

    public InstallerParts(string cache, JsonElement manifest)
    {
        this.cache = cache;
        long size = manifest.GetProperty("size").GetInt64();
        Block whole = new(size, manifest.GetProperty("sha256").GetString()!);
        parts = [whole];
        offsets = [null];
        if (!manifest.TryGetProperty("parts", out var recipe) || !File.Exists(cache)) return;
        var blocks = recipe.Deserialize<Block[]>(JsonSerializerOptions.Web)!;
        if (blocks.Length != Groups.Length + 1 || blocks.Any(b => b.Size <= 0) || blocks.Sum(b => b.Size) != size)
            throw new InvalidDataException("Invalid installer recipe");
        try {
            using var source = File.OpenRead(cache);
            var positions = new long?[blocks.Length];
            byte[] buffer = new byte[128 * 1024];
            long start = 0;
            for (int i = 0; i < blocks.Length; i++) {
                long end = i == Groups.Length ? source.Length : Find(source, Groups[i], buffer);
                if (end < 0) return;
                if (end - start == blocks[i].Size) {
                    source.Position = start;
                    if (Matches(source, Stream.Null, blocks[i], buffer)) positions[i] = start;
                }
                start = end;
                source.Position = end;
            }
            if (positions.Any(p => p.HasValue)) {
                parts = blocks;
                offsets = positions;
            }
        } catch (IOException) { /* cache unavailable, use standalone installer */ }
          catch (UnauthorizedAccessException) { }
    }

    static long Find(Stream stream, string name, byte[] buffer)
    {
        var marker = Encoding.ASCII.GetBytes($"Ferelix-block-v1:{name}:15882c610dab");
        while (true) {
            int n = stream.ReadAtLeast(buffer, buffer.Length, throwOnEndOfStream: false);
            int index = buffer.AsSpan(0, n).IndexOf(marker);
            if (index >= 0) return stream.Position - n + index;
            if (n < buffer.Length) return -1;
            stream.Position -= marker.Length - 1;
        }
    }

    static bool Matches(Stream input, Stream output, Block block, byte[] buffer)
    {
        using var hash = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        long remaining = block.Size;
        while (remaining > 0) {
            int n = input.Read(buffer, 0, (int)Math.Min(remaining, buffer.Length));
            if (n == 0) return false;
            hash.AppendData(buffer, 0, n);
            output.Write(buffer, 0, n);
            remaining -= n;
        }
        return Convert.ToHexString(hash.GetHashAndReset()).Equals(block.Sha256, StringComparison.OrdinalIgnoreCase);
    }

    public void Assemble(string destination, Func<string, Stream> fetch)
    {
        using var output = File.Create(destination);
        byte[] buffer = new byte[128 * 1024];
        for (int i = 0; i < parts.Length; i++) {
            bool reuse = offsets[i].HasValue;
            using var input = reuse ? File.OpenRead(cache)
                : fetch(parts.Length == 1 ? Path.GetFileName(destination) : $"windows-{ServerRelease.Arch}-{i}.bin");
            if (reuse) input.Position = offsets[i]!.Value;
            if (!Matches(input, output, parts[i], buffer) || (!reuse && input.ReadByte() != -1))
                throw new InvalidDataException("Invalid installer block");
        }
    }
}
