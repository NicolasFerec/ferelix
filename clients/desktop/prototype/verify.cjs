const assert = require("node:assert/strict");

const { readFileSync } = require("node:fs");
const path = require("node:path");
module.exports = (report, dir) => {
  assert(report.frames > 0 && report.capture);
  assert.equal(report.input, "Space");
  const size = require("./size.cjs");
  assert.deepEqual(report.click, [size.width / 2, size.height / 2]);
  assert.equal(report["current-vo"], "gpu-next");
  assert.equal(report["gpu-context"], "waylandvk");
  assert.equal(report["video-params/gamma"], "pq");
  if (report.force) {
    assert.equal(report["video-target-params/gamma"], "pq");
    assert.equal(report["video-target-params/primaries"], "bt.2020");
    assert.match(report["video-target-params/pixelformat"], /10|16/);
    // wp_color_manager_v1 enums: 6 = BT.2020, 11 = ST 2084 PQ.
    assert(
      hasPQSurface(report.protocol),
      "no BT.2020/PQ description applied to a Wayland surface",
    );
  }
  // Inspect the actual mpv composite, not just the Electron paint event.
  const { PNG } = require("../../web/node_modules/pngjs");
  const { width, height, data } = PNG.sync.read(
    readFileSync(
      path.join(dir, report.force ? "wayland-pq.png" : "wayland-auto.png"),
    ),
  );
  assert.equal(width, size.width);
  assert.equal(height, size.height);
  let color = 0,
    labels = 0;
  for (let i = 0; i < data.length; i += 4) {
    const y = i / (4 * width * height);
    const min = Math.min(data[i], data[i + 1], data[i + 2]),
      max = Math.max(data[i], data[i + 1], data[i + 2]);
    if (y > 0.3 && y < 0.7 && max - min > 50) color++;
    if (y > 0.93 && min > 105 && max - min < 15) labels++;
  }
  assert(color > width * height * 0.1, "missing video pattern");
  assert(labels > 100, "missing controls");
};

// Follow the creator and description IDs. A compositor can advertise PQ
// without the player actually using it for the video surface.
function hasPQSurface(requests) {
  const creators = new Map(),
    descriptions = new Set();
  for (const request of requests) {
    const [object, operation] = request.split(".");
    const params = creators.get(object) ?? {};
    if (operation.startsWith("set_primaries_named"))
      params.bt2020 = operation === "set_primaries_named(6)";
    if (operation.startsWith("set_tf_named"))
      params.pq = operation === "set_tf_named(11)";
    creators.set(object, params);
    const description = operation.match(/wp_image_description_v1[#@]\d+/)?.[0];
    if (!description) continue;
    if (operation.startsWith("create(")) {
      if (params.bt2020 && params.pq) descriptions.add(description);
      else descriptions.delete(description);
      creators.delete(object);
    }
    if (
      operation.startsWith("set_image_description(") &&
      descriptions.has(description)
    )
      return true;
  }
  return false;
}
module.exports.hasPQSurface = hasPQSurface;
