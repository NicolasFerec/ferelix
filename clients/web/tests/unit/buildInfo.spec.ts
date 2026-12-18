import { expect, it } from "vitest";
import { buildInfo } from "@/services/buildInfo";

const sha = "0123456789abcdef0123456789abcdef01234567";

it.each([
    [undefined, "dev", "0123456"],
    ["refs/heads/main", "rolling", "0123456"],
    ["refs/tags/v1.2.0", "stable", "v1.2.0"],
    ["refs/tags/server/v1.2.0", "stable", "v1.2.0"],
    ["refs/tags/server/v0.1.0-alpha.1", "preview", "v0.1.0-alpha.1"],
    ["refs/tags/android-tv/v1.2.0", "dev", "0123456"],
    ["refs/tags/v1.2.0-rc.1", "preview", "v1.2.0-rc.1"],
])("links %s to the exact commit", (ref, channel, label) => {
    expect(buildInfo(sha, ref)).toEqual({
        channel,
        label,
        revision: sha,
        repositoryUrl: "https://github.com/NicolasFerec/ferelix-server",
        name: "NicolasFerec / ferelix-server",
        url: `https://github.com/NicolasFerec/ferelix-server/commit/${sha}`,
    });
});
it("respects the repository used to build the image", () => {
    expect(buildInfo(sha, "refs/heads/main", "owner/fork")).toMatchObject({
        name: "owner / fork",
        repositoryUrl: "https://github.com/owner/fork",
        url: `https://github.com/owner/fork/commit/${sha}`,
    });
});
it("omits unidentifiable builds", () => {
    expect(buildInfo("")).toBeNull();
});
