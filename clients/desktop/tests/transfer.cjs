// Exercise two real installers with the same ephemeral signing identity.
const fs = require("node:fs");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const { assemble, blocks, hash } = require("../updates.cjs");
const base = fs.readFileSync(
  "dist/Ferelix-Desktop-0.1.0-alpha.1-" + process.arch + ".exe",
);
const file = "dist/desktop-" + process.arch + ".json";
const data = fs.readFileSync(file);
assert(
  crypto.verify(
    "sha256",
    data,
    { key: fs.readFileSync("dist/updates.der"), format: "der", type: "pkcs1" },
    fs.readFileSync(file + ".sig"),
  ),
);
const manifest = JSON.parse(data);
const old = blocks(base).map(hash);
assert.deepEqual(manifest.parts.slice(1, 3), old.slice(1, 3));
assert.notEqual(manifest.parts[3], old[3]);
let transferred = 0;
assemble(manifest, base, async (name) => {
  const part = fs.readFileSync("dist/" + name);
  transferred += part.length;
  return part;
}).then((bytes) => {
  assert(bytes.equals(fs.readFileSync("dist/" + manifest.name)));
  assert(transferred < bytes.length);
  console.log("Desktop update bytes", transferred, "full", bytes.length);
});
