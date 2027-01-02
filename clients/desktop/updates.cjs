const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const semver = require("semver");
const { spawn } = require("node:child_process");
const hash = (data) => crypto.createHash("sha256").update(data).digest("hex");
const markers = ["engine", "decoder", "host", "ui"].map((name) =>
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
async function check(app) {
  const current = app.getVersion();
  const preview =
    !!semver.prerelease(current) ||
    fs.existsSync(path.join(app.getPath("userData"), "preview"));
  const releases = await fetch(
    "https://api.github.com/repos/NicolasFerec/ferelix/releases?per_page=100",
    { signal: AbortSignal.timeout(15000) },
  );
  if (!releases.ok) return;
  const versions = (await releases.json())
    .filter(
      (r) =>
        !r.draft &&
        r.tag_name.startsWith("desktop/v") &&
        (preview || !r.prerelease),
    )
    .map((r) => r.tag_name.slice(9))
    .filter((v) => semver.valid(v) && semver.gt(v, current));
  const version = versions.sort(semver.rcompare)[0];
  if (!version) return;
  async function read(name, source = version) {
    const response = await fetch(
      "https://github.com/NicolasFerec/ferelix/releases/download/desktop/v" +
        source +
        "/" +
        name,
      { signal: AbortSignal.timeout(180000) },
    );
    if ([404, 410].includes(response.status)) return null;
    if (!response.ok) throw Error("Update unavailable");
    return Buffer.from(await response.arrayBuffer());
  }
  const name = "desktop-" + process.arch + ".json";
  const data = await read(name);
  if (
    !data ||
    !crypto.verify(
      "sha256",
      data,
      fs.readFileSync(path.join(__dirname, "updates.pem")),
      await read(name + ".sig"),
    )
  )
    throw Error("Untrusted update");
  const manifest = JSON.parse(data);
  if (
    manifest.name !==
    "Ferelix-Desktop-" + version + "-" + process.arch + ".exe"
  )
    throw Error("Wrong target");
  const base = path.join(path.dirname(process.execPath), "base.bin");
  const bytes = await assemble(
    manifest,
    fs.existsSync(base) ? fs.readFileSync(base) : null,
    read,
  );
  const file = path.join(app.getPath("userData"), manifest.name);
  fs.writeFileSync(file, bytes);
  if (preview)
    fs.writeFileSync(path.join(app.getPath("userData"), "preview"), "1");
  app.once("will-quit", () => {
    verified(fs.readFileSync(file), manifest.sha256);
    spawn(file, ["/VERYSILENT", "/NORESTART"], {
      detached: true,
      stdio: "ignore",
    }).unref();
  });
}
module.exports = { previousBlocks, hash, markers, blocks, assemble, check };
