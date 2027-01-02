const {
  previousBlocks,
  hash,
  markers,
  blocks,
  assemble,
} = require("./updates.cjs");
const fs = require("node:fs");
const crypto = require("node:crypto");
const { execFileSync } = require("node:child_process");
const version = process.env.VERSION;
if (!require("semver").valid(version)) throw Error("Missing version");
fs.mkdirSync("dist/app", { recursive: true });
for (const file of [
  "main.cjs",
  "links.cjs",
  "preload.cjs",
  "worker.cjs",
  "mpv.cjs",
  "windows-decoder.cjs",
  "updates.cjs",
  "package-lock.json",
  "package.json",
])
  fs.copyFileSync(file, "dist/app/" + file);
execFileSync(
  process.platform === "win32" ? "npm.cmd" : "npm",
  ["ci", "--omit=dev", "--ignore-scripts"],
  { cwd: "dist/app", shell: process.platform === "win32" },
);
fs.writeFileSync(
  "dist/app/package.json",
  JSON.stringify({ ...require("./package.json"), version }),
);
if (process.platform === "win32") {
  const key = crypto.createPrivateKey(process.env.WINDOWS_UPDATE_KEY);
  delete process.env.WINDOWS_UPDATE_KEY;
  fs.writeFileSync(
    "dist/app/updates.pem",
    crypto.createPublicKey(key).export({ format: "pem", type: "spki" }),
  );
  markers.forEach((value, i) =>
    fs.writeFileSync(
      "dist/" + ["engine", "decoder", "host", "ui"][i] + ".marker",
      value,
    ),
  );
  process.env.DESKTOP_ARCH = process.arch;
  execFileSync("iscc", ["setup.iss"], { stdio: "inherit" });
  const name = "Ferelix-Desktop-" + version + "-" + process.arch + ".exe";
  const data = fs.readFileSync("dist/" + name);
  const parts = blocks(data).map((bytes) => {
    const digest = hash(bytes);
    fs.writeFileSync("dist/" + digest + ".bin", bytes);
    return digest;
  });
  const releases = fs.existsSync("dist/prior.txt")
    ? JSON.parse(fs.readFileSync("dist/prior.txt", "utf8"))
    : [];
  const sources = previousBlocks(releases, version, parts);
  const manifest = { name, parts, sources, sha256: hash(data) };
  const json = Buffer.from(JSON.stringify(manifest));
  const output = "dist/desktop-" + process.arch + ".json";
  fs.writeFileSync(output, json);
  fs.writeFileSync(output + ".sig", crypto.sign("sha256", json, key));
  assemble(manifest, null, async (file) =>
    fs.readFileSync("dist/" + file),
  ).then((bytes) => {
    if (!bytes.equals(data)) throw Error("Reconstruction failed");
    for (const digest of Object.keys(sources))
      fs.unlinkSync("dist/" + digest + ".bin");
  });
}
