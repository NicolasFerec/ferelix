using System.Security.Cryptography;
using System.Text.Json;

namespace Ferelix;

internal static class UpdateTrust
{
    internal static JsonDocument Verify(string publicKey, byte[] manifest, byte[] signature)
    {
        using var rsa = RSA.Create();
        rsa.ImportFromPem(publicKey);
        if (rsa.KeySize < 3072 || !rsa.VerifyData(manifest, signature, HashAlgorithmName.SHA256, RSASignaturePadding.Pkcs1))
            throw new InvalidDataException("Invalid update signature");
        return JsonDocument.Parse(manifest);
    }

    // Older builds and manifests always required Authenticode. Only an explicit
    // opt-out on both sides allows an installer without a Windows certificate.
    static bool Signed(JsonElement metadata) =>
        !metadata.TryGetProperty("authenticode", out var value) || value.GetBoolean();

    internal static bool RequiresAuthenticode(JsonElement installed, JsonElement verifiedManifest) =>
        Signed(installed) || Signed(verifiedManifest);
}
