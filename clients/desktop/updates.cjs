const crypto = require("node:crypto");
const semver = require("semver");
const hash = (data) => crypto.createHash("sha256").update(data).digest("hex");
const markers = ["decoder", "host", "ui"].map((name) =>
  Buffer.from("FerelixDesktop-v1-" + name + "-4d52c11a"),
);
function blocks(data) {
  const bounds = markers.map((m) => data.indexOf(m));
  if (bounds.some((n, i) => n <= 0 || (i && n <= bounds[i - 1])))
    throw Error("Invalid installer");
  return [0, ...bounds].map((n, i) => data.subarray(n, bounds[i]));
}
function verified(data, digest) {
  if (hash(data) !== digest) throw Error("Corrupt desktop update");
  return data;
}
function previousBlocks(releases, version, parts) {
  const sources = {};
  for (const release of releases) {
    if (
      release.draft ||
      !release.tag_name.startsWith("desktop/v") ||
      release.prerelease !== !!semver.prerelease(version)
    )
      continue;
    const source = release.tag_name.slice(9);
    if (!semver.valid(source) || !semver.lt(source, version)) continue;
    for (const asset of release.assets) {
      const digest = asset.name.replace(/\.bin$/, "");
      if (
        asset.name === digest + ".bin" &&
        parts.includes(digest) &&
        asset.digest === "sha256:" + digest
      )
        sources[digest] ??= source;
    }
  }
  return sources;
}
async function assemble(manifest, base, read) {
  let previous = [];
  try {
    previous = blocks(base);
  } catch {}
  const cached = new Map(previous.map((bytes) => [hash(bytes), bytes]));
  const output = [];
  for (const digest of manifest.parts) {
    const bytes =
      cached.get(digest) ??
      (await read(digest + ".bin", manifest.sources?.[digest]));
    if (!bytes) return verified(await read(manifest.name), manifest.sha256);
    output.push(verified(bytes, digest));
  }
  return verified(Buffer.concat(output), manifest.sha256);
}
module.exports = { previousBlocks, hash, markers, blocks, assemble };
