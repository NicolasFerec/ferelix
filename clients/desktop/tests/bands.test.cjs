const test = require("node:test");
const assert = require("node:assert/strict");
const { changedBands } = require("../prototype/bands.cjs");
test("overlay covers odd sizes and updates only changed or cleared rows", () => {
  const base = Buffer.alloc(5 * 11 * 4),
    frame = Buffer.from(base);
  const initial = changedBands(frame, Buffer.alloc(0), 5, 11);
  assert.equal(
    initial.reduce((n, b) => n + b.length, 0),
    frame.length,
  );
  assert.deepEqual(changedBands(frame, base, 5, 11), []);
  frame[frame.length - 1] = 255;
  assert.deepEqual(changedBands(frame, base, 5, 11), [initial.at(-1)]);
  assert.deepEqual(changedBands(base, frame, 5, 11), [initial.at(-1)]);
});
const { hasPQSurface } = require("../prototype/verify.cjs");
test("PQ must belong to the same description that was applied", () => {
  const creator = "wp_image_description_creator_params_v1#79.";
  const requests = [
    creator + "set_primaries_named(6)",
    creator + "set_tf_named(11)",
    creator + "create(new id wp_image_description_v1#80)",
    "wp_color_management_surface_v1#41.set_image_description(wp_image_description_v1#80, 0)",
  ];
  assert(hasPQSurface(requests));
  for (const i of [0, 1, 2, 3])
    assert(
      !hasPQSurface(requests.with(i, requests[i].replace(/#\d+/g, "#99"))),
    );
});
