const test = require("node:test");
const assert = require("node:assert/strict");
const { hash, markers, blocks, assemble } = require("../updates.cjs");
const installer = (ui, decoder = "libmpv") =>
  Buffer.concat([
    Buffer.from("setup"),
    ...markers.flatMap((m, i) => [
      m,
      Buffer.from(["engine", decoder, "host", ui][i]),
    ]),
  ]);
const base = installer("v1");
for (const [part, next] of [
  ["ui", installer("v2")],
  ["decoder", installer("v1", "libmpv2")],
]) {
  test("download only changed " + part, async () => {
    const files = new Map(
      blocks(next).map((bytes) => [hash(bytes) + ".bin", bytes]),
    );
    const manifest = {
      parts: blocks(next).map(hash),
      sha256: hash(next),
      name: "setup.exe",
    };
    const downloads = [];
    const output = await assemble(manifest, base, async (name) => {
      downloads.push(name);
      return files.get(name);
    });
    assert.deepEqual(output, next);
    assert.equal(downloads.length, 1);
    assert.equal(
      downloads[0],
      hash(blocks(next)[part === "ui" ? 4 : 2]) + ".bin",
    );
    assert.deepEqual(
      await assemble(manifest, base, async (name) =>
        name === "setup.exe" ? next : null,
      ),
      next,
    );
    await assert.rejects(
      assemble(manifest, base, async () => Buffer.from("bad")),
      /Corrupt/,
    );
  });
}
test("reuse only a physical block with a matching digest on the same release channel", () => {
  const { previousBlocks } = require("../updates.cjs");
  const asset = { name: "abc.bin", digest: "sha256:abc" };
  const release = {
    draft: false,
    prerelease: false,
    tag_name: "desktop/v1.0.0",
    assets: [asset],
  };
  assert.deepEqual(previousBlocks([release], "1.1.0", ["abc"]), {
    abc: "1.0.0",
  });
  assert.deepEqual(previousBlocks([release], "1.1.0-alpha.1", ["abc"]), {});
  assert.deepEqual(
    previousBlocks(
      [{ ...release, assets: [{ ...asset, digest: "sha256:def" }] }],
      "1.1.0",
      ["abc"],
    ),
    {},
  );
});
