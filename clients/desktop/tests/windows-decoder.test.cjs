const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const { loadDecoder } = require("../windows-decoder.cjs");

for (const [cpu, avx, expected] of [
  ["x64", true, "libmpv-v3.dll"],
  ["x64", false, "libmpv-2.dll"],
  ["arm64", false, "libmpv-2.dll"],
]) {
  test(`${cpu} AVX2=${avx} selects ${expected}`, () => {
    assert.equal(
      loadDecoder(
        "resources",
        cpu,
        () => {
          assert.equal(cpu, "x64");
          return avx;
        },
        (file) => file,
      ),
      path.join("resources", expected),
    );
  });
}
test("a failed optimized load falls back to baseline", () => {
  const tried = [];
  loadDecoder(
    "resources",
    "x64",
    () => true,
    (file) => {
      tried.push(path.basename(file));
      if (tried.length === 1) throw Error("unavailable");
    },
  );
  assert.deepEqual(tried, ["libmpv-v3.dll", "libmpv-2.dll"]);
});
test(
  "Windows package can open the selected decoder and the baseline",
  { skip: process.platform !== "win32" },
  () => {
    const fs = require("node:fs");
    const root = path.resolve(__dirname, "..");
    assert.equal(
      fs.existsSync(path.join(root, "libmpv-v3.dll")),
      process.arch === "x64",
    );
    process.env.FERELIX_RESOURCES = root;
    const instance = require("../mpv.cjs").player();
    try {
      assert(Number(instance.get("decoder-list/count")) > 0);
    } finally {
      instance.close();
    }
    const fallback = require("koffi").load(path.join(root, "libmpv-2.dll"));
    assert.equal(
      fallback.func("unsigned long mpv_client_api_version()")() >>> 16,
      2,
    );
  },
);
